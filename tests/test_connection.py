"""Certificates, JavaScript runtimes and what a failed connection is called (download.py).

The TLS tests serve a clip over HTTPS on 127.0.0.1 with a certificate from a made-up CA, the way a
proxy, VPN or company network that re-signs HTTPS does: trusted by the computer or by SSL_CERT_FILE,
unknown to yt-dlp's own list (certifi).
"""

import datetime
import functools
import http.server
import ipaddress
import os
import re
import shutil
import socket
import ssl
import sys
import threading
from pathlib import Path

import pytest

from reel_lens import download as dl
from reel_lens import programs
from reel_lens.config import Settings

FOOTER = (
    "; please report this issue on  https://github.com/yt-dlp/yt-dlp/issues?q= , filling out the appropriate issue "
    "template. Confirm you are on the latest version using  yt-dlp -U"
)
# What yt-dlp 2026.11.23 said behind an HTTPS proxy whose certificate it did not trust, and behind a proxy
# that refused the site (measured in a cloud container, 2026-12-21). Both carry yt-dlp's "please report"
# sentence, which reel-lens took for a sign of an old yt-dlp.
CERTIFICATE_ERROR = (
    "ERROR: [generic] demo: Unable to download webpage: [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: "
    "self-signed certificate in certificate chain (_ssl.c:1035) (caused by CertificateVerifyError('[SSL: "
    "CERTIFICATE_VERIFY_FAILED] certificate verify failed: self-signed certificate in certificate chain "
    "(_ssl.c:1035)'))" + FOOTER
)
PROXY_REFUSED = (
    "ERROR: [youtube] tiL7nBkx3aY: Unable to download API page: ('Unable to connect to proxy', OSError('Tunnel "
    "connection failed: 403 Forbidden')) (caused by ProxyError(\"('Unable to connect to proxy', OSError('Tunnel "
    "connection failed: 403 Forbidden'))\"))" + FOOTER
)


@pytest.fixture(autouse=True)
def no_certificate_settings(monkeypatch, tmp_path_factory):
    """No SSL_CERT_FILE or SSL_CERT_DIR from the computer that runs the tests (cloud containers set them)."""
    for name in dl.CERT_SETTINGS:
        monkeypatch.delenv(name, raising=False)
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))


