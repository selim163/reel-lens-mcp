"""Deleting the work folder of a download (download.delete_work_folder): its proof goes last, and nothing that a
link leads to goes at all."""

import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from reel_lens import cache
from reel_lens import download as dl
from reel_lens.config import Settings

HOUR = 3600
WAYS = ["the end of a download", "the cleanup", "--clear-cache"]


@pytest.fixture
def settings(tmp_path):
    (tmp_path / "cache" / "videos").mkdir(parents=True)
    return Settings(cache_dir=tmp_path / "cache", keep_hours=24)


def work_folder(settings: Settings) -> Path:
    """As a stopped download leaves it. NTFS lists the proof first, so that is what a plain rmtree deletes first."""
    folder = dl.new_work_folder(settings.cache_dir / "videos")
    (folder / "ByteSite-abc.mp4.part").write_bytes(b"x")
    (folder / "ByteSite-abc.mp4.ytdl").write_bytes(b"x")
    (folder / "fragments").mkdir()
    (folder / "fragments" / "1.ts").write_bytes(b"x")
    return folder


def delete(way: str, folder: Path, settings: Settings, later: float = 25 * HOUR) -> bool:
    """Whether it says that something stayed."""
    if way == "the end of a download":
        dl.remove_work_folder(folder)
        return folder.exists()  # its line in the log: test_a_folder_that_cannot_be_removed_is_left_to_the_cleanup
    if way == "the cleanup":
        return dl.cleanup_videos(settings, now=time.time() + later) == 0
    return cache.clear(settings, now=time.time() + later).kept == 1


def inside(folder: Path) -> list[str]:
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*"))


