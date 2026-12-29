"""Fetch Whisper models from the Hugging Face Hub, resumable and with stall detection.

huggingface_hub waits forever when a CDN connection stalls or slows to a trickle. That was
measured on Windows in December 2026 and turned the first transcript into an endless hang.
faster-whisper needs only a handful of files, so we download them ourselves: an attempt that
moves less than ``min_bytes`` within ``window_s`` seconds is dropped and resumed with an
HTTP Range request on a fresh connection. Large files are checked against their SHA-256.

When the Hub says "not now" (HTTP 429 rate limit, or a temporary 5xx), we pause before the next
try: as long as it asks for, else 1, 2, 4 ... seconds, within one time budget per model. Retrying at
once only used up the attempts in under two seconds (seen in CI in December 2026). The budget is
short on purpose: a tool call has to answer within the client's limit (Claude Desktop: 180 s), and
a note with the frames beats a timeout without them.

The models faster-whisper knows are pinned in PINNED: one revision each, with every file's size and
SHA-256. So they need no call to the Hub's API, whose rate limit is the lower one (500 requests per
5 minutes without an account, against 3,000 for files), and every file is checked, not only the
large ones. Other repos (REEL_LENS_WHISPER_MODEL=org/name) still ask the API for their file list.

A user's HF_TOKEN goes to the Hub for its higher limits, but only to HF_ENDPOINT itself, never to
the CDN or any other host a redirect points to (urllib would copy it there), never over plain HTTP
to another machine (requests to this machine skip any proxy), and never into a log line or a message,
not even when a server echoes it back (a value under 8 characters is a placeholder and stays as it is).
A proxy's own user and password don't follow a redirect either.

Messages go to the model as reel-lens's own words, outside the fence for untrusted text. So they carry
nothing a server chose (a reason phrase, a redirect address, a status line: see _brief), not the value of
HF_ENDPOINT (it may hold a password) and no file path from an OS error (a listed file name can carry the
token); the log keeps the details, without the token.

Several servers share the model folder (Claude Desktop starts every local server twice), so a download
holds a lock per model (locks.file_lock). Two downloads of one model wrote the same partial file: one
moved it into place while the other still needed it (FileNotFoundError ... model.bin.part), or one cut
it off under the other.
"""

from __future__ import annotations

import fnmatch
import hashlib
import http.client
import ipaddress
import json
import math
import os
import re
import time
from dataclasses import dataclass
from datetime import timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from . import __version__
from .locks import LockTimeout, file_lock
from .log import log
from .proxy import PROXY_UNREADABLE, unreadable_proxy

# The files faster_whisper.utils.download_model asks the Hub for.
ALLOW_PATTERNS = ("config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*")
MARKER = "reel-lens-complete.json"
USER_AGENT = f"reel-lens-mcp/{__version__}"
# Answers that mean "not now": worth another try after a pause.
RETRY_LATER = frozenset({408, 429, 500, 502, 503, 504})
# Answers that won't change on another try.
REFUSED = frozenset({401, 403, 404})
# A wait hint above this is nonsense; it is cut down so it stays a finite number of seconds.
LONGEST_HINT_S = 7 * 24 * 3600.0
# How long a call waits for another reel-lens process or call that is downloading the same model. Like
# FetchPolicy.max_wait_s it leaves the rest of the tool call room within Claude Desktop's 180 s: the small
# model is 0.46 GB, which many connections don't fetch in that time, and a note with the frames beats a
# timeout without them. The download itself goes on in the other process.
MODEL_LOCK_WAIT_S = 60.0