def _certificates(folder: Path) -> tuple[Path, Path, Path]:
    """A CA and a certificate it signed for 127.0.0.1: the CA's file, the server's certificate and key."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    now = datetime.datetime.now(datetime.timezone.utc)

    def name(text):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])

    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = (
        x509.CertificateBuilder()
        .subject_name(name("reel-lens test interception CA"))
        .issuer_name(name("reel-lens test interception CA"))
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=2))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(True, False, False, False, False, True, True, False, False), critical=True
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = (
        x509.CertificateBuilder()
        .subject_name(name("127.0.0.1"))
        .issuer_name(ca.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    ca_file, cert_file, key_file = folder / "ca.pem", folder / "server.pem", folder / "server.key"
    ca_file.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    cert_file.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    return ca_file, cert_file, key_file


class HttpsSite:
    def __init__(self, url: str, ca_file: Path):
        self.url = url
        self.ca_file = ca_file
        self.requests: list[str] = []


@pytest.fixture
def https_site(clip, tmp_path):
    root = tmp_path / "site"
    root.mkdir()
    shutil.copy(clip, root / "reel.mp4")
    ca_file, cert_file, key_file = _certificates(tmp_path)
    site = HttpsSite("", ca_file)

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            site.requests.append(self.path)
            super().do_GET()

    class QuietServer(http.server.ThreadingHTTPServer):
        def handle_error(self, request, client_address):
            pass  # a client that refused the certificate

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert_file, key_file)
    httpd = QuietServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(root)))
    httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    site.url = f"https://127.0.0.1:{httpd.server_address[1]}/reel.mp4"
    yield site
    httpd.shutdown()


@pytest.fixture
def attempts(monkeypatch):
    """The certificate list of every yt-dlp run, in order, and the options it got."""
    seen: list[tuple[str, dict]] = []
    original = dl.build_options

    def build_options(settings, target_dir, budget=None, trust="certifi"):
        options = original(settings, target_dir, budget, trust)
        seen.append((trust, dict(options)))  # yt-dlp changes the options it gets (outtmpl, compat_opts)
        return options

    monkeypatch.setattr(dl, "build_options", build_options)
    return seen


def _computer_trusts(monkeypatch, ca_file: Path) -> None:
    """Make ca_file part of this computer's trusted certificates, as a company would install its proxy's CA."""
    original = ssl.SSLContext.load_default_certs

    def load_default_certs(self, purpose=ssl.Purpose.SERVER_AUTH):
        original(self, purpose)
        self.load_verify_locations(cafile=str(ca_file))

    monkeypatch.setattr(ssl.SSLContext, "load_default_certs", load_default_certs)


def test_a_certificate_the_computer_trusts_works_although_yt_dlps_list_lacks_it(https_site, attempts, tmp_path, monkeypatch):
    """Regression: yt-dlp checks certificates only against certifi when it is installed, so behind a proxy or
    company network that re-signs HTTPS every download failed with "self-signed certificate in certificate chain",
    while the same computer trusted the certificate."""
    _computer_trusts(monkeypatch, https_site.ca_file)

    meta = dl.download(https_site.url, Settings(cache_dir=tmp_path / "cache"))

    assert meta.path.is_file()
    assert [trust for trust, _ in attempts] == ["certifi", "system"]
    assert https_site.requests  # the second attempt reached the site
    # The second attempt changes the certificate list and nothing else (no older TLS, no skipped check). The
    # logger is new and the work folder is another for every attempt.
    (_, first), (_, second) = attempts
    assert {key for key in first.keys() | second.keys() if first.get(key) != second.get(key)} == {
        "compat_opts",
        "logger",
        "outtmpl",
    }
    assert "compat_opts" not in first
    assert second["compat_opts"] == ["no-certifi"]


def test_the_message_names_ssl_cert_file_but_not_its_path(https_site, attempts, tmp_path, monkeypatch):
    import certifi

    monkeypatch.setenv("SSL_CERT_FILE", certifi.where())  # a list that lacks the site's CA
    with pytest.raises(dl.DownloadError) as caught:
        dl.download(https_site.url, Settings(cache_dir=tmp_path / "cache"))
    assert caught.value.kind == "SSL_CERTIFICATE_ERROR"
    assert "SSL_CERT_FILE" in str(caught.value)
    assert certifi.where() not in str(caught.value)
    assert [trust for trust, _ in attempts] == ["system", "certifi"]


def test_ssl_cert_file_is_honoured_from_the_first_attempt(https_site, attempts, tmp_path, monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", str(https_site.ca_file))

    meta = dl.download(https_site.url, Settings(cache_dir=tmp_path / "cache"))

    assert meta.path.is_file()
    assert [trust for trust, _ in attempts] == ["system"]  # no failed attempt first


def test_an_untrusted_certificate_is_refused_with_advice_and_without_the_update_note(https_site, attempts, tmp_path):
    with pytest.raises(dl.DownloadError) as caught:
        dl.download(https_site.url, Settings(cache_dir=tmp_path / "cache"))

    message = str(caught.value)
    assert caught.value.kind == "SSL_CERTIFICATE_ERROR"
    assert "CERTIFICATE_VERIFY_FAILED" in message  # what failed, as Python said it
    assert "certifi" in message and "this computer's trusted certificates" in message  # what was tried
    assert "SSL_CERT_FILE" in message  # what to do
    assert "never switches certificate checks off" in message
    for text in ("This yt-dlp is", "newer yt-dlp", "report this issue", "yt-dlp -U"):
        assert text not in message, message
    # Each list once, and never without the check: the same request with the same list fails the same way.
    assert [trust for trust, _ in attempts] == ["certifi", "system"]
    for _, options in attempts:
        assert not options.get("nocheckcertificate")
    assert not https_site.requests  # nothing was ever sent over a connection that was not trusted
    assert not list((tmp_path / "cache" / "videos").glob(f"{dl.WORK_PREFIX}*"))


def test_the_other_list_is_not_tried_for_errors_that_are_not_about_the_certificate(local_site, attempts, tmp_path):
    with pytest.raises(dl.DownloadError) as caught:
        dl.download(f"{local_site}/missing.mp4", Settings(cache_dir=tmp_path / "cache"))

    assert caught.value.kind == "VIDEO_UNAVAILABLE"
    assert "does not have this video" in str(caught.value)
    assert len(attempts) == 1


@pytest.fixture
def local_site(clip, tmp_path):
    root = tmp_path / "plain"
    root.mkdir()
    shutil.copy(clip, root / "reel.mp4")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    handler.log_message = lambda *args, **kwargs: None
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


@pytest.mark.parametrize(
    ("settings", "order"),
    [
        ({}, ["certifi", "system"]),
        ({"SSL_CERT_FILE": "/etc/company-ca.pem"}, ["system", "certifi"]),
        ({"SSL_CERT_DIR": "/etc/company-certs"}, ["system", "certifi"]),
        ({"SSL_CERT_FILE": "  "}, ["certifi", "system"]),  # an empty field of an app's settings form
    ],
)
def test_the_certificate_lists_come_in_the_order_the_user_chose(monkeypatch, settings, order):
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    assert dl.trust_stores() == order


def test_the_computers_list_is_yt_dlps_no_certifi_option(tmp_path):
    settings = Settings(cache_dir=tmp_path)
    assert "no-certifi" in dl.build_options(settings, tmp_path, trust="system")["compat_opts"]
    assert "compat_opts" not in dl.build_options(settings, tmp_path, trust="certifi")


def test_yt_dlp_still_reads_the_no_certifi_option(tmp_path):
    """The option is how reel-lens picks the computer's list; a yt-dlp without it would silently use certifi."""
    import yt_dlp

    with yt_dlp.YoutubeDL(dl.build_options(Settings(cache_dir=tmp_path), tmp_path, trust="system")) as ydl:
        handler = next(iter(ydl._request_director.handlers.values()))
        assert handler.prefer_system_certs is True


