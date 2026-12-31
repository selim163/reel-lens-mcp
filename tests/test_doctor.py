"""`reel-lens-mcp --doctor`: what it reports, and that the report holds nothing personal (doctor.py).

The network check (--network) is tested in test_connection.py, next to the HTTPS site it needs.
"""

import ctypes
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import with_pythonpath

from reel_lens import doctor, helper, limits, models, sounds
from reel_lens import server as srv
from reel_lens.config import Settings


@pytest.fixture
def home(tmp_path, monkeypatch, cache_env):
    """A home folder of its own, no certificate settings, and the cache inside the home folder."""
    folder = tmp_path / "home-of-someone"
    folder.mkdir()
    monkeypatch.setenv("HOME", str(folder))
    monkeypatch.setenv("USERPROFILE", str(folder))
    monkeypatch.setenv("REEL_LENS_CACHE", str(folder / ".cache" / "reel-lens"))
    for name in ("SSL_CERT_FILE", "SSL_CERT_DIR", "REEL_LENS_MAX_MINUTES"):
        monkeypatch.delenv(name, raising=False)
    # Their own tests start the real processes; here they would only cost a second per report.
    monkeypatch.setattr(doctor, "check_server", lambda: [(doctor.OK, "MCP server", "not started in this test")])
    monkeypatch.setattr(doctor, "check_links", lambda settings: [(doctor.OK, "links", "not started in this test")])
    return folder


def lines_of() -> dict[str, tuple[str, str]]:
    lines, _ = doctor.report()
    return {what: (status, text) for status, what, text in lines}


def test_the_doctor_answers_at_the_terminal_without_starting_the_server(home, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["reel-lens-mcp", "--doctor"])
    monkeypatch.setattr(srv.server, "run", lambda *a, **k: pytest.fail("the MCP server started"))
    with pytest.raises(SystemExit) as stop:
        srv.main()
    assert stop.value.code == 0
    out, err = capsys.readouterr()
    assert out == ""  # stdout stays the MCP channel's, even here
    assert f"reel-lens-mcp {srv.__version__} doctor" in err
    for what in ("reel-lens", "Python", "memory", "yt-dlp", "PyAV", "certificates", "cache folder", "Whisper", "sounds",
                 "links", "MCP server"):
        assert f"  {what} " in err, what
    assert "--doctor --network also checks" in err


def test_help_names_the_doctor(capsys):
    assert srv._command_line(["--help"]) == 0
    assert "reel-lens-mcp --doctor [--network]" in capsys.readouterr().err


def test_an_argument_the_doctor_does_not_know_is_refused(home, capsys):
    assert doctor.main(["--fix"]) == 2
    assert "usage: reel-lens-mcp --doctor [--network]" in capsys.readouterr().err


def test_the_report_holds_no_home_folder_cookie_profile_or_certificate_path(home, monkeypatch, capsys):
    """People paste the report into bug reports: their user name, browser profile and files stay out."""
    cookies = home / "secret-cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    certificates = home / "company-ca.pem"
    certificates.write_text("", encoding="utf-8")
    monkeypatch.setenv("REEL_LENS_COOKIES_FILE", str(cookies))
    monkeypatch.setenv("REEL_LENS_COOKIES_FROM_BROWSER", f"firefox:{home / 'private-profile'}")
    monkeypatch.setenv("SSL_CERT_FILE", str(certificates))
    deno = home / ".deno" / "bin" / "deno"
    monkeypatch.setattr(doctor, "find_program", lambda name: str(deno) if name == "deno" else None)
    monkeypatch.setattr(doctor, "_run_version", lambda path: "deno 2.5.6 (stable, release, x86_64-unknown-linux-gnu)")

    assert doctor.main([]) == 0
    err = capsys.readouterr().err
    assert str(home) not in err and home.name not in err
    for private in ("secret-cookies", "private-profile", "company-ca"):
        assert private not in err, private
    assert "read from firefox for sites that need a login" in err
    assert "a cookies file is set" in err
    assert "SSL_CERT_FILE set" in err
    assert f"deno 2.5.6 (stable, release, x86_64-unknown-linux-gnu) at {Path('~', '.deno', 'bin', 'deno')}" in err
    assert "cache folder" in err and f"  {Path('~', '.cache', 'reel-lens')}, " in err