# name, size in bytes, SHA-256
PinnedFile = tuple[str, int, str]
# Every repo faster-whisper 1.2.1 knows (faster_whisper.utils._MODELS) -> (revision, files): the
# revision of main on 2026-12-07 and the files faster_whisper.utils.download_model asks for. Measured
# from GitHub Actions: SHA-256 as the Hub lists it for LFS files (model.bin), the others downloaded and
# hashed after their git blob id matched the Hub's. Sizes and blob ids cross-checked over a second
# connection. A model renamed on the Hub (mobiuslabsgmbh -> dropbox-dash) still answers at the old name.
PINNED: dict[str, tuple[str, tuple[PinnedFile, ...]]] = {
    "Systran/faster-distil-whisper-large-v2": ("fe9b404fc56de3f7c38606ef9ba6fd83526d05e4", (
        ("config.json", 2657, "721df87877126490ba0060bbecac3e75d66ea49daceed46c376c59680cdd922f"),
        ("model.bin", 1512556667, "b415593cd109c0418d42ecb106c40ae45c8229cb4090e67db12243901e071ab3"),
        ("preprocessor_config.json", 339, "a6a76d28c93edb273669eb9e0b0636a2bddbb1272c3261e47b7ca6dfdbac1b8d"),
        ("tokenizer.json", 2481187, "56633aee7338579d67d4ee85651f79f690c640d13a652465e5afbe79c437dfa8"),
        ("vocabulary.json", 1068103, "5ad28279db5e546349708b9a74736e2c018737ac5a600f1048f1f26c99b85b47"),
    )),
    "Systran/faster-distil-whisper-large-v3": ("c3058b475261292e64a0412df1d2681c06260fab", (
        ("config.json", 2690, "90c55f775cc4e0bb17293d0bf12f96557a486f20dea886fabd8e6075a3588b21"),
        ("model.bin", 1512927867, "b79368e19b6623813609431a6e5ee309a71506701ebc49fd7820e692dec7c5f5"),
        ("preprocessor_config.json", 340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
        ("tokenizer.json", 2480617, "6d8cbd7cd0d8d5815e478dac67b85a26bbe77c1f5e0c6d76d1ce2abc0e5f21ca"),
        ("vocabulary.json", 1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
    )),
    "Systran/faster-distil-whisper-medium.en": ("80ddfce281f77766d8943d63109199fc8145dfa5", (
        ("config.json", 2574, "8fbd09f4b35e38db19b1cf43ed4d812b8da7c6b791aafbc93b37dc82f198ab70"),
        ("model.bin", 788826555, "d4cb75d823dcd2647191064da76f026774c06c036908f38456165368d0e2d66a"),
        ("preprocessor_config.json", 339, "a6a76d28c93edb273669eb9e0b0636a2bddbb1272c3261e47b7ca6dfdbac1b8d"),
        ("tokenizer.json", 2405678, "79eb6cded9fd5d31cc83def0bc5fc9b3afa4973df1da4c7fbc89c44adfa8fe32"),
        ("vocabulary.json", 825480, "4dadfee7c4a871665f65c06037f5f5ec893fb2d7f5eb4cf11063618e31dbe11a"),
    )),
    "Systran/faster-distil-whisper-small.en": ("ef77d90526ccd62cde3808ee70626a01e5cf83e4", (
        ("config.json", 2812, "b571ae8022a34c1df50876a65b5f813a5c22e5ee3b87bc0e4db5662dfc9c2c3d"),
        ("model.bin", 332308257, "1187de3982cdcf962a2fb8f797e429fb4651b875b18fe9ce50b58b52fc9072b7"),
        ("preprocessor_config.json", 339, "a6a76d28c93edb273669eb9e0b0636a2bddbb1272c3261e47b7ca6dfdbac1b8d"),
        ("tokenizer.json", 2405466, "c9c77688528c0509abbd41873edab16384b8f041531b1d3092ab4d1d83a02a50"),
        ("vocabulary.json", 825480, "4dadfee7c4a871665f65c06037f5f5ec893fb2d7f5eb4cf11063618e31dbe11a"),
    )),
    "Systran/faster-whisper-base": ("ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66", (
        ("config.json", 2309, "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a"),
        ("model.bin", 145217532, "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9"),
        ("tokenizer.json", 2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
        ("vocabulary.txt", 459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    )),
    "Systran/faster-whisper-base.en": ("3d3d5dee26484f91867d81cb899cfcf72b96be6c", (
        ("config.json", 2227, "f3bc3821e9fc76a27bae538e11ae5b677dcdd352b4600429ce7951d398569aeb"),
        ("model.bin", 145216508, "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef"),
        ("tokenizer.json", 2128466, "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
        ("vocabulary.txt", 422309, "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
    )),
    "Systran/faster-whisper-large-v1": ("b07c8d4be0be90092aa01a29c975077acb8d15c9", (
        ("config.json", 2352, "98eb866f6d98c38224aa2f13fc9854f75fa01280714e945f7e803aa8b16e2b4b"),
        ("model.bin", 3086912962, "a3cce8081a5414206ab09a80aa410ebf9965feef52adafeead13f4a83398b1d1"),
        ("tokenizer.json", 2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
        ("vocabulary.txt", 459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    )),
    "Systran/faster-whisper-large-v2": ("f0fe81560cb8b68660e564f55dd99207059c092e", (
        ("config.json", 2796, "d86b7a7664a12559d644aa210a32ce9a7e03913e794b7ea4fb7182de69e273a7"),
        ("model.bin", 3086912962, "bf2a9746382e1aa7ffff6b3a0d137ed9edbd9670c3b87e5d35f5e85e70d0333a"),
        ("tokenizer.json", 2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
        ("vocabulary.txt", 459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    )),
    "Systran/faster-whisper-large-v3": ("edaa852ec7e145841d8ffdb056a99866b5f0a478", (
        ("config.json", 2394, "a9306624f5ec14270a014b647e5c316b6e03a662c369758d1b90697a7b0655b9"),
        ("model.bin", 3087284237, "69f74147e3334731bc3a76048724833325d2ec74642fb52620eda87352e3d4f1"),
        ("preprocessor_config.json", 340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
        ("tokenizer.json", 2480617, "6d8cbd7cd0d8d5815e478dac67b85a26bbe77c1f5e0c6d76d1ce2abc0e5f21ca"),
        ("vocabulary.json", 1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
    )),
    "Systran/faster-whisper-medium": ("08e178d48790749d25932bbc082711ddcfdfbc4f", (
        ("config.json", 2257, "3622a2ddc41ec0e0fd4e68c13c6830f03b90c38d89aaad184de02c8c642cf807"),
        ("model.bin", 1527906378, "9b45e1009dcc4ab601eff815b61d80e60ce3fd8c74c1a14f4a282258286b51ae"),
        ("tokenizer.json", 2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
        ("vocabulary.txt", 459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    )),
    "Systran/faster-whisper-medium.en": ("a29b04bd15381511a9af671baec01072039215e3", (
        ("config.json", 2643, "4a1848ebabe7938d9797c15a2e8e4ce1d36e6fd4a43d096ae5955257c67c7962"),
        ("model.bin", 1527904330, "11b220779aea4c6f3ce9d2549c8a95ea869ed84066864b999531ef53e594fe5b"),
        ("tokenizer.json", 2128466, "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
        ("vocabulary.txt", 422309, "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
    )),
    "Systran/faster-whisper-small": ("536b0662742c02347bc0e980a01041f333bce120", (
        ("config.json", 2370, "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
        ("model.bin", 483546902, "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
        ("tokenizer.json", 2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
        ("vocabulary.txt", 459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    )),
    "Systran/faster-whisper-small.en": ("d1d751a5f8271d482d14ca55d9e2deeebbae577f", (
        ("config.json", 2657, "666a9605530ac1f61fa8177f3702b4dacec9966749e42610839fcc32661d5fae"),
        ("model.bin", 483545366, "62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a"),
        ("tokenizer.json", 2128466, "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
        ("vocabulary.txt", 422309, "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
    )),
    "Systran/faster-whisper-tiny": ("d90ca5fe260221311c53c58e660288d3deb8d356", (
        ("config.json", 2249, "a73a28cdfe1c43ccc7202fa333d1f89c202477271407ae9a7f19afa52039cac8"),
        ("model.bin", 75538270, "dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1"),
        ("tokenizer.json", 2203239, "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
        ("vocabulary.txt", 459861, "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
    )),
    "Systran/faster-whisper-tiny.en": ("0d3d19a32d3338f10357c0889762bd8d64bbdeba", (
        ("config.json", 2317, "14b1b421a90349bc551b881461426b561a874049cb9e4c4864f2ca384f6a7cc5"),
        ("model.bin", 75537502, "1a5afae06a4db91c975c9a9d78be5cc110ee4ea022ad57d55492e4550e936b2a"),
        ("tokenizer.json", 2128466, "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
        ("vocabulary.txt", 422309, "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
    )),
    "distil-whisper/distil-large-v3.5-ct2": ("9793ccc07920e0f830e1dba0343efcdf0ef8c903", (
        ("config.json", 2690, "90c55f775cc4e0bb17293d0bf12f96557a486f20dea886fabd8e6075a3588b21"),
        ("model.bin", 1512927867, "c58b88b8585ffcd2135fddaaf421ce72cb223b32edea70d156aed1dea319a119"),
        ("preprocessor_config.json", 340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
        ("tokenizer.json", 2480645, "b3c8202bbf06d8ee4232c5984baa563784ac4737e2e7fdc42fa180200d3cfcdb"),
        ("vocabulary.json", 1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
    )),
    "mobiuslabsgmbh/faster-whisper-large-v3-turbo": ("0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf", (
        ("config.json", 2263, "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e"),
        ("model.bin", 1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
        ("preprocessor_config.json", 340, "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
        ("tokenizer.json", 2710337, "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
        ("vocabulary.json", 1068114, "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
    )),
}

# The recogniser sounds.py listens with, pinned the same way (revision of main on 2026-12-22, where the Hub lists
# this SHA-256): CED-tiny, exported to ONNX and to 8 bit numbers by the sherpa-onnx project. The card of this repo
# names no licence, only the source code it was made from, github.com/RicherMans/CED (GPL-3.0; nothing of it is used
# here). The authors publish the same weights themselves under Apache-2.0: huggingface.co/mispeech/ced-tiny.
SOUND_MODEL = "k2-fsa/sherpa-onnx-ced-tiny-audio-tagging-2024-04-19"
SOUND_FILES: tuple[str, tuple[PinnedFile, ...]] = ("efe3a5cfad74e56598d855d055006903adc00e38", (
    ("model.int8.onnx", 6133417, "73aa22e783115f6a4ae169b36089907e07d0fd44795595eddea9c1bfc74cc945"),
))

_sleep = time.sleep  # tests replace it to record the pauses instead of waiting


def _hide_token(text: str) -> str:
    """text without the value of HF_TOKEN. A server that got the token could echo it in a reason phrase
    or a listed file name, and messages from here reach the log and the tool result. It could also
    change the spelling, so the value is found in any letter case and with any of its characters
    written as %XX; other encodings are not looked for. Values under 8 characters are placeholders, not
    tokens (Hugging Face's are much longer); replacing every "e" would garble each message and give the
    value away."""
    token = os.environ.get("HF_TOKEN", "").strip()
    if len(token) < 8:
        return text
    spelled = "".join(
        "(?:{}|{})".format(re.escape(letter), "".join(f"%{byte:02x}" for byte in letter.encode("utf-8")))
        for letter in token
    )
    return re.sub(spelled, "<HF_TOKEN>", text, flags=re.IGNORECASE)


def _log(text: str) -> None:
    """This module's way to write to the log, without HF_TOKEN: names and reasons can come from the server."""
    log(_hide_token(text))


class ModelDownloadError(Exception):
    """The model could not be downloaded. The message is meant for the model and the user."""

    def __init__(self, message: str) -> None:
        super().__init__(_hide_token(message))


@dataclass(frozen=True)
class FetchPolicy:
    window_s: float = 15.0
    min_bytes: int = 1024 * 1024
    attempts: int = 12
    chunk: int = 1 << 16
    # Pauses after "not now" answers: what the Hub asks for, at least backoff_s * 2**n, at most
    # backoff_max_s unless the Hub asks for more, and max_wait_s in total per model. A wait the
    # budget can't cover ends the download at once, with a note saying when to try again.
    # 60 s leave the model download, frames and transcript room within Claude Desktop's 180 s
    # tool-call limit (Chat and Cowork, unless mcpToolTimeoutSec is set); Hugging Face's
    # rate-limit window is 300 s, so many 429s name a longer wait and end at once.
    backoff_s: float = 1.0
    backoff_max_s: float = 30.0
    max_wait_s: float = 60.0


def endpoint() -> str:
    return os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")


def _check_endpoint() -> None:
    """Refuse an HF_ENDPOINT that is no plain web address, before any request and without repeating it.
    HF_ENDPOINT=https://user:password@host put the password into the log and the tool result ("nonnumeric
    port: 'password@host'"; urllib takes "user:password@host" for the host), and a value without http://
    or with a space made urllib quote the whole address in its error. reel-lens sends no user name or
    password to a mirror anyway."""
    value = endpoint()
    # Anywhere in the value: in http://user:1234/password@host the "@" is part of the path for urlsplit.
    credentials = "@" in value
    try:
        parts = urlsplit(value)
        usable = (
            parts.scheme in ("http", "https")
            and bool(parts.hostname)
            and parts.port != 0
            and not parts.query
            and not parts.fragment
            and bool(re.fullmatch(r"[\x21-\x7e]+", value))
        )
    except ValueError:  # a port that is no number, an unclosed "["
        usable = False
    if credentials:
        raise ModelDownloadError(
            "HF_ENDPOINT contains a user name or password (https://user:password@host), which reel-lens "
            "does not send, so the Whisper model was not downloaded. Remove that part from HF_ENDPOINT; a "
            "Hugging Face token belongs in HF_TOKEN."
        )
    if not usable:
        raise ModelDownloadError(
            "HF_ENDPOINT is not a web address reel-lens can use, so the Whisper model was not downloaded. "
            "Set it to an address like https://huggingface.co (http or https, a host, optionally a port and "
            "a path, no spaces) or remove it. Its value is not repeated here."
        )


_HUB_NAME = re.compile(r"\w[\w.-]*/\w[\w.-]*", re.ASCII)  # owner/name


def repo_for(model: str) -> str:
    """Map a size like 'small' to its Hub repo, the same way faster-whisper does.

    What looks like a path is refused: it is for own_model() alone, and Hugging Face is only asked for a name."""
    if _HUB_NAME.fullmatch(model):
        return model
    if re.search(r"[/\\:~]", model):
        raise ModelDownloadError(
            "REEL_LENS_WHISPER_MODEL names a folder that is not there. Check the full path and that its drive is "
            "connected, give a model's name instead (small, or owner/name on Hugging Face), or remove the setting."
        )
    try:
        from faster_whisper.utils import _MODELS

        known = dict(_MODELS)
    except Exception:
        known = {}
    if model in known:
        return known[model]
    if known:
        raise ModelDownloadError(
            f"Unknown Whisper model {model!r}. Use one of {', '.join(sorted(known))}, or the full path of a "
            "folder with a model of your own (REEL_LENS_WHISPER_MODEL)."
        )
    return f"Systran/faster-whisper-{model}"


def model_dir(models_root: Path, repo: str) -> Path:
    return models_root / re.sub(r"[^A-Za-z0-9._-]", "--", repo)


def model_bytes(model: str, models_root: Path) -> int:
    """The size of a model's weights, on the disk or as pinned; 0 if neither tells it."""
    own = own_model(model)  # on Windows its path has no "/", so repo_for() would take it for an unknown name
    repo = "" if own else repo_for(model)
    try:
        return ((own or model_dir(models_root, repo)) / "model.bin").stat().st_size
    except OSError:
        return next((size for name, size, _ in PINNED.get(repo, ("", ()))[1] if name == "model.bin"), 0)


@dataclass(frozen=True)
class ModelFile:
    name: str
    size: int | None
    sha256: str | None


def hf_token() -> str | None:
    """The HF_TOKEN the user set, or None. Never logged, never put into a message."""
    token = os.environ.get("HF_TOKEN", "").strip()
    if not token:
        return None
    if not re.fullmatch(r"[\x21-\x7e]+", token):
        # A space or line break would end the header early, and a ValueError from http.client
        # would carry the value into the error message.
        _log("HF_TOKEN holds spaces, line breaks or other characters a token never has; not using it")
        return None
    return token


def _origin(url: str) -> tuple[str, str, int | None]:
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    try:
        port = parts.port or {"https": 443, "http": 80}.get(scheme)
    except ValueError:
        port = -1
    return scheme, (parts.hostname or "").lower(), port


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def token_allowed(url: str) -> bool:
    """True if HF_TOKEN may go with a request for url: the Hub itself (same scheme, host and port as
    HF_ENDPOINT) over HTTPS, or a server on this machine (tests, local mirrors), which _Proxies reaches
    without a proxy."""
    if "@" in urlsplit(url).netloc:
        # urlsplit() takes the host after "@", http.client would connect to the whole "name@host".
        return False
    scheme, host, port = _origin(url)
    if (scheme, host, port) != _origin(endpoint()) or not host:
        return False
    return scheme == "https" or _is_loopback(host)


class _TokenRedirect(HTTPRedirectHandler):
    """Follows redirects as urllib does, but carries the token only where token_allowed says so.

    The token goes into an unredirected header, which urllib never copies to the next request; this
    handler puts it back when the redirect stays on the Hub (a renamed repo, a cached file)."""

    def __init__(self, token: str | None) -> None:
        self.token = token
        self.target = ""  # of the last redirect

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is None:
            return None
        self.target = new.full_url
        # urllib keeps the proxy's user and password (HTTP_PROXY=http://user:pw@proxy) in an ordinary
        # header and copies it here; a target that skips the proxy (this machine, or plain HTTP with only
        # HTTPS_PROXY set) would get them. ProxyHandler adds them again when the proxy is used.
        new.headers.pop("Proxy-authorization", None)
        if self.token and token_allowed(new.full_url):
            new.add_unredirected_header("Authorization", f"Bearer {self.token}")
        return new


class _Proxies(ProxyHandler):
    """The proxy settings of the environment (on Windows and macOS also the system's), except for this
    machine. A proxy elsewhere can't reach this machine's loopback, and plain HTTP through a proxy would
    hand it HF_TOKEN for a local mirror. Only NO_PROXY would exempt 127.0.0.1, and Windows' "<local>"
    exception covers only names without a dot. Other hosts, also those a local mirror redirects to, still
    go through the proxy."""

    def proxy_open(self, req, proxy, type):
        if _is_loopback(urlsplit(req.full_url).hostname or ""):
            return None  # the next handler connects directly
        return super().proxy_open(req, proxy, type)


class _Refused(URLError):
    """A proxy doesn't connect to the server of `url`, and will not do so at the next try."""

    def __init__(self, reason: OSError, code: int, url: str) -> None:
        super().__init__(reason)
        self.code, self.url = code, url


def _open(url: str, timeout: float, headers: dict[str, str] | None = None, token: str | None = None):
    request = Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    if token and token_allowed(url):
        request.add_unredirected_header("Authorization", f"Bearer {token}")
    # A new opener each time, so proxy settings are read when the request is made.
    redirect = _TokenRedirect(token)
    opener = build_opener(redirect, _Proxies())
    try:
        return opener.open(request, timeout=timeout)
    except (URLError, ValueError, http.client.InvalidURL) as exc:
        if refused := TUNNEL_REFUSED.match(str(getattr(exc, "reason", ""))):
            raise _Refused(exc.reason, int(refused[1]), redirect.target or url) from None
        # An HTTP answer or a connection that failed (an OSError behind it) says nothing about the address.
        if isinstance(exc, HTTPError) or isinstance(getattr(exc, "reason", None), OSError) or not unreadable_proxy():
            raise
        raise ModelDownloadError(PROXY_UNREADABLE) from None


# How http.client says that a proxy opened no connection to the server. A 4xx answer stays the same with every try,
# except for these four (Privoxy says 404 when it finds no address for the name just now); a 5xx one can mean that the
# proxy didn't reach the server just now.
TUNNEL_REFUSED = re.compile(r"Tunnel connection failed: (4(?!04|08|25|29)\d\d)\b")


def _not_allowed_message(refused: _Refused) -> str:
    code, server = refused.code, _origin(refused.url)
    if code == 407:
        return (
            "The proxy of this network wants a user name and a password (HTTP 407), so the Whisper model could not be "
            "downloaded. Set HTTPS_PROXY to http://user:password@host:port and restart the app that starts reel-lens. "
            "After the first download everything runs offline."
        )
    if server[1] == "huggingface.co" or server[1].endswith((".huggingface.co", ".hf.co")):
        hosts = "huggingface.co and *.hf.co"
    elif server == _origin(endpoint()):
        hosts = "the server HF_ENDPOINT names"
    else:  # a name some server chose stays out of the message
        _log(f"the proxy of this network doesn't allow {server[1]}, from where the model's files come")
        hosts = "the server the files come from (its name is in reel-lens's log)"
    return (
        f"This network doesn't allow the download of the Whisper model: its proxy refused the connection (HTTP {code}). "
        f"Another try won't help. Ask whoever runs the network to allow {hosts}, or download the model once in another "
        "network; after that everything runs offline."
    )


class _Auth:
    """HF_TOKEN for one model download. If the Hub refuses it (an old or revoked token set for other
    tools), the rest of the download goes on without it: public models need none."""

    def __init__(self) -> None:
        self.token = hf_token()

    def refused(self, exc: HTTPError, what: str) -> bool:
        """True if the request should be repeated without the token. A refusal by a host that never got
        the token (the CDN a redirect points to) says nothing about it."""
        if not self.token or exc.code not in (401, 403) or not token_allowed(exc.url or ""):
            return False
        _log(f"{what}: Hugging Face did not accept HF_TOKEN (HTTP {exc.code}); going on without it")
        self.token = None
        return True


def _seconds(digits: str, extra: int = 0) -> float:
    """A wait in whole seconds plus extra, cut to LONGEST_HINT_S. A long run of digits is not converted
    at all: int() refuses more than 4,300 of them."""
    digits = digits.lstrip("0") or "0"
    if len(digits) > 12:
        return LONGEST_HINT_S
    return min(float(int(digits) + extra), LONGEST_HINT_S)


def server_wait(headers) -> float | None:
    """Seconds the server asks us to wait, or None when it names no time.

    Reads Retry-After (seconds or an HTTP date) and Hugging Face's RateLimit header (IETF draft 9),
    e.g. '"resolvers";r=0;t=55': no requests left in that bucket, reset in 55 s. We wait one second
    more than t, because t counts whole seconds.
    """
    if headers is None:
        return None
    retry_after = str(headers.get("Retry-After") or "").strip()
    # ASCII digits only: str.isdigit() also accepts '²', which float() then rejects.
    if re.fullmatch(r"[0-9]+", retry_after):
        return _seconds(retry_after)
    if retry_after:
        try:
            when = parsedate_to_datetime(retry_after)
        except (TypeError, ValueError, OverflowError):
            when = None
        if when is not None:
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            return min(max(0.0, when.timestamp() - time.time()), LONGEST_HINT_S)
    waits = []
    for item in str(headers.get("RateLimit") or "").split(","):
        left = re.search(r";\s*r=([0-9]+)", item)
        reset = re.search(r";\s*t=([0-9]+)", item)
        if left and reset and not left.group(1).strip("0"):  # r=0; int() refuses over 4,300 digits
            waits.append(_seconds(reset.group(1), extra=1))
    return float(max(waits)) if waits else None


def in_about(asked: float | None) -> str:
    """When to try again, in words, from the seconds a server asks to wait."""
    if not asked or math.isnan(asked):
        return "in a few minutes"
    if asked > 48 * 3600:  # also infinity: no point naming a time
        return "later"
    if asked > 2 * 3600:
        return f"in about {math.ceil(asked / 3600)} hours"
    minutes = max(1, math.ceil(asked / 60))
    return f"in about {minutes} minute{'s' if minutes > 1 else ''}"


def _not_now_message(code: int, asked: float | None) -> str:
    when = in_about(asked)
    if code == 429:
        return (
            "Hugging Face is limiting downloads from this internet connection right now (HTTP 429 Too Many "
            f"Requests), so the Whisper model could not be downloaded. Try again {when}; files already "
            "downloaded are kept. Shared connections (office, university, VPN, CI) reach the limit sooner."
        )
    return (
        f"Hugging Face is not answering normally right now (HTTP {code}), so the Whisper model could not "
        f"be downloaded. Try again {when}; files already downloaded are kept."
    )


class _Patience:
    """Pauses before the next try after a "not now" answer, within one time budget per model."""

    def __init__(self, policy: FetchPolicy) -> None:
        self.policy = policy
        self.waited = 0.0
        self.pauses = 0

    def wait(self, exc: HTTPError, what: str) -> None:
        """Sleep as long as the server asks (at least the backoff), or raise when the budget is spent."""
        asked = server_wait(exc.headers)
        backoff = min(self.policy.backoff_s * 2**self.pauses, self.policy.backoff_max_s)
        delay = max(asked or 0.0, backoff)
        if self.waited + delay > self.policy.max_wait_s:
            raise ModelDownloadError(_not_now_message(exc.code, asked)) from exc
        reason = f"{exc.code} ({exc.reason})"
        _log(f"{what}: Hugging Face answered {reason}; trying again in {delay:.0f} s")
        _sleep(delay)
        self.pauses += 1
        self.waited += delay


def _files(repo: str, timeout: float, patience: _Patience, auth: _Auth) -> tuple[str, list[ModelFile]]:
    """Revision and files of a model: from PINNED without a request, else from the Hub's API."""
    if repo in PINNED or repo == SOUND_MODEL:
        revision, files = PINNED.get(repo, SOUND_FILES)
        return revision, [ModelFile(name, size, sha256) for name, size, sha256 in files]
    return _listing(repo, timeout, patience, auth)


def _listing(repo: str, timeout: float, patience: _Patience, auth: _Auth) -> tuple[str, list[ModelFile]]:
    url = f"{endpoint()}/api/models/{quote(repo)}/revision/main?blobs=true"
    while True:
        try:
            with _open(url, timeout, token=auth.token) as response:
                data = json.loads(response.read().decode("utf-8"))
            files = _listed_files(data)
            break
        except HTTPError as exc:
            if auth.refused(exc, f"{repo} file list"):
                continue
            if exc.code in REFUSED:
                raise ModelDownloadError(
                    f"The Whisper model {repo} does not exist on Hugging Face ({exc.code}). A folder with a model of "
                    "your own needs its full path (REEL_LENS_WHISPER_MODEL)."
                ) from exc
            if exc.code in RETRY_LATER:
                patience.wait(exc, f"{repo} file list")
                continue
            raise ModelDownloadError(f"Hugging Face answered {exc.code} for {repo}. Try again later.") from exc
        except _Refused as exc:
            raise ModelDownloadError(_not_allowed_message(exc)) from exc
        except (URLError, OSError, http.client.HTTPException) as exc:
            raise ModelDownloadError(
                f"Could not reach Hugging Face to download the Whisper model ({_brief(exc)}). "
                "Check the internet connection; after the first download everything runs offline."
            ) from exc
        except ValueError as exc:  # unreadable listing or invalid redirect
            _log(f"{repo} file list: unusable answer ({exc})")
            raise ModelDownloadError(
                f"Hugging Face sent no usable file list for the Whisper model {repo}. Try again later; if "
                "HF_ENDPOINT is set, check that it points to Hugging Face or a mirror of it."
            ) from None
    if not any(item.name == "model.bin" for item in files):
        raise ModelDownloadError(f"{repo} is not a faster-whisper model (no model.bin).")
    revision = data.get("sha")
    if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40}", revision):
        # It goes into every file URL and the marker; a commit id is 40 hex digits.
        raise ModelDownloadError(f"Hugging Face listed no valid revision for {repo}. Try again later.")
    return revision, files


def _listed_files(data: object) -> list[ModelFile]:
    """Validate the fields we use before downloading. Keep server values out of errors."""
    if not isinstance(data, dict) or not isinstance(data.get("siblings"), list):
        raise ValueError("expected an object with a file list")
    files = []
    for entry in data["siblings"]:
        if not isinstance(entry, dict):
            raise ValueError("expected a file entry")
        name = entry.get("rfilename")
        if not _plain_name(name) or not any(fnmatch.fnmatch(name, p) for p in ALLOW_PATTERNS):
            continue
        lfs = entry.get("lfs")
        if lfs is None:
            lfs = {}
        if not isinstance(lfs, dict):
            raise ValueError("invalid file metadata")
        size = entry.get("size")
        if size is None:
            size = lfs.get("size")
        if size is not None and (type(size) is not int or not 0 <= size < 2**63):
            raise ValueError("invalid file size")
        digest = lfs.get("sha256")
        if digest is not None:
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
                raise ValueError("invalid file checksum")
            digest = digest.lower()
        files.append(ModelFile(name, size, digest))
    return files


def _plain_name(name) -> bool:
    """A file name that stays in the model folder. "vocabulary.*" also matches "vocabulary./../../x" or
    "vocabulary.json\\..\\..\\x", and Windows resolves ".." in a path before it opens the file (":" would
    name an alternate data stream there). A missing name (None) is no name, and neither is one over 128
    characters: past the file system's limit (255 bytes on most) the OS error names the whole path, and a
    server can put HF_TOKEN into a listed name."""
    return (
        isinstance(name, str)
        and len(name) <= 128
        and bool(re.fullmatch(r"[A-Za-z0-9_.-]+", name))
        and name.strip(".") != ""
    )


class _Stalled(Exception):
    pass


class _TooLong(Exception):
    pass


def _brief(exc: BaseException | None) -> str:
    """Why a request failed, for a message: the HTTP status or what this computer reports (no route, a
    time-out, a certificate), but nothing a server chose. A reason phrase, the address of a redirect
    urllib refuses, a status line or port http.client can't read are all quoted in those errors' texts."""
    if isinstance(exc, HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, _Stalled):
        return str(exc)
    reason = exc.reason if isinstance(exc, URLError) else exc
    if isinstance(reason, OSError):
        # str() of an OSError with a file name would name the path; connection errors have none. Behind the status of a
        # proxy that opens no connection stand its own words.
        text = (reason.strerror if reason.filename else str(reason)) or type(reason).__name__
        return re.sub(r"(?s)(Tunnel connection failed: \d+).*", r"\1", text)
    return "no usable answer" if exc is None else type(exc).__name__


def _storage_message(folder: Path, exc: OSError) -> str:
    """For an OSError of the model folder. Its own text names the whole path, and a listed file name
    can carry HF_TOKEN; only what the OS says went wrong is taken from it."""
    why = exc.strerror or type(exc).__name__
    return (
        f"The Whisper model could not be saved in {folder} ({why}). Check that the disk has free space and "
        "that this folder can be written to and holds nothing but the model's files, or set another cache "
        "folder with REEL_LENS_CACHE. Files already downloaded are kept."
    )


class _PartFile:
    """The partial file of one attempt, written while the connection is read. A failed write (disk full,
    no permission) must not look like a dropped connection there, which would be tried again: it ends
    the download with _storage_message."""

    def __init__(self, path: Path, append: bool) -> None:
        self.folder = path.parent
        try:
            self.file = path.open("ab" if append else "wb")
        except OSError as exc:
            raise ModelDownloadError(_storage_message(self.folder, exc)) from None

    def write(self, block: bytes) -> None:
        try:
            self.file.write(block)
        except OSError as exc:
            raise ModelDownloadError(_storage_message(self.folder, exc)) from None

    def __enter__(self) -> _PartFile:
        return self

    def __exit__(self, kind, _value, _traceback) -> None:
        try:
            self.file.close()  # writes what is still buffered
        except OSError as exc:
            if kind is None:
                raise ModelDownloadError(_storage_message(self.folder, exc)) from None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def fetch_file(
    url: str,
    dest: Path,
    size: int | None,
    sha256: str | None,
    policy: FetchPolicy,
    patience: _Patience | None = None,
    auth: _Auth | None = None,
) -> None:
    """Download url to dest. Stalled attempts are resumed from the partial file.

    "Not now" answers (429, 5xx) don't count as attempts; they pause, within the patience budget.
    An OSError that leaves this function comes from the model folder (ensure_model explains it); those
    of the connection are handled here.
    """
    patience = patience or _Patience(policy)
    auth = auth or _Auth()
    part = dest.with_name(dest.name + ".part")
    last_error: Exception | None = None
    attempt = 0
    while True:
        have = part.stat().st_size if part.exists() else 0
        if size is not None and have > size:
            part.unlink()
            have = 0
        if size is not None and have == size:
            break
        headers = {"Range": f"bytes={have}-"} if have else {}
        try:
            with _open(url, policy.window_s, headers, auth.token) as response:
                if have and response.status != 206:
                    have = 0  # the server ignored the Range header, start over
                with _PartFile(part, append=bool(have)) as out:
                    window_start, window_bytes, written = time.monotonic(), 0, have
                    while True:
                        block = response.read1(policy.chunk)
                        if not block:
                            break
                        written += len(block)
                        if size is not None and written > size:
                            raise _TooLong
                        out.write(block)
                        window_bytes += len(block)
                        now = time.monotonic()
                        if now - window_start >= policy.window_s:
                            if window_bytes < policy.min_bytes:
                                raise _Stalled(f"only {window_bytes} bytes in {now - window_start:.0f} s")
                            window_start, window_bytes = now, 0
        except HTTPError as exc:
            if exc.code == 416 and size is not None and have >= size:
                break
            if auth.refused(exc, dest.name):
                continue
            if exc.code in REFUSED:
                raise ModelDownloadError(
                    f"Hugging Face refused to send {dest.name} of the Whisper model (HTTP {exc.code}). "
                    "Check REEL_LENS_WHISPER_MODEL or try again later."
                ) from exc
            if exc.code in RETRY_LATER:
                patience.wait(exc, dest.name)
                continue
            last_error = exc
        except _TooLong:
            # Not a file of the expected size (or a server that never stops): another try won't help.
            part.unlink(missing_ok=True)
            raise ModelDownloadError(
                f"Hugging Face sent more than the {size} bytes {dest.name} should have, so the download was "
                "stopped and the partial file deleted. Try again later."
            ) from None
        except ValueError as exc:
            # urllib found no address in a redirect ("Invalid IPv6 URL" for http://[::1/x). The same
            # redirect would come again, so this is no attempt to repeat.
            _log(f"{dest.name}: redirect to something that is no address ({exc})")
            raise ModelDownloadError(
                f"Hugging Face answered the request for {dest.name} of the Whisper model with a redirect to "
                "something that is not a valid address, so the download was stopped. Try again later; if "
                "HF_ENDPOINT is set, check that it points to Hugging Face or a mirror of it."
            ) from None
        except _Refused as exc:
            raise ModelDownloadError(_not_allowed_message(exc)) from exc
        except (_Stalled, URLError, OSError, http.client.HTTPException) as exc:
            last_error = exc
        else:
            # Outside the try: an error of the file itself is no interrupted attempt.
            done = part.stat().st_size
            if size is None or done == size:
                break
            last_error = _Stalled(f"connection closed at {done} of {size} bytes")
        attempt += 1
        done = part.stat().st_size if part.exists() else 0
        where = f"resuming at {done / 1e6:.0f} MB"
        _log(f"{dest.name}: attempt {attempt} interrupted ({last_error}); {where}")
        if attempt >= policy.attempts:
            raise ModelDownloadError(
                f"Downloading {dest.name} kept stalling ({_brief(last_error)}). The connection to Hugging Face is "
                "too slow or keeps dropping. Try again later; the download resumes where it stopped."
            )
    if size is not None and part.stat().st_size != size:
        raise ModelDownloadError(f"Downloading {dest.name} failed ({_brief(last_error)}). Try again later.")
    if sha256 and _sha256(part) != sha256:
        part.unlink()
        raise ModelDownloadError(f"{dest.name} was corrupted during download and was deleted. Try again.")
    part.replace(dest)


def _already_there(path: Path, item: ModelFile) -> bool:
    """True if a file left in the model folder (an interrupted download, an older reel-lens that checked
    only model.bin) is the expected one: same size and, where known, same SHA-256. Else it is downloaded
    again and replaced."""
    if item.size is not None and path.stat().st_size != item.size:
        return False
    if item.sha256 and _sha256(path) != item.sha256:
        _log(f"{path.name} in {path.parent} is not the expected file; downloading it again")
        return False
    return True


def _complete(target: Path, repo: str) -> bool:
    """True if the model was downloaded before. The recogniser's one file is checked again each time (6 MB, a few
    milliseconds): nobody would notice a damaged one, because the report then just names no sounds."""
    if not (target / MARKER).is_file():
        return False
    if repo != SOUND_MODEL:
        return True
    files = [ModelFile(*item) for item in SOUND_FILES[1]]
    return all((target / item.name).is_file() and _already_there(target / item.name, item) for item in files)


def own_model(model: str) -> Path | None:
    """The user's own model folder, if `model` is a path to one: a full path, or one that starts with ~, ./ or ../.

    A name ("small", "org/name") always means a model from Hugging Face, whatever folder an AI app started
    reel-lens in.
    """
    try:
        folder = Path(model).expanduser()
    except RuntimeError:  # ~name for a user this computer does not have
        return None
    if not folder.anchor and not re.match(r"\.\.?[/\\]", model):
        return None
    return folder if folder.is_dir() else None


def ensure_model(model: str, models_root: Path, policy: FetchPolicy | None = None) -> Path:
    """Return a local directory with the faster-whisper model, downloading it if needed."""
    local = own_model(model)
    if local:
        return local
    if Path(model).is_dir():
        _log(f"the folder {model!r} in the working folder is not used as a Whisper model; name one by its full path")
    policy = policy or FetchPolicy()
    repo = repo_for(model)
    target = model_dir(models_root, repo)
    try:
        if _complete(target, repo):
            return target
        _check_endpoint()
        models_root.mkdir(parents=True, exist_ok=True)
        # Next to the model folder, not in it: the folder holds nothing but the model's files.
        lock = target.with_name(target.name + ".lock")
        what = "the model that recognises sounds" if repo == SOUND_MODEL else "this Whisper model"
        with file_lock(lock, MODEL_LOCK_WAIT_S, f"downloading {what}"):
            if not _complete(target, repo):  # else another call finished it while this one waited
                _download(model, repo, target, policy)
    except LockTimeout:
        then = "" if repo == SOUND_MODEL else ", so there is no transcript yet"
        raise ModelDownloadError(
            "Another reel-lens call is still downloading the Whisper model (two apps or two chats can share "
            f"one reel-lens cache){then}. Try again in a few minutes; the download goes on in the meantime."
        ) from None
    except OSError as exc:  # LockTimeout is one too, hence the order
        raise ModelDownloadError(_storage_message(target, exc)) from None
    return target


def _download(model: str, repo: str, target: Path, policy: FetchPolicy) -> None:
    patience, auth = _Patience(policy), _Auth()
    sha, files = _files(repo, policy.window_s, patience, auth)
    target.mkdir(parents=True, exist_ok=True)
    total = sum(f.size or 0 for f in files)
    with_token = " with HF_TOKEN" if auth.token and token_allowed(endpoint()) else ""
    name = "the model that recognises sounds" if repo == SOUND_MODEL else f"Whisper model '{model}'"
    _log(f"downloading {name} ({total / 1e6:.0f} MB) to {target}{with_token}")
    started = time.monotonic()
    for item in files:
        dest = target / item.name
        if dest.is_file() and _already_there(dest, item):
            continue
        url = f"{endpoint()}/{quote(repo)}/resolve/{sha}/{quote(item.name)}"
        fetch_file(url, dest, item.size, item.sha256, policy, patience, auth)
    (target / MARKER).write_text(json.dumps({"repo": repo, "sha": sha}), encoding="utf-8")
    _log(f"{name} ready after {time.monotonic() - started:.0f} s")