# --- JavaScript runtimes ---


def _program(folder: Path, name: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (f"{name}.exe" if sys.platform == "win32" else name)
    path.write_text("#!/bin/sh\necho v22.0.0\n", encoding="utf-8")
    path.chmod(0o755)
    return path


@pytest.fixture
def empty_path(tmp_path, monkeypatch):
    """A PATH and a Python scripts folder without any runtime, like the PATH a Mac app gets from launchd."""
    empty = tmp_path / "empty-path"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    monkeypatch.setattr(programs.sysconfig, "get_path", lambda name, *args, **kwargs: str(empty))
    return empty


@pytest.fixture
def every_runtime(tmp_path, monkeypatch, empty_path):
    """A PATH with every runtime yt-dlp knows."""
    folder = tmp_path / "runtimes"
    for name in ("deno", "node", "bun", "qjs", "quickjs"):
        _program(folder, name)
    monkeypatch.setenv("PATH", str(folder))
    monkeypatch.setattr(programs, "known_folders", lambda name: [])
    return folder


def test_node_is_offered_to_yt_dlp_next_to_deno_and_nothing_without_restrictions(tmp_path, every_runtime):
    runtimes = dl.build_options(Settings(cache_dir=tmp_path), tmp_path)["js_runtimes"]
    assert list(runtimes) == ["deno", "node"]  # never bun (no restrictions) or quickjs
    assert all(Path(entry["path"]).parent == every_runtime for entry in runtimes.values())


def test_yt_dlp_accepts_the_runtimes(tmp_path, every_runtime):
    """yt-dlp refuses runtime names it does not know when it starts, so a rename in a new yt-dlp shows here."""
    import yt_dlp

    with yt_dlp.YoutubeDL(dl.build_options(Settings(cache_dir=tmp_path), tmp_path)) as ydl:
        assert set(ydl.params["js_runtimes"]) == {"deno", "node"}


def test_a_runtime_that_was_not_found_is_left_out(tmp_path, monkeypatch, empty_path):
    """Given a runtime without a path, yt-dlp searches for it itself, in the working folder first. Given none,
    it uses none, and says so in the warning that gives the install hint."""
    import yt_dlp

    monkeypatch.setattr(programs, "known_folders", lambda name: [])
    assert dl.js_runtime_options() == {}
    with yt_dlp.YoutubeDL(dl.build_options(Settings(cache_dir=tmp_path), tmp_path)) as ydl:
        assert ydl.params["js_runtimes"] == {}  # not yt-dlp's default, which is Deno found its own way


def test_a_runtime_in_the_working_folder_is_not_run(tmp_path, monkeypatch, empty_path):
    """An AI app often starts reel-lens in a project folder, and whoever wrote the project could have put a
    node or node.exe there; yt-dlp runs the runtime it gets. Windows' own search looks there first."""
    project = tmp_path / "project"
    for name in ("deno", "node"):
        _program(project, name)
    monkeypatch.chdir(project)
    monkeypatch.setattr(programs, "known_folders", lambda name: [])
    monkeypatch.setenv("PATH", os.pathsep.join([str(empty_path), "", ".", "project"]))

    assert programs.find_program("node") is None
    assert programs.find_program("deno") is None
    assert dl.js_runtime_options() == {}


def test_the_working_folder_counts_when_path_names_it(tmp_path, monkeypatch, empty_path):
    project = tmp_path / "project"
    node = _program(project, "node")
    monkeypatch.chdir(project)
    monkeypatch.setattr(programs, "known_folders", lambda name: [])
    monkeypatch.setenv("PATH", str(project))
    assert Path(programs.find_program("node")) == node


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no execute bit")
def test_a_file_that_cannot_be_run_is_not_taken(tmp_path, monkeypatch, empty_path):
    folder = tmp_path / "bin"
    _program(folder, "deno").chmod(0o644)
    monkeypatch.setenv("PATH", str(folder))
    monkeypatch.setattr(programs, "known_folders", lambda name: [folder])
    assert programs.find_program("deno") is None


def test_no_folder_that_every_windows_account_can_create_is_searched(monkeypatch, tmp_path):
    """Without Chocolatey, any account can create C:\\ProgramData\\chocolatey\\bin and put node.exe there."""
    program_data = str(tmp_path / "ProgramData")
    monkeypatch.setenv("ProgramData", program_data)
    monkeypatch.setenv("ALLUSERSPROFILE", program_data)
    for name in ("deno", "node"):
        folders = programs.known_folders(name, platform="win32")
        assert folders, "the Windows folders are listed"
        assert not [f for f in folders if str(f).startswith(program_data) or "chocolatey" in str(f).lower()]


def test_a_runtime_on_path_is_used_as_found(tmp_path, monkeypatch, empty_path):
    on_path = _program(tmp_path / "bin", "deno")
    monkeypatch.setenv("PATH", str(on_path.parent))
    assert Path(programs.find_program("deno")) == on_path


def test_a_runtime_outside_path_is_found_in_its_usual_folder(tmp_path, monkeypatch, empty_path):
    """Regression: a Mac app started from the Dock gets launchd's short PATH, so yt-dlp found no Deno or
    Node.js that Homebrew or the official installers put in their usual folders."""
    deno = _program(Path.home() / ".deno" / "bin", "deno")
    monkeypatch.setattr(programs, "known_folders", lambda name: [Path.home() / ".deno" / "bin"] if name == "deno" else [])

    assert Path(programs.find_program("deno")) == deno
    assert programs.find_program("node") is None
    runtimes = dl.js_runtime_options()
    assert runtimes == {"deno": {"path": str(deno)}}


def test_a_runtime_installed_into_reel_lenss_own_environment_is_found(tmp_path, monkeypatch, empty_path):
    """pip and uv put a package's programs next to Python (yt-dlp[deno] brings Deno that way)."""
    scripts = tmp_path / "venv-bin"
    deno = _program(scripts, "deno")
    monkeypatch.setattr(programs.sysconfig, "get_path", lambda name, *args, **kwargs: str(scripts))
    monkeypatch.setattr(programs, "known_folders", lambda name: [])
    assert Path(programs.find_program("deno")) == deno


def test_the_newest_node_of_nvm_comes_first(tmp_path):
    versions = Path.home() / ".nvm" / "versions" / "node"
    for version in ("v20.19.0", "v22.4.1", "v22.12.0", "not-a-version"):
        (versions / version / "bin").mkdir(parents=True)
    nvm = [folder for folder in programs.known_folders("node") if ".nvm" in folder.parts]
    assert [folder.parent.name for folder in nvm] == ["v22.12.0", "v22.4.1", "v20.19.0"]


@pytest.mark.skipif(sys.platform == "win32", reason="the folders of Homebrew and the Mac and Linux installers")
def test_the_folders_a_short_path_leaves_out_are_searched():
    folders = programs.known_folders("node")
    for folder in (Path("/opt/homebrew/bin"), Path("/usr/local/bin")):
        assert folder in folders
    assert Path.home() / ".deno" / "bin" in programs.known_folders("deno")


def test_a_computer_without_a_home_folder_still_searches_the_other_folders(monkeypatch):
    def no_home():
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", no_home)
    folders = programs.known_folders("deno")
    assert not any(".deno" in f.parts or ".local" in f.parts for f in folders)
    dl.js_runtime_options()  # a download must not fail for it


def test_yt_dlps_warning_about_a_missing_runtime_is_kept(capsys):
    logger = dl._StderrLogger()
    logger.warning(
        "[youtube] No supported JavaScript runtime could be found. Only deno is enabled by default; to use another "
        "runtime add  --js-runtimes RUNTIME[:PATH]  to your command/config."
    )
    assert logger.js_runtime_missing and not logger.challenge_failed
    logger.warning("[youtube] abc: n challenge solving failed: Some formats may be missing.")
    assert logger.challenge_failed
    assert capsys.readouterr().out == ""  # stdout carries the MCP protocol


def test_a_missing_runtime_is_named_instead_of_an_update():
    message = "ERROR: [youtube] abc: Requested format is not available. Use --list-formats for a list of available formats"
    explained = dl.explain_download_error(message, update_note="NOTE", js_runtime_missing=True)
    assert "install Deno" in explained and "Node.js 22" in explained
    assert "NOTE" not in explained
    # The same error with a runtime at hand may well be fixed by a newer yt-dlp.
    assert dl.explain_download_error(message, update_note="NOTE").endswith("NOTE")


def test_a_missing_runtime_does_not_explain_errors_it_cannot_cause():
    explained = dl.explain_download_error("ERROR: [youtube] abc: Private video", js_runtime_missing=True)
    assert "Deno" not in explained


# --- what a failure is called, and what the message says ---


@pytest.mark.parametrize(
    ("message", "kind"),
    [
        (CERTIFICATE_ERROR, "SSL_CERTIFICATE_ERROR"),
        (PROXY_REFUSED, "PROXY_ERROR"),
        ("ERROR: [Foo] abc: Unable to download webpage: <urlopen error [Errno -2] Name or service not known>", "DNS_ERROR"),
        ("ERROR: [Foo] abc: Unable to download webpage: [Errno 11001] getaddrinfo failed" + FOOTER, "DNS_ERROR"),
        ("ERROR: [Foo] abc: Unable to download webpage: The read operation timed out" + FOOTER, "NETWORK_TIMEOUT"),
        ("ERROR: [Foo] abc: Unable to download webpage: [Errno 104] Connection reset by peer", "CONNECTION_ERROR"),
        ("ERROR: unable to download video data: [Errno 111] Connection refused", "CONNECTION_ERROR"),
        ("ERROR: [Foo] abc: [SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol" + FOOTER, "CONNECTION_ERROR"),
        ("ERROR: unable to download video data: HTTP Error 403: Forbidden", "HTTP_403"),
        ("ERROR: [Foo] abc: Unable to download webpage: HTTP Error 429: Too Many Requests", "HTTP_429"),
        ("ERROR: [Foo] abc: Unable to download webpage: HTTP Error 503: Service Unavailable" + FOOTER, "HTTP_5XX"),
        ("ERROR: [Foo] abc: HTTP Error 404: Not Found", "VIDEO_UNAVAILABLE"),
        ("ERROR: [youtube] abc: Video unavailable. This video has been removed by the uploader", "VIDEO_UNAVAILABLE"),
        ("ERROR: [youtube] abc: Video unavailable. This video is not available in your country", "GEO_RESTRICTED"),
        ("ERROR: [youtube] abc: Private video. Sign in if you've been granted access to this video", "PRIVATE_VIDEO"),
        ("ERROR: [Instagram] abc: This account is private", "PRIVATE_VIDEO"),
        ("ERROR: [youtube] abc: Sign in to confirm your age. This video may be inappropriate for some users.", "AGE_RESTRICTED"),
        (
            "ERROR: [youtube] abc: Sign in to confirm you\u2019re not a bot. Use --cookies-from-browser or --cookies for "
            "the authentication.",
            "BOT_CHECK",
        ),
        ("ERROR: [Instagram] abc: Requested content is not available, rate-limit reached or login required", "AUTHENTICATION_REQUIRED"),
        ("ERROR: [Foo] abc: This video is DRM protected", "DRM_PROTECTED"),
        ("ERROR: [Foo] abc: Requested format is not available. Use --list-formats", "FORMAT_UNAVAILABLE"),
        ("ERROR: [youtube] abc: n challenge solving failed: Some formats may be missing", "JAVASCRIPT_CHALLENGE_FAILED"),
        ("ERROR: Unsupported URL: https://example.test/page", "UNSUPPORTED_URL"),
        ("ERROR: Postprocessing: ffmpeg exited with code 1", "FFMPEG_ERROR"),
        ("ERROR: unable to write data: [Errno 28] No space left on device", "INSUFFICIENT_DISK_SPACE"),
        ("ERROR: unable to open for writing: [Errno 13] Permission denied: 'x.part'", "CACHE_FOLDER_ERROR"),
        ("ERROR: [Foo] abc: Unable to extract title" + FOOTER, "EXTRACTOR_ERROR"),
        ("ERROR: [Foo] abc: Something odd", "UNKNOWN_ERROR"),
    ],
)
def test_failures_get_their_kind(message, kind):
    assert kind in dl.KINDS
    assert dl.classify_download_error(message) == kind


@pytest.mark.parametrize("message", [CERTIFICATE_ERROR, PROXY_REFUSED])
def test_connection_failures_get_no_update_note_despite_yt_dlps_sentence(message):
    """Regression: yt-dlp adds its "please report this issue" sentence to certificate and proxy errors, and
    reel-lens took the sentence for a sign of an old yt-dlp, so the advice was to update it."""
    explained = dl.explain_download_error(message, update_note="NOTE")
    assert "NOTE" not in explained
    assert "report this issue" not in explained


def test_the_proxy_is_named_as_the_one_that_refused():
    explained = dl.explain_download_error(PROXY_REFUSED, update_note="NOTE")
    assert "proxy" in explained.split("ProxyError")[-1].lower()
    assert "HTTPS_PROXY" in explained


def test_youtubes_bot_check_gets_its_own_advice_not_a_login_hint():
    message = (
        "ERROR: [youtube] abc: Sign in to confirm you're not a bot. Use --cookies-from-browser or --cookies for "
        "the authentication. See  https://github.com/yt-dlp/yt-dlp/wiki/FAQ#how-do-i-pass-cookies-to-yt-dlp  for how "
        "to manually pass cookies."
    )
    explained = dl.explain_download_error(message, update_note="NOTE")
    assert "cloud servers, VPNs" in explained
    assert explained.count("REEL_LENS_COOKIES_FROM_BROWSER") == 1
    assert "NOTE" not in explained


@pytest.mark.parametrize(
    ("error", "kind"),
    [
        ("CertificateVerifyError", "SSL_CERTIFICATE_ERROR"),
        ("ProxyError", "PROXY_ERROR"),
        ("TransportError", "UNKNOWN_ERROR"),
    ],
)
def test_the_exception_behind_the_error_decides_where_the_text_does_not_say(error, kind):
    """yt-dlp keeps the network error in exc_info and cause; its text may not name it."""
    import yt_dlp.networking.exceptions as net
    import yt_dlp.utils

    cause = getattr(net, error)("boom")
    inner = yt_dlp.utils.ExtractorError("Unable to download webpage: boom", cause=cause, expected=True)
    outer = yt_dlp.utils.DownloadError("ERROR: [Foo] abc: Unable to download webpage: boom", (type(inner), inner, None))

    chain = dl.failure_chain(outer)
    assert cause in chain and inner in chain
    assert dl.classify_download_error(str(outer), chain) == kind


def test_a_full_disk_is_found_by_its_error_number():
    error = OSError(28, "There is not enough space on the disk")
    assert dl.classify_download_error("ERROR: unable to write data", [error]) == "INSUFFICIENT_DISK_SPACE"


def test_a_proxy_that_refuses_is_reported_as_the_proxy(tmp_path, monkeypatch):
    """End to end through yt-dlp: a proxy that answers CONNECT with 403, as a cloud or company proxy does for a
    site it does not allow."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()

    def refuse():
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            with conn:
                conn.recv(65536)
                conn.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")

    threading.Thread(target=refuse, daemon=True).start()
    proxy = f"http://127.0.0.1:{listener.getsockname()[1]}"
    for name in ("HTTPS_PROXY", "https_proxy"):
        monkeypatch.setenv(name, proxy)
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    try:
        with pytest.raises(dl.DownloadError) as caught:
            dl.download("https://videos.example.test/reel.mp4", Settings(cache_dir=tmp_path / "cache"))
    finally:
        listener.close()

    assert caught.value.kind == "PROXY_ERROR"
    assert "This yt-dlp is" not in str(caught.value)
    assert str(caught.value).endswith("The proxy answered HTTP 403.")
    assert "127.0.0.1" not in str(caught.value) + caught.value.quote  # a company's own network
    assert "HTTPS_PROXY" in str(caught.value)


def test_every_kind_a_download_error_can_carry_is_listed():
    """Each kind that download.py raises or returns is one of KINDS, so a count of failures never misses one."""
    import ast

    tree = ast.parse(Path(dl.__file__).read_text(encoding="utf-8"))
    used = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "DownloadError" and len(node.args) == 2:
            if isinstance(node.args[1], ast.Constant):
                used.add(node.args[1].value)
        if isinstance(node, ast.FunctionDef) and node.name == "classify_download_error":
            used |= {ret.value.value for ret in ast.walk(node) if isinstance(ret, ast.Return)}
    assert len(used) > 20
    assert used <= set(dl.KINDS), used - set(dl.KINDS)
    assert len(set(dl.KINDS)) == len(dl.KINDS)


def test_a_refused_connection_is_not_called_a_time_out(tmp_path):
    """urllib3's NewConnectionError, raised for a refused connection, is a subclass of its ConnectTimeoutError,
    so a refused connection was reported as a site that did not answer in time."""
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        port = closed.getsockname()[1]  # nothing listens there once the socket is closed
    with pytest.raises(dl.DownloadError) as caught:
        dl.download(f"http://127.0.0.1:{port}/reel.mp4", Settings(cache_dir=tmp_path / "cache"))
    assert caught.value.kind == "CONNECTION_ERROR"
    assert "did not answer in time" not in str(caught.value)


# --- reel-lens-mcp --doctor --network (doctor.py) ---


def _host(site: HttpsSite) -> str:
    return site.url.split("/")[2]


def test_the_doctor_says_which_certificate_list_trusts_a_site(https_site, monkeypatch):
    """A site behind a company proxy: trusted by the computer, unknown to certifi. reel-lens reaches it (it tries
    both lists), so the line is no failure, but it says which list worked."""
    from reel_lens import doctor

    _computer_trusts(monkeypatch, https_site.ca_file)
    [(status, host, text)] = doctor.check_network((_host(https_site),))
    assert (status, host) == (doctor.OK, _host(https_site))
    assert text.startswith(f"reachable with {dl.TRUST_NAMES['system']}, not with {dl.TRUST_NAMES['certifi']} (")
    assert "certificate" in text and text.endswith("reel-lens tries both")


def test_the_doctor_fails_a_site_no_list_trusts(https_site):
    from reel_lens import doctor

    [(status, _, text)] = doctor.check_network((_host(https_site),))
    assert status == doctor.FAIL and text.startswith("not reachable: ") and "certificate" in text


def test_the_doctor_fails_a_host_that_refuses_the_connection():
    from reel_lens import doctor

    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        port = closed.getsockname()[1]
    [(status, _, text)] = doctor.check_network((f"127.0.0.1:{port}",))
    assert status == doctor.FAIL and text.startswith("not reachable: ")


def test_the_doctor_tries_the_network_only_when_asked(https_site, monkeypatch, capsys, cache_env):
    from reel_lens import doctor

    _computer_trusts(monkeypatch, https_site.ca_file)
    monkeypatch.setattr(doctor, "HOSTS", (_host(https_site),))
    assert doctor.main([]) == 0
    assert _host(https_site) not in capsys.readouterr().err
    assert doctor.main(["--network"]) == 0
    err = capsys.readouterr().err
    assert f"Trying HTTPS to {_host(https_site)};" in err
    assert re.search(rf"^ok +{re.escape(_host(https_site))} +reachable with ", err, re.M), err