def test_a_cache_folder_outside_the_home_folder_is_named_by_its_setting(home, tmp_path, monkeypatch):
    monkeypatch.setenv("REEL_LENS_CACHE", str(tmp_path / "elsewhere"))
    status, text = lines_of()["cache folder"]
    assert status == doctor.OK and text.startswith("the folder REEL_LENS_CACHE names, ")
    assert "elsewhere" not in text


def test_a_cache_folder_that_cannot_be_written_fails(home, tmp_path, monkeypatch, capsys):
    taken = tmp_path / "a-file"
    taken.write_text("", encoding="utf-8")
    monkeypatch.setenv("REEL_LENS_CACHE", str(taken))
    assert doctor.main([]) == 1
    err = capsys.readouterr().err
    assert "fail  cache folder" in err and "cannot be written" in err and "set REEL_LENS_CACHE" in err


def test_a_setting_out_of_range_fails_and_is_named(home, monkeypatch):
    monkeypatch.setenv("REEL_LENS_MAX_MINUTES", "0")
    status, text = lines_of()["settings"]
    assert status == doctor.FAIL and "REEL_LENS_MAX_MINUTES" in text


def test_a_certificate_file_that_is_not_there_fails_without_its_path(home, monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", str(home / "gone" / "company-ca.pem"))
    status, text = lines_of()["certificates"]
    assert status == doctor.FAIL and "SSL_CERT_FILE names nothing that exists" in text
    assert "company-ca" not in text


def test_a_missing_runtime_is_named_with_what_to_install(home, monkeypatch):
    monkeypatch.setattr(doctor, "find_program", lambda name: None)
    status, text = lines_of()["JavaScript runtime"]
    assert status == doctor.WARN and "Install Deno" in text and "Node.js 22 or newer" in text


@pytest.mark.parametrize(
    ("name", "version", "status"),
    [
        ("node", "v20.11.1", doctor.WARN),
        ("node", "v22.0.0", doctor.OK),
        ("node", "v24.12.0", doctor.OK),
        ("deno", "deno 2.2.12 (stable, release, x86_64-pc-windows-msvc)", doctor.WARN),
        ("deno", "deno 2.5.6 (stable, release, aarch64-apple-darwin)", doctor.OK),
        ("node", "not a version", doctor.WARN),
    ],
)
def test_a_runtime_older_than_yt_dlp_takes_is_a_warning(home, monkeypatch, name, version, status):
    monkeypatch.setattr(doctor, "find_program", lambda wanted: "/opt/bin/" + wanted if wanted == name else None)
    monkeypatch.setattr(doctor, "_run_version", lambda path: version)
    lines = lines_of()
    assert lines[name][0] == status, lines[name]
    if status == doctor.WARN:
        assert "yt-dlp needs" in lines[name][1] and "JavaScript runtime" in lines  # and how to get one


def test_a_runtime_that_does_not_run_is_a_warning(home, monkeypatch):
    monkeypatch.setattr(doctor, "find_program", lambda name: "/opt/bin/node" if name == "node" else None)
    monkeypatch.setattr(doctor, "_run_version", lambda path: None)
    assert lines_of()["node"] == (doctor.WARN, "/opt/bin/node does not run")


def test_the_runtime_minimums_are_yt_dlps():
    """yt-dlp skips an older runtime as if it were missing; a yt-dlp that raises its minimum shows here."""
    from yt_dlp.utils import _jsruntime

    assert doctor.RUNTIME_MINIMUM == {
        "deno": _jsruntime.DenoJsRuntime.MIN_SUPPORTED_VERSION,
        "node": _jsruntime.NodeJsRuntime.MIN_SUPPORTED_VERSION,
    }


def test_the_version_of_a_real_program_is_read(home):
    version = doctor._run_version(sys.executable)
    assert version is not None and doctor._version_tuple(version)[:2] == sys.version_info[:2]


def test_an_old_yt_dlp_is_a_warning(home, monkeypatch):
    monkeypatch.setattr(doctor, "yt_dlp_age_days", lambda version: 90)
    status, text = lines_of()["yt-dlp"]
    assert status == doctor.WARN and "90 days old" in text and "newer yt-dlp" in text


@pytest.mark.parametrize(
    ("folder", "how"),
    [
        ("/home/me/.cache/uv/archive-v0/Ab12/lib/python3.13/site-packages/reel_lens", "run with uvx, from uv's cache"),
        ("/Users/me/AppData/Local/uv/cache/archive-v0/Ab12/Lib/site-packages/reel_lens", "run with uvx, from uv's cache"),
        ("/home/me/.local/share/uv/tools/reel-lens-mcp/lib/python3.13/site-packages/reel_lens", "installed with uv tool"),
        ("/home/me/.local/share/pipx/venvs/reel-lens-mcp/lib/python3.13/site-packages/reel_lens", "installed with pipx"),
        ("/home/me/Client Smith/.venv/lib/python3.13/site-packages/reel_lens", "installed in a virtual environment"),
    ],
)
def test_the_doctor_says_how_reel_lens_was_installed(folder, how, monkeypatch):
    monkeypatch.setattr(sys, "prefix", "/venv")
    monkeypatch.setattr(sys, "base_prefix", "/usr")
    assert doctor._installed_how(Path(folder)) == how


def test_the_installation_folder_is_not_in_the_report(home, monkeypatch):
    monkeypatch.setattr(doctor, "__file__", str(home.parent / "Client Smith" / ".venv" / "reel_lens" / "doctor.py"))
    status, text = lines_of()["reel-lens"]
    assert status == doctor.OK and text.startswith(srv.__version__) and "Client Smith" not in text


def test_programs_from_the_own_environment_do_not_name_its_folder(home, monkeypatch):
    """imageio-ffmpeg's ffmpeg lies in the virtual environment, and so can a Deno from PyPI."""
    project = home / "Client Smith" / ".venv"
    monkeypatch.setattr(sys, "prefix", str(project))
    monkeypatch.setattr(sys, "base_prefix", str(home / "python"))
    monkeypatch.setattr(doctor, "find_ffmpeg", lambda: str(project / "lib" / "ffmpeg-linux-x86_64-v7.0.2"))
    monkeypatch.setattr(doctor, "find_program", lambda name: str(project / "bin" / name))
    monkeypatch.setattr(doctor, "_run_version", lambda path: "v24.12.0")
    lines = lines_of()
    assert lines["ffmpeg for yt-dlp"][1] == "ffmpeg-linux-x86_64-v7.0.2, from reel-lens's own environment"
    assert lines["node"][1] == "v24.12.0 at node, from reel-lens's own environment"
    assert not any("Client Smith" in text for _, text in lines.values())


def test_the_memory_is_the_computers():
    assert doctor._memory() > 256 * 1024**2


@pytest.mark.parametrize("free,page_free,left", [(6000, 9000, 6000), (6000, 700, 700)])
def test_windows_gives_no_more_than_the_page_file_has_room_for(monkeypatch, free, page_free, left):
    """Without a page file it refuses memory although some is free, because what programs have asked for counts too."""

    def told(status):
        status._obj.total, status._obj.free, status._obj.page_free = 8000, free, page_free
        return 1

    library = SimpleNamespace(GlobalMemoryStatusEx=told)
    monkeypatch.setattr(ctypes, "WinDLL", lambda _name: library, raising=False)
    assert doctor.windows_memory() == (8000, left)


def test_windows_says_how_much_of_the_memory_is_free():
    has = doctor.windows_memory()
    if sys.platform != "win32":
        assert has is None
    else:
        assert 0 < has[1] < has[0] == doctor._memory()


def test_a_containers_limit_counts_not_the_computers_memory(home, tmp_path, monkeypatch):
    limit = tmp_path / "memory.max"
    monkeypatch.setattr(doctor, "CONTAINER_LIMITS", (tmp_path / "missing", limit))
    if sys.platform == "win32":
        pytest.skip("containers with such a file run Linux")
    limit.write_text("max\n", encoding="ascii")
    whole = doctor._memory()
    limit.write_text(f"{200 * 1024**2}\n", encoding="ascii")
    assert doctor._memory() == 200 * 1024**2 < whole
    status, text = lines_of()["memory"]
    assert status == doctor.WARN and text.startswith("0.2 GB") and "REEL_LENS_WHISPER_MODEL" in text


def test_a_computer_that_does_not_tell_its_memory_gets_no_line(home, monkeypatch):
    monkeypatch.setattr(doctor, "_memory", lambda: None)
    assert "memory" not in lines_of()


def test_the_whisper_line_names_both_versions(home):
    import ctranslate2
    import faster_whisper

    status, text = lines_of()["Whisper"]
    assert status == doctor.OK
    assert f"faster-whisper {faster_whisper.__version__}, CTranslate2 {ctranslate2.__version__}" in text


@pytest.mark.parametrize(
    ("name", "value", "line", "status", "text"),
    [
        ("REEL_LENS_WHISPER_MODEL", "{folder}", "Whisper", "ok", "the model folder REEL_LENS_WHISPER_MODEL names; "),
        ("REEL_LENS_WHISPER_MODEL", "{folder}/mine", "Whisper", "fail", "REEL_LENS_WHISPER_MODEL names a folder that is not"),
        ("REEL_LENS_WHISPER_MODEL", "D:\\secret\\mine", "Whisper", "fail", "REEL_LENS_WHISPER_MODEL names a folder that is"),
        ("REEL_LENS_WHISPER_MODEL", "acme-corp/secret", "Whisper", "ok", "the model REEL_LENS_WHISPER_MODEL names, "),
        ("REEL_LENS_WHISPER_MODEL", "secret", "Whisper", "fail", "Unknown Whisper model. Use one of "),
        ("REEL_LENS_WHISPER_DEVICE", "secret", "Whisper", "fail", "REEL_LENS_WHISPER_DEVICE must be auto, cpu or cuda"),
        ("REEL_LENS_KEEP_HOURS", "secret", "settings", "fail", "REEL_LENS_KEEP_HOURS must be a whole number"),
    ],
)
def test_a_setting_of_the_users_is_named_not_shown(home, tmp_path, monkeypatch, name, value, line, status, text):
    """A folder outside the home folder, a private model or a value pasted into the wrong field stays out."""
    folder = tmp_path / "secret-models"
    folder.mkdir()
    monkeypatch.setenv(name, value.format(folder=folder))
    lines = lines_of()
    assert lines[line][0] == status and lines[line][1].startswith(text)
    assert "secret" not in " ".join(shown for _, shown in lines.values())


def test_a_folder_in_the_working_folder_is_not_the_model(home, tmp_path, monkeypatch):
    """As for the transcript: "small" is the model from Hugging Face, whatever lies next to it."""
    (tmp_path / "small").mkdir()
    monkeypatch.chdir(tmp_path)
    assert lines_of()["Whisper"][1].startswith("model small, downloads at the first transcript")


@pytest.mark.parametrize(
    "proxy", ["http://127.0.0.1:port", "http://user:secret", "http:user:secret", "http://user:secret@127.0.0.1:port"]
)
def test_a_proxy_address_that_is_none_is_named_not_shown(home, monkeypatch, capsys, proxy):
    """The report ended in an error, whose text can be the password: "nonnumeric port: 'secret'"."""
    for name in ("https_proxy", "ALL_PROXY", "all_proxy", "NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HTTPS_PROXY", proxy)
    assert doctor.main(["--network"]) == 1
    err = capsys.readouterr().err
    assert err.count("not reachable: the proxy setting holds no valid address") == len(doctor.HOSTS)
    assert "secret" not in err


def test_a_whisper_that_cannot_be_loaded_fails(home, monkeypatch):
    """Windows without Microsoft's C++ runtime: the package is there, its library does not load."""
    monkeypatch.setitem(sys.modules, "ctranslate2", None)
    status, text = lines_of()["Whisper"]
    assert status == doctor.FAIL and "no transcripts" in text


def test_the_sounds_line_says_whether_the_model_is_there(home, monkeypatch):
    status, text = lines_of()["sounds"]
    assert status == doctor.OK and text.startswith("the model that recognises them, downloads at the first transcript; ")
    folder = models.model_dir(home / ".cache" / "reel-lens" / "models", models.SOUND_MODEL)
    folder.mkdir(parents=True)
    (folder / sounds.MODEL_FILE).write_bytes(b"model")
    assert lines_of()["sounds"][1].startswith("the model that recognises them, downloaded; onnxruntime ")
    monkeypatch.setitem(sys.modules, "onnxruntime", None)
    status, text = lines_of()["sounds"]
    assert status == doctor.WARN and text.startswith("none are named in the report, because onnxruntime cannot be loaded")


def test_the_links_line_starts_the_real_process(tmp_path, monkeypatch):
    """Without the process, or a limit for it, every link is refused, and the server still answers with its tools."""
    program, started = limits.Program, []
    monkeypatch.setattr(limits, "Program", lambda *a, **k: started.append(program(*a, **k)) or started[-1])
    monkeypatch.setattr(limits, "_told", set())
    [(status, what, text)] = doctor.check_links(Settings(cache_dir=tmp_path))
    assert (status, what) == (doctor.OK, "links") and "at most 2.5 GB of memory" in text
    assert [process.returncode is None for process in started] == [False], "the process still runs"
    assert not list(tmp_path.iterdir())


def test_the_links_line_says_when_nobody_can_look_at_the_memory(tmp_path, monkeypatch):
    def hidden(self):
        raise OSError("not here")

    monkeypatch.setattr(limits, "_told", set())
    monkeypatch.setattr(limits.Program, "measured", hidden)
    [(status, _, text)] = doctor.check_links(Settings(cache_dir=tmp_path))
    # Where the system limits it, or it can look at itself, links open all the same. Elsewhere none does.
    assert (status, "doesn't say how much it takes" in text) == (doctor.WARN, True)


@pytest.mark.parametrize("why", ["ends at once", "says nothing", "says something else", "is ended"])
def test_the_links_line_fails_when_no_link_can_be_opened(tmp_path, monkeypatch, why):
    """Whatever goes wrong there, the other lines of the report have to come."""
    does = {
        "ends at once": "",
        "says nothing": "import time; time.sleep(60)",
        "says something else": "print('a message of a module that Python loads at its start')",
        "is ended": f"import os; os._exit({helper.KILLED})" if sys.platform == "win32" else "import os; os.kill(os.getpid(), 9)",
    }[why]
    program = limits.Program
    monkeypatch.setattr(helper, "_begun", set())  # as in a new process
    monkeypatch.setattr(limits, "Program", lambda command, **options: program([sys.executable, "-c", does], **options))
    monkeypatch.setattr(doctor, "LINKS_TIMEOUT_S", 0.5 if why == "says nothing" else 60)
    [(status, _, text)] = doctor.check_links(Settings(cache_dir=tmp_path))
    assert status == doctor.FAIL and text.startswith("reel-lens could not start the process that downloads videos")
    assert ("within 0.5 seconds" in text) == (why == "says nothing")
    assert "the site" not in text  # none was asked


def test_the_real_server_answers_the_doctor(cache_env, tmp_path, monkeypatch):
    """Started from a folder with files that carry the names of modules the server imports."""
    for name in ("json", "reel_lens"):
        (tmp_path / f"{name}.py").write_text("raise SystemExit('taken from the working folder')\n", encoding="utf-8")
    source = str(Path(doctor.__file__).resolve().parent.parent)
    monkeypatch.setenv("PYTHONPATH", with_pythonpath(source))  # the tests may run on a copy of the source
    monkeypatch.chdir(tmp_path)
    ((status, what, text),) = doctor.check_server()
    assert (status, what) == (doctor.OK, "MCP server"), text
    assert text.startswith("answers with 3 tools after ")


def test_the_doctor_deletes_no_old_videos(cache_env, monkeypatch):
    seen = {}

    def popen(command, **options):
        seen.update(options["env"])
        raise OSError("not started in this test")

    monkeypatch.setenv("REEL_LENS_KEEP_HOURS", "1")
    monkeypatch.setattr(doctor.subprocess, "Popen", popen)
    assert doctor.check_server() == [(doctor.FAIL, "MCP server", "does not start: not started in this test")]
    assert seen["REEL_LENS_KEEP_HOURS"] == "0"


@pytest.mark.parametrize(
    "program",
    [
        "raise SystemExit(3)",
        "print('Welcome!')",
        "print('[1]')",
        """print('{"jsonrpc": "2.0", "id": 2, "error": {"code": -32603, "message": "broken"}}')""",
        "import time; time.sleep(60)",
    ],
)
def test_a_server_that_does_not_answer_fails_and_is_ended(program, monkeypatch):
    monkeypatch.setattr(doctor, "SERVER_TIMEOUT_S", 1.0)
    started = []
    real = doctor.subprocess.Popen
    monkeypatch.setattr(doctor.subprocess, "Popen", lambda *a, **k: started.append(real(*a, **k)) or started[0])
    ((status, _, text),) = doctor.check_server((sys.executable, "-c", program))
    assert status == doctor.FAIL and "does not answer" in text
    assert started[0].poll() is not None