@contextmanager
def open_elsewhere(path: Path, monkeypatch):
    """As Windows treats a file that another program has open. There it really is open."""
    if os.name == "nt":
        with path.open("rb"):
            yield
        return
    unlink = os.unlink

    def in_use(name, *args, **kwargs):
        if os.path.basename(name) == path.name:
            raise PermissionError(13, "The process cannot access the file", str(name))
        return unlink(name, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", in_use)
        yield


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("held", ["ByteSite-abc.mp4.part", "fragments/1.ts"])
def test_what_another_program_has_open_goes_with_a_later_cleanup(settings, monkeypatch, way, held):
    """Regression: the proof went and the open file stayed. Without a proof every later cleanup left it alone."""
    folder = work_folder(settings)
    proof = (folder / dl.WORK_PROOF).read_bytes()
    with open_elsewhere(folder / held, monkeypatch):
        assert delete(way, folder, settings)
        parents = [parent.as_posix() for parent in Path(held).parents if parent.name]
        assert inside(folder) == sorted([dl.WORK_PROOF, *parents, held]), "all that can go is gone"
    assert (folder / dl.WORK_PROOF).read_bytes() == proof
    assert dl.cleanup_videos(settings, now=time.time() + 50 * HOUR) == 1 and not folder.exists()


@pytest.mark.parametrize("who", ["a program that was just ended", "a collection in another thread"])
def test_a_file_that_is_let_go_a_moment_later_does_not_stay(settings, monkeypatch, capfd, who):
    """Regression: on Windows such a folder stayed until the cleanup of the next day."""
    folder = work_folder(settings)
    held = open_elsewhere(folder / "ByteSite-abc.mp4.part", monkeypatch)
    held.__enter__()
    if who == "a program that was just ended":
        letting_go = threading.Timer(0.2, held.__exit__, (None, None, None))
        letting_go.start()
        dl.remove_work_folder(folder)
        letting_go.join()
    else:
        collections = iter([lambda: None, lambda: held.__exit__(None, None, None), lambda: None])
        monkeypatch.setattr(dl, "gc", SimpleNamespace(collect=lambda: next(collections)()))
        dl.remove_work_folder(folder, RuntimeError("stopped"))
    assert not folder.exists() and "could not remove" not in capfd.readouterr().err


@pytest.mark.parametrize("way", WAYS)
def test_a_server_killed_while_it_deletes_leaves_the_proof(settings, monkeypatch, way):
    """Whatever has gone by then, the proof is still there as long as anything else is."""

    class Killed(BaseException):
        pass

    unlink, folders = os.unlink, []
    for number in range(4):  # three files and the proof
        folder, left = work_folder(settings), [number]

        def killed(name, *args, left=left, **kwargs):
            if not left[0]:
                raise Killed
            left[0] -= 1
            return unlink(name, *args, **kwargs)

        with monkeypatch.context() as patch, pytest.raises(Killed):
            patch.setattr(os, "unlink", killed)
            delete(way, folder, settings)
        assert (folder / dl.WORK_PROOF).is_file()
        folders.append(inside(folder))
        dl.delete_work_folder(folder)
    assert folders[-1] == [dl.WORK_PROOF], "the proof goes last"


@pytest.mark.parametrize("way", WAYS)
def test_a_folder_without_a_proof_gets_none(settings, monkeypatch, way):
    """Only new_work_folder says that a folder is ours, so what the cleanup may delete never grows."""
    folder = work_folder(settings)
    (folder / dl.WORK_PROOF).unlink()
    before = inside(folder)
    with open_elsewhere(folder / "ByteSite-abc.mp4.part", monkeypatch):
        delete(way, folder, settings)
    if way == "the end of a download":  # the call that made it
        assert inside(folder) == ["ByteSite-abc.mp4.part"]
    else:
        assert inside(folder) == before
    assert dl.cleanup_videos(settings, now=time.time() + 50 * HOUR) == 0 and folder.exists()


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("where", ["in place of the folder", "in the folder"])
def test_nothing_behind_a_link_is_deleted_or_written(settings, tmp_path, way, where):
    folder, mine = work_folder(settings), tmp_path / "mine"
    (mine / "sub").mkdir(parents=True)
    for name in ("holiday.mp4", "sub/notes.txt"):
        (mine / name).write_bytes(b"x")
    link = folder / "link"
    if where == "in place of the folder":
        folder.rename(tmp_path / "moved")
        link = folder
        (mine / dl.WORK_PROOF).write_bytes((tmp_path / "moved" / dl.WORK_PROOF).read_bytes())  # even with its proof
    before = inside(mine)
    if os.name == "nt":  # a junction needs no rights, and Python takes one for a folder
        import _winapi

        _winapi.CreateJunction(str(mine), str(link))
    else:
        link.symlink_to(mine, target_is_directory=True)
    delete(way, folder, settings)
    assert inside(mine) == before
    assert folder.exists() == (where == "in place of the folder"), "a link in it goes, not what it leads to"


@pytest.mark.parametrize("way", WAYS)
def test_a_file_that_goes_by_itself_does_not_keep_the_folder(settings, monkeypatch, way):
    """As yt-dlp's or ffmpeg's own temporary files do, between the listing of the folder and the deletion."""
    folder, unlink = work_folder(settings), os.unlink

    def gone(name, *args, **kwargs):
        unlink(name, *args, **kwargs)
        if os.path.basename(name).endswith(".ytdl"):
            raise FileNotFoundError(2, "No such file or directory", str(name))

    monkeypatch.setattr(os, "unlink", gone)
    delete(way, folder, settings)
    assert not folder.exists()


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("gone, held", [("a.part", "b.part"), ("b.part", "a.part")])
def test_a_file_that_goes_by_itself_does_not_hide_one_that_stays(settings, monkeypatch, way, gone, held):
    """Whichever the system lists first, the folder counts as kept."""
    folder = dl.new_work_folder(settings.cache_dir / "videos")
    for name in (gone, held):
        (folder / name).write_bytes(b"x")
    unlink = os.unlink

    def faster(name, *args, **kwargs):
        if os.path.basename(name) == held:
            raise PermissionError(13, "The process cannot access the file", str(name))
        unlink(name, *args, **kwargs)
        if os.path.basename(name) == gone:
            raise FileNotFoundError(2, "No such file or directory", str(name))

    monkeypatch.setattr(os, "unlink", faster)
    assert delete(way, folder, settings)
    assert inside(folder) == [dl.WORK_PROOF, held]


@pytest.mark.parametrize("way", WAYS)
def test_a_file_that_comes_during_the_deletion_keeps_the_proof(settings, monkeypatch, way):
    """An ffmpeg that runs on behind a wrapper may still write."""
    folder, unlink = work_folder(settings), os.unlink

    def comes(name, *args, **kwargs):
        unlink(name, *args, **kwargs)
        if os.path.basename(name).endswith((".ytdl", ".ts")):  # also at every further try of remove_work_folder
            (folder / "new.ts").write_bytes(b"x")

    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", comes)
        assert delete(way, folder, settings)
    assert inside(folder) == [dl.WORK_PROOF, "new.ts"]
