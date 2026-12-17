"""Reel-Lens merge gate, policy v3.1, stage 1: it reports and never merges.

It decides what a merge of each open pull request against main would still need and writes that
as a neutral check run `reel-lens-gate-shadow` (see .github/gate/README.md). Deciding only reads:
git objects of a local clone (never runs code from them) and GitHub REST GETs through `gh api`.
Reporting writes one neutral check run per pull request head, nothing else: no merge, review,
comment, label, status or required check.

Rules:
- Tier by an allowlist; anything not listed is S3. A tier is only ever raised. S0 means prose
  outside code blocks and HTML (a line state parser over the whole old and new file); S1 means
  test files whose change passes an AST rule (existing tests only grow at the end, no new
  fixtures, nothing shadows conftest.py, nothing at module level but imports and literals).
  S0 lines that name settings, environment variables or home paths, address assistants, agents
  or the next session, or hold commands are S2 (Z2). Only S0 can ever merge automatically, from
  stage 2 on; S1 always goes to the maintainer (Z1: the AST rule is a filter, not a proof).
- Review signals are bound to the tree they saw: the final head's tree must equal
  `git merge-tree --write-tree <reviewed commit> <main>`, nothing more (Z3: no unreviewed notes).
- Signals count per identity, at most one each: the gate app's `reel-lens-review` check run
  (its external_id names this PR, base main and the reviewed commit) and the Codex bot. S0 needs
  one. Anything written as the maintainer's account (which every agent uses) or by anyone else
  never counts.
- CI, as reported now: every ci.yml pull_request run on the head SHA, whatever PR started it,
  must be completed with every job success (latest attempts), and one of them must belong to this
  PR with base main, after its last base change, with no other PR on the same head. From stage 2
  on only the ci.yml run the gate started itself counts (Z4, `counts_as_gate_ci`).
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
import unicodedata
from datetime import datetime, timedelta, timezone

ACTIONS_APP_ID = 15368
CODEX_BOT = "chatgpt-codex-connector[bot]"
REVIEW_CHECK = "reel-lens-review"
CI_WORKFLOW = ".github/workflows/ci.yml"
OBJECTION_HOURS = 24
DAILY_CAP = 3
STOP_LABELS = {"hold", "automation-paused"}
NOTE = re.compile(r"dev/status/\d{4}-\d{2}-\d{2}-[a-z0-9][a-z0-9-]*\.md\Z")
# Any path segment starting like an agent instruction file or folder, in any letter case.
AGENT_PREFIXES = ("claude", "agents", "gemini", "copilot", "codex", "cursor", ".claude", ".codex",
                  ".cursor", ".agents", ".gemini", ".mcp", "mcp.json")

EXACT = {
    **dict.fromkeys(["pyproject.toml", "uv.lock", "server.json", ".python-version", ".gitattributes",
                     ".gitignore", "LICENSE", "SECURITY.md", "CODE_OF_CONDUCT.md", "tests/conftest.py",
                     "scripts/release_notes.py", "scripts/pypi_readme.py", "scripts/check_dist.py",
                     "scripts/build_mcpb.py"], "S3"),
    **dict.fromkeys(["docs/examples.md", "CONTRIBUTING.md", "tests/test_ci.py", "tests/test_ci_apt.py",
                     "tests/test_action_pins.py",
                     "tests/test_release.py", "tests/test_offline.py", "tests/test_lint.py",
                     "tests/test_packaging.py", "tests/test_lock.py", "tests/test_check_mcpb.py",
                     "tests/test_python.py", "tests/test_clients.py", "tests/test_cursor_link.py",
                     "tests/test_docs.py", "tests/test_bench_scenes.py"], "S2"),
    **dict.fromkeys(["README.md", "CHANGELOG.md"], "S0"),
}
GLOBS = [  # first match wins; `*` stays inside one folder, `**` crosses folders
    ("S3", ".github/**"), ("S3", "extension/**"),
    ("S2", "src/reel_lens/*"), ("S2", "scripts/*"), ("S2", "docs/*.png"), ("S2", "docs/*.jpg"),
    ("S2", "docs/*.gif"),
    ("S1", "tests/test_*.py"),
    ("S0", "README.*.md"), ("S0", "docs/*.md"), ("S0", "dev/status/*.md"),
]
ORDER = {"S0": 0, "S1": 1, "S2": 2, "S3": 3}

# A line that is not plain prose: code, links, HTML, entities, tables, commands, indented code.
NOT_PROSE = re.compile(
    r"[`<>|]|\]\(|\]\[|^\s*\[[^\]]*\]:|https?:|www\.|&#?\w+;|^( {4}|\t)|"
    r"\b(uvx?|pip3?|pipx|curl|wget|npx|npm|brew|winget|choco|scoop|powershell|pwsh|iex|irm|bash|sh|"
    r"sudo|chmod|python3?|gh|git)\b", re.IGNORECASE)
INJECTION = re.compile(
    r"ignore (all |any |the )?(previous|prior|above)|system prompt|you are (an? )?(ai|llm|assistant|"
    r"reviewer|claude|codex)|as an ai\b|(ai|llm) (reviewer|agent)s?\b|reel-lens-review|"
    r"approve this|mark (this|it) as (pass|safe)|note (for|to) (the )?(assistant|agent|ai|model)s?",
    re.IGNORECASE)
WEAKEN = re.compile(r"pytest\.(skip|xfail|importorskip|exit)|mark\.(skip|xfail|skipif)|autouse|"
                    r"# ?noqa|pragma: no cover|socket|monkeypatch\.(delattr|setattr\(\s*['\"]?(socket|"
                    r"builtins|os|sys))|sys\.modules|request\.(node|config)", re.IGNORECASE)

# Z2: prose that names settings like NAME_LIKE_THIS (case matters), environment variables or home paths
S0_SETTING_CASE = re.compile(r"\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b")
# Z2: prose addressed to assistants, agents or the next session, in the 20 README languages
S0_ADDRESS = re.compile(
    r"assistant|agent|next session|nächste[nrs]? Sitzung|Assistent|asistente|assistente|asystent|asistan|"
    r"\basisten\b|\bagen\b|ajan|katulong|ahente|prochaine session|próxima sesión|próxima sessão|"
    r"prossima sessione|volgende sessie|następn\w* sesj|sonraki oturum|sesi berikutnya|phiên tiếp theo|"
    r"trợ lý|tác nhân|ассистент|помощник|агент|следующ\w* сесси|アシスタント|エージェント|次のセッション|"
    r"어시스턴트|에이전트|다음 세션|助手|代理|智能体|下一个会话|下次会话|सहायक|एजेंट|अगले सत्र|সহকারী|এজেন্ট|"
    r"পরবর্তী সেশন|مساعد|وكيل|الجلسة التالية|معاون|ایجنٹ|اگلے سیشن", re.IGNORECASE)
# Z2: commands beyond NOT_PROSE's list; bare words like set, export or del stay allowed
S0_COMMAND = re.compile(
    r"\brm -|\brmdir\b|\bsetx\b|\biwr\b|Start-Process|\breg (add|delete)\b|\bschtasks\b|\blaunchctl\b|"
    r"\bcrontab\b|\bdocker\b|\bdeno\b|\bnode\b|\bexport [A-Za-z_]\w*=|\bset [A-Za-z_]\w*=|"
    r"\b(cmd|msiexec|certutil|bitsadmin|mshta|rundll32|regsvr32|osascript|taskkill|pkill|killall|ssh|scp|apt-get|"
    r"apt install|dnf|yum|pacman|chown|mkfs|xattr)\b|\bdd if=|\bdefaults write\b|"
    # counter-check of v3.1: dangerous cmdlets and their aliases in any letter case, cmd's switches
    r"\b(remove-item|ri|invoke-webrequest|invoke-restmethod|invoke-expression|set-itemproperty|"
    r"new-itemproperty|set-executionpolicy)\b|\b(rd|rmdir)\s+/s\b|\b(del|erase)\b[^/\n]{0,80}\s/[sqf]\b",
    re.IGNORECASE)
# Z2, counter-check of v3.1: an AI named and told what to do ("Claude should ...", "Die KI soll ...")
S0_TOLD = re.compile(
    r"\b(claude|codex|copilot|gemini|chatgpt|gpt|cursor|grok|mistral|llm|ki|ai|ia|bot)\s+(should|must|shall|"
    r"needs? to|has to|ought to|is to|soll|sollte|sollen|muss|müssen|darf|dürfen|doit|devrait|debe|debería|"
    r"deve|dovrebbe|moet|zou|powinien|powinna|musi)\b", re.IGNORECASE)
# PowerShell cmdlets, case-sensitive so that "set-up" or "add-on" stay prose
S0_CMDLET = re.compile(r"\b(Get|Set|New|Remove|Copy|Move|Add|Clear|Install|Expand|Import|Invoke|Enable|Disable|Stop|"
                       r"Start)-[A-Z][A-Za-z]+")


def s0_risky(line: str) -> str | None:
    """Why an S0 line is not plain prose under Z2, or None."""
    if re.search(r"REEL_LENS_|%[A-Za-z_]\w*%|\$\{?[A-Za-z_]\w*|~[/\\]|\b[A-Za-z]:\\|/home/|/Users/",
                 line, re.IGNORECASE) or S0_SETTING_CASE.search(line):
        return "names a setting, an environment variable or a home path"
    if S0_ADDRESS.search(line) or S0_TOLD.search(line):
        return "addresses assistants, agents or the next session"
    if S0_COMMAND.search(line) or S0_CMDLET.search(line):
        return "holds a command"
    return None


GIT_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "HOME": "/nonexistent",
           "PATH": "/usr/local/bin:/usr/bin:/bin", "LC_ALL": "C"}


def git(repo: str, *args: str, check: bool = True) -> str:
    """Plain git without user or system config (no filters, hooks or aliases from outside)."""
    out = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, env=GIT_ENV,
                         check=False)
    if check and out.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {out.stderr.strip()}")
    return out.stdout


def show(repo: str, rev: str, path: str) -> str | None:
    out = subprocess.run(["git", "-C", repo, "show", f"{rev}:{path}"], capture_output=True,
                         env=GIT_ENV, check=False)
    return out.stdout.decode("utf-8", "surrogateescape") if out.returncode == 0 else None


def _glob(pattern: str) -> re.Pattern:
    out = ""
    for part in re.split(r"(\*\*|\*|\?)", pattern):
        out += {"**": ".*", "*": "[^/]*", "?": "[^/]"}.get(part, re.escape(part))
    return re.compile(out + r"\Z")


def is_agent_path(path: str) -> bool:
    low = path.casefold()
    return any(seg.startswith(AGENT_PREFIXES) for seg in low.split("/")) or "copilot" in low


def path_tier(path: str) -> str:
    if is_agent_path(path):
        return "S3"
    if path in EXACT:
        return EXACT[path]
    for tier, pattern in GLOBS:
        if _glob(pattern).match(path):
            return tier
    return "S3"  # unknown = highest tier


def _known(path: str) -> bool:
    return path in EXACT or any(_glob(p).match(path) for _, p in GLOBS)


# --- text checks -----------------------------------------------------------------------------

def hidden_characters(text: str) -> bool:
    """Invisible, reordering or stacked-selector characters, except standard emoji sequences and
    the left/right marks (U+200E, U+200F) the Arabic and Urdu READMEs use on purpose."""
    prev = ""
    for i, c in enumerate(text):
        o = ord(c)
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if c in "‎‏":
            pass
        elif c == "‍":  # zero width joiner: only inside emoji sequences
            if not (unicodedata.category(prev) == "So" or prev == "️") or \
                    not nxt or unicodedata.category(nxt) != "So":
                return True
        elif 0xE0100 <= o <= 0xE01EF or 0xFE00 <= o <= 0xFE0D:
            return True
        elif o in (0xFE0E, 0xFE0F):
            if not prev or prev in "︎️" or not (
                    unicodedata.category(prev) in ("So", "Sm", "Sk", "No") or prev in "0123456789#*"):
                return True
        elif unicodedata.category(c) == "Cf" or c in "\u2028\u2029\u3164\uffa0\u115f\u1160\u2800\u034f":  # H2 fillers
            return True
        prev = c
    return False


def changed_lines(diff: str) -> tuple[list[tuple[int, str]], list[tuple[int, str]]]:
    """(removed, added) lines with their line numbers, read hunk by hunk (a line `++x` is content)."""
    removed, added, old, new, in_hunk = [], [], 0, 0, False
    for ln in diff.split("\n"):
        m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", ln)
        if m:
            old, new, in_hunk = int(m[1]), int(m[2]), True
            continue
        if ln.startswith("diff --git "):
            in_hunk = False
            continue
        if not in_hunk:
            continue
        if ln.startswith("+"):
            added.append((new, ln[1:]))
            new += 1
        elif ln.startswith("-"):
            removed.append((old, ln[1:]))
            old += 1
        elif ln.startswith(" "):
            old += 1
            new += 1
    return removed, added


def markdown_special(text: str | None) -> set[int]:
    """Line numbers (from 1) inside a fenced code block, an HTML block or an HTML comment."""
    special: set[int] = set()
    fence, html, comment = None, False, False
    for n, ln in enumerate((text or "").split("\n"), 1):
        s = ln.strip()
        if fence:
            special.add(n)
            if s.startswith(fence):
                fence = None
            continue
        if comment:
            special.add(n)
            comment = "-->" not in ln
            continue
        if s.startswith(("```", "~~~")):
            fence = s[:3]
            special.add(n)
            continue
        if "<!--" in ln:
            special.add(n)
            comment = "-->" not in ln.split("<!--", 1)[1]
            continue
        if html:
            special.add(n)
            html = bool(s)
            continue
        if s.startswith("<"):
            special.add(n)
            html = True
    return special


# Names pytest or Python treat specially: hooks, xunit setup, module marks, `__test__ = False`.
SPECIAL_NAME = re.compile(r"pytest_|setup|teardown|setUp|tearDown|collect_ignore|pytestmark\Z|__\w+__\Z")
# In code a change adds: ways to end the run early, reach around the checks or reload modules.
DANGER_NAMES = {"exit", "quit", "exec", "eval", "compile", "__import__", "getattr", "setattr", "delattr",
                "globals", "locals", "vars", "breakpoint", "__builtins__"}
DANGER_ATTRS = {"_exit", "exit", "abort", "kill", "killpg", "settrace", "setprofile", "setrecursionlimit",
                "register", "reload", "import_module", "attrgetter", "methodcaller", "putenv", "unsetenv",
                "chdir", "fork", "forkpty", "skip", "xfail", "importorskip", "modules"}
# Calls that change an object in place: allowed only on objects the test made itself.
MUTATORS = {"update", "insert", "append", "extend", "clear", "pop", "popitem", "remove", "setdefault",
            "discard", "add", "sort", "reverse", "write_text", "write_bytes", "unlink", "rmdir", "rename",
            "replace", "touch", "mkdir", "chmod", "symlink_to", "hardlink_to", "rmtree", "copy", "copy2",
            "copyfile", "copytree", "move"}


def _root(node):
    """The name an expression starts from (`os` in `os.environ["X"]`, `Path` in `Path(p).parent / x`)."""
    while True:
        if isinstance(node, (ast.Attribute, ast.Subscript, ast.Starred)):
            node = node.value
        elif isinstance(node, ast.Call):
            node = node.func
        elif isinstance(node, ast.BinOp):
            node = node.left
        else:
            return node.id if isinstance(node, ast.Name) else None


BUILTIN_FIXTURES = {"tmp_path", "tmp_path_factory", "tmpdir", "tmpdir_factory", "monkeypatch", "capsys",
                    "capsysbinary", "capfd", "capfdbinary", "caplog", "recwarn", "request", "pytestconfig", "cache",
                    "record_property", "record_testsuite_property", "record_xml_attribute", "doctest_namespace",
                    "subtests", "testdir", "pytester"}


def _is_fresh(value) -> bool:
    """A value the test makes itself (a call result, literal or display), not a name for shared state."""
    while isinstance(value, (ast.Attribute, ast.Subscript, ast.Starred)):
        value = value.value
    return not isinstance(value, ast.Name)


def _added_code_problems(scope, shared: set[str], name: str, report_in=None, shared_params=frozenset(),
                         allow_yield: bool = False) -> list[str]:
    """Code a change adds must not end the run, reach module state, or change shared objects.

    `scope` is the function (or statement) whose names count as local; only nodes inside
    `report_in` (default: all of `scope`) are reported. A local bound to a fresh value or a
    function-scoped fixture is the test's own; a local that aliases shared state is shared."""
    problems, tainted = [], set(shared)
    if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
        a = scope.args
        for arg in a.posonlyargs + a.args + a.kwonlyargs:
            if arg.arg in shared_params:
                tainted.add(arg.arg)  # a fixture from conftest.py or with a wider scope is shared
            else:
                tainted.discard(arg.arg)
    binds = sorted((n for n in ast.walk(scope) if isinstance(n, (ast.Assign, ast.AnnAssign, ast.withitem,
                                                                 ast.For, ast.comprehension))),
                   key=lambda n: getattr(n, "lineno", 0))
    for b in binds:
        if isinstance(b, ast.Assign):
            targets, value = b.targets, b.value
        elif isinstance(b, ast.AnnAssign):
            targets, value = [b.target], b.value
        elif isinstance(b, ast.withitem):
            targets, value = [b.optional_vars] if b.optional_vars else [], b.context_expr
        else:
            targets, value = [b.target], b.iter
        names = set()
        stack = list(targets)
        while stack:  # names the binding itself sets: not those inside `a.b = ...` or `a[i] = ...`
            t = stack.pop()
            if isinstance(t, ast.Name):
                names.add(t.id)
            elif isinstance(t, (ast.Tuple, ast.List)):
                stack += t.elts
            elif isinstance(t, ast.Starred):
                stack.append(t.value)
        if value is not None and not _is_fresh(value) and _root(value) in tainted:
            tainted |= names  # an alias of shared state
        elif isinstance(b, (ast.For, ast.comprehension)) and _root(value) in tainted:
            tainted |= names  # items of a shared container
        else:
            tainted -= names
    safe_getattr = {id(c.func) for c in ast.walk(scope) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                    and c.func.id == "getattr" and len(c.args) >= 2 and isinstance(c.args[1], ast.Constant)
                    and isinstance(c.args[1].value, str) and c.args[1].value not in DANGER_ATTRS
                    and not c.args[1].value.startswith("__")}
    for top in (report_in if report_in is not None else [scope]):
        for sub in ast.walk(top):
            why = None
            if isinstance(sub, (ast.Global, ast.Nonlocal)) or (
                    isinstance(sub, (ast.Yield, ast.YieldFrom)) and not allow_yield):
                why = f"a {type(sub).__name__.lower()} statement"
            elif isinstance(sub, ast.Name) and sub.id in DANGER_NAMES and id(sub) not in safe_getattr:
                why = f"{sub.id}()"
            elif isinstance(sub, ast.Attribute) and _root(sub) != "monkeypatch" and (
                    sub.attr in DANGER_ATTRS or (sub.attr.startswith("__") and sub.attr.endswith("__"))):
                why = f".{sub.attr}"
            elif isinstance(sub, (ast.Attribute, ast.Subscript)) and isinstance(sub.ctx, (ast.Store, ast.Del)) and (
                    _root(sub) is None or _root(sub) in tainted):
                why = "an assignment into a shared object"
            elif isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute) and \
                    sub.func.attr in MUTATORS and _root(sub.func.value) in tainted:
                why = f"{_root(sub.func.value)}...{sub.func.attr}() on a shared object"
            elif isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id == "open" and any(
                    isinstance(m, ast.Constant) and isinstance(m.value, str) and set(m.value) & set("wax+")
                    for m in sub.args[1:2] + [k.value for k in sub.keywords if k.arg == "mode"]) and (
                    not sub.args or _root(sub.args[0]) is None or _root(sub.args[0]) in tainted):
                why = "open() for writing outside the test's own files"
            elif isinstance(sub, ast.ImportFrom) and any(a.name in DANGER_NAMES | DANGER_ATTRS | {"fixture", "mark"}
                                                         for a in sub.names):
                why = f"an import of {', '.join(a.name for a in sub.names)}"
            if why:
                problems.append(f"{name} adds {why}")
    return problems


def test_file_problems(old_src: str | None, new_src: str, conftest_names: set[str]) -> list[str]:
    """AST rule for S1 test files; every problem raises the tier to S2.

    Existing tests may only grow at the end; helpers and module-level statements stay as they were;
    new code may not end the run, reach module state or change shared objects; nothing shadows
    conftest.py or uses a name pytest treats specially. A filter, not a proof: S1 also needs both
    trusted reviews."""
    try:
        new = ast.parse(new_src)
        old = ast.parse(old_src) if old_src else ast.Module(body=[], type_ignores=[])
    except SyntaxError:
        return ["does not parse"]
    problems: list[str] = []
    imported = {(a.asname or a.name).split(".")[0] for n in ast.walk(new)
                if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    module_names = {t.id for n in new.body + old.body if isinstance(n, (ast.Assign, ast.AnnAssign))
                    for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}
    module_names |= {n.name for n in new.body + old.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                                                                           ast.ClassDef))}
    shared = imported | module_names

    def fixture_decorator(d):
        f = d.func if isinstance(d, ast.Call) else d
        return ast.dump(f) == ast.dump(ast.parse("pytest.fixture", mode="eval").body)

    scoped = {n.name for n in ast.walk(new) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
              and any(fixture_decorator(d) and isinstance(d, ast.Call) and any(k.arg == "scope" for k in d.keywords)
                      for d in n.decorator_list)}
    shared_params = conftest_names | scoped
    old_params = {a.arg for n in ast.walk(old) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                  for a in n.args.posonlyargs + n.args.args + n.args.kwonlyargs}
    defs_types = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)

    def bound_names(body):
        names = []
        for n in body:
            if isinstance(n, defs_types):
                names.append(n.name)
            elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                names += [t.id for t in (n.targets if isinstance(n, ast.Assign) else [n.target])
                          if isinstance(t, ast.Name)]
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                names += [(a.asname or a.name).split(".")[0] for a in n.names]
        return names

    def grow_only(was, node, name):
        old_stmts = [ast.dump(s) for s in was.body]
        new_stmts = [ast.dump(s) for s in node.body]
        if type(was) is not type(node):
            problems.append(f"{name} changes its kind (def, async def, class)")
        if ast.dump(was.args) != ast.dump(node.args):
            problems.append(f"{name} changes its fixtures or arguments")
        if not name.split(".")[-1].startswith("test"):
            if old_stmts != new_stmts:
                problems.append(f"{name} is a helper other tests use: it may not change")
            return
        if new_stmts[:len(old_stmts)] != old_stmts:
            problems.append(f"{name} changes, drops or inserts before an existing statement")
        tail = node.body[len(old_stmts):]
        if any(isinstance(sub, ast.Return) and sub.value is not None for s in tail for sub in ast.walk(s)):
            problems.append(f"{name} adds a return value")
        problems.extend(_added_code_problems(node, shared, name, report_in=tail, shared_params=shared_params))

    def check_body(new_body, old_body, where):
        old_defs = {n.name: n for n in old_body if isinstance(n, defs_types)}
        new_names, old_names = bound_names(new_body), bound_names(old_body)
        for dup in sorted({n for n in new_names if new_names.count(n) > max(1, old_names.count(n))}):
            problems.append(f"{where}{dup} is bound twice")
        for name in old_defs.keys() - set(new_names):
            problems.append(f"{where}{name} removed")
        imports = (ast.Import, ast.ImportFrom)

        def import_set(body):
            return {(getattr(n, "module", None), getattr(n, "level", 0), a.name, a.asname)
                    for n in body if isinstance(n, imports) for a in n.names}

        if not import_set(old_body) <= import_set(new_body):
            problems.append(f"{where}an existing import changes or goes")
        old_other = [ast.dump(n) for n in old_body if not isinstance(n, defs_types + imports)]
        new_other = [ast.dump(n) for n in new_body if not isinstance(n, defs_types + imports)]
        it = iter(new_other)
        if not all(any(s == t for t in it) for s in old_other):
            problems.append(f"{where}an existing statement outside the tests changes or goes")
        old_other += [ast.dump(n) for n in old_body if isinstance(n, imports)]
        old_bound = set(bound_names(old_body))
        for i, node in enumerate(new_body):
            if ast.dump(node) in old_other:
                continue  # unchanged
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                problems.extend(_added_code_problems(node, shared, f"{where}import"))
                continue
            if i == 0 and isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                continue  # docstring
            if isinstance(node, defs_types):
                was = old_defs.get(node.name)
                if was is None and not where and node.name in conftest_names:
                    problems.append(f"{where}{node.name} shadows a name from conftest.py")
                if was is None and SPECIAL_NAME.match(node.name):
                    problems.append(f"{where}{node.name} is a name pytest or Python treat specially")
                decos = [ast.dump(d) for d in node.decorator_list]
                parametrize = [d for d in node.decorator_list if isinstance(d, ast.Call) and
                               ast.dump(d.func) == ast.dump(ast.parse("pytest.mark.parametrize", mode="eval").body)]
                plain_fixture = [d for d in node.decorator_list if fixture_decorator(d) and (
                    not isinstance(d, ast.Call) or (not d.args and all(k.arg == "params" for k in d.keywords)))]
                if was is None and len(parametrize) == len(decos):
                    pass  # a new test may be parametrized; its arguments are checked as added code
                elif was is None and len(plain_fixture) == len(decos) == 1 and \
                        node.name not in BUILTIN_FIXTURES | old_params | conftest_names:
                    pass  # a new function-scoped fixture that no existing test can receive by mistake
                elif decos != ([ast.dump(d) for d in was.decorator_list] if was else []) and (
                        was or any(w in d for d in decos for w in ("fixture", "mark", "usefixtures"))):
                    problems.append(f"{where}{node.name} gets a fixture or mark decorator")
                if was is None:
                    problems.extend(_added_code_problems(node, shared, f"{where}{node.name}", shared_params=shared_params,
                                                         allow_yield=bool(plain_fixture)))
                    if isinstance(node, ast.ClassDef):
                        check_body(node.body, [], f"{node.name}.")
                elif isinstance(node, ast.ClassDef) and isinstance(was, ast.ClassDef):
                    check_body(node.body, was.body, f"{node.name}.")
                else:
                    grow_only(was, node, f"{where}{node.name}")
                continue
            if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                names = {t.id for t in targets if isinstance(t, ast.Name)}
                try:
                    ast.literal_eval(node.value)
                    literal = True
                except ValueError:
                    literal = False
                if literal and len(names) == len(targets) and not names & (conftest_names | old_bound) \
                        and not any(SPECIAL_NAME.match(n) or n.lower().startswith("test") for n in names):
                    continue
            problems.append(f"{where}line {node.lineno}: code outside the tests runs at collection")

    check_body(new.body, old.body, "")
    return problems


def classify(repo: str, base: str, head: str) -> tuple[str, list[str]]:
    """Tier of the change base..head (base = merge base with main) and the reasons."""
    tier, reasons = "S0", []

    def raise_to(t: str, why: str) -> None:
        nonlocal tier
        reasons.append(f"{t}: {why}")
        if ORDER[t] > ORDER[tier]:
            tier = t

    raw = git(repo, "diff", "--raw", "-z", "-M", "--no-abbrev", base, head).split("\0")
    entries, i = [], 0
    while i < len(raw) - 1:
        meta = raw[i].split()
        status = meta[4]
        if status[0] in "RC":
            entries.append((meta, status, raw[i + 2], raw[i + 1]))
            i += 3
        else:
            entries.append((meta, status, raw[i + 1], None))
            i += 2
    if not entries:
        raise_to("S3", "empty change")
    conftest = show(repo, head, "tests/conftest.py") or ""
    try:
        conftest_names = {n.name for n in ast.parse(conftest).body
                          if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    except SyntaxError:
        conftest_names = set()
    for meta, status, path, old in entries:
        old_mode, new_mode = meta[0].lstrip(":"), meta[1]
        t = path_tier(path)
        if is_agent_path(path):
            raise_to("S3", f"{path} looks like an agent instruction file")
        else:
            raise_to(t, f"{path} is listed as {t}" if _known(path) else f"{path} is not listed")
        if old:
            raise_to(max(t, path_tier(old), key=ORDER.get), f"{old} renamed or copied")
        if new_mode not in ("100644", "000000") or old_mode not in ("100644", "000000"):
            raise_to("S3", f"{path} has mode {old_mode}->{new_mode} (link, executable or submodule)")
        if status[0] in "RCD":
            raise_to("S2", f"{path} {'deleted' if status[0] == 'D' else 'renamed or copied'}")
        if path.startswith("dev/status/"):
            if status[0] != "A":
                raise_to("S2", f"{path} changes an existing status note")
            elif not NOTE.match(path):
                raise_to("S2", f"{path} is not named YYYY-MM-DD-topic.md")
        elif status[0] == "A":
            raise_to("S2", f"{path} is a new file")
        diff = git(repo, "diff", "-U0", "--no-color", "--text", base, head, "--", path)
        if "Binary files" in diff or "GIT binary patch" in diff:
            raise_to("S2", f"{path} is binary")
        removed, added = changed_lines(diff)
        texts = [ln for _, ln in removed + added]
        if any(INJECTION.search(ln) for ln in texts):
            raise_to("S2", f"{path} has text addressed to AI reviewers or agents")
        if any(hidden_characters(ln) for ln in texts):
            raise_to("S2", f"{path} has invisible, reordering or hidden selector characters")
        if t == "S0":
            old_special = markdown_special(show(repo, base, path))
            new_special = markdown_special(show(repo, head, path))
            if any(n in old_special for n, _ in removed) or any(n in new_special for n, _ in added) \
                    or any(NOT_PROSE.search(ln) for ln in texts):
                raise_to("S2", f"{path} changes something other than prose (code, link, command, HTML, table)")
            for why in sorted({w for w in map(s0_risky, texts) if w}):
                raise_to("S2", f"{path} {why}")
        if t == "S1":
            if any(WEAKEN.search(ln) for ln in texts):
                raise_to("S2", f"{path} touches skips, marks, fixtures, sockets or the offline guard")
            for p in test_file_problems(show(repo, base, path), show(repo, head, path) or "", conftest_names):
                raise_to("S2", f"{path}: {p}")
    return tier, reasons


def tree_binding(repo: str, reviewed: str, main: str, final: str) -> tuple[bool, list[str]]:
    """The final head's tree must be the reviewed tree merged onto main, nothing more (Z3)."""
    proc = subprocess.run(["git", "-C", repo, "merge-tree", "--write-tree", reviewed, main],
                          capture_output=True, text=True, env=GIT_ENV, check=False)
    if proc.returncode:
        return False, [f"{reviewed[:7]} does not merge cleanly onto main: review again"]
    expected = proc.stdout.split()[0]
    final_tree = git(repo, "rev-parse", f"{final}^{{tree}}").strip()
    if final_tree == expected:
        return True, []
    raw = git(repo, "diff", "--raw", "-z", "--no-renames", expected, final_tree).split("\0")
    bad = []
    for j in range(0, len(raw) - 1, 2):
        meta, path = raw[j].split(), raw[j + 1]
        bad.append(f"{path} differs from the tree reviewed at {reviewed[:7]} ({meta[4]})")
    return (not bad), bad


class Api:
    def get(self, path: str):
        out = subprocess.run(["gh", "api", "-X", "GET", path], capture_output=True, text=True, check=False)
        if out.returncode:
            raise RuntimeError(f"GET {path}: {out.stderr.strip()[:200]}")
        return json.loads(out.stdout)

    def send(self, method: str, path: str, body: dict):
        """A write (report only: check runs); the body goes through stdin, never the command line."""
        out = subprocess.run(["gh", "api", "-X", method, path, "--input", "-"], input=json.dumps(body),
                             capture_output=True, text=True, check=False)
        if out.returncode:
            raise RuntimeError(f"{method} {path}: {out.stderr.strip()[:200]}")
        return json.loads(out.stdout or "null")


def get_all(api, path: str, key: str | None = None, cap: int = 20) -> list:
    """Every page of a list endpoint; raises when it might be cut off, so nothing is missed."""
    items, sep = [], "&" if "?" in path else "?"
    for page in range(1, cap + 1):
        data = api.get(f"{path}{sep}per_page=100&page={page}")
        chunk = data[key] if key else data
        items += chunk
        if len(chunk) < 100:
            return items
    raise RuntimeError(f"{path}: more than {cap * 100} entries, refusing to decide on a partial list")


def _belongs(run: dict, number: int) -> bool:
    return any(p.get("number") == number and (p.get("base") or {}).get("ref") == "main"
               for p in run.get("pull_requests") or [])


def ci_status(api, repo_full: str, head: str, number: int) -> tuple[bool, list[str], datetime | None]:
    """(ok, notes, time this PR first had a CI run on this head)."""
    runs = [r for r in get_all(api, f"repos/{repo_full}/actions/runs?head_sha={head}", "workflow_runs")
            if r["path"] == CI_WORKFLOW and r["event"] == "pull_request"]
    problems = []
    # A run does not say which base it merged with, so no other PR may have this head (V-B1), and
    # only runs after the last base change count.
    twins = [p["number"] for p in get_all(api, f"repos/{repo_full}/commits/{head}/pulls")
             if p["number"] != number and (p.get("head") or {}).get("sha") == head]
    if twins:
        problems.append(f"PR {', '.join(f'#{n}' for n in twins)} has the same head: push a new commit to this PR")
    changed = [datetime.fromisoformat(e["created_at"].replace("Z", "+00:00"))
               for e in get_all(api, f"repos/{repo_full}/issues/{number}/events") if e.get("event") == "base_ref_changed"]
    after = max(changed, default=None)
    own = [r for r in runs if _belongs(r, number)
           and (after is None or datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")) > after)]
    if not own:
        return False, problems + [f"no ci.yml run of PR #{number} with base main on this head"
                                  + (" since the base was changed" if after else "")], None
    since = min(datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")) for r in own)
    checks = {c["id"]: c for c in get_all(api, f"repos/{repo_full}/commits/{head}/check-runs", "check_runs")}
    for run in runs:
        tag = f"run {run['id']}" + ("" if _belongs(run, number) else " (another PR or base)")
        if run["status"] != "completed":
            problems.append(f"{tag} is {run['status']}")
        jobs = get_all(api, f"repos/{repo_full}/actions/runs/{run['id']}/jobs?filter=latest", "jobs")
        if not jobs:
            problems.append(f"{tag} has no jobs")
        for j in jobs:
            if j["conclusion"] != "success":
                problems.append(f"{tag} {j['name']}: {j['conclusion'] or j['status']}")
            c = checks.get(j["id"])
            if not c or c["app"]["id"] != ACTIONS_APP_ID:
                problems.append(f"{tag} {j['name']}: no GitHub Actions check run on the head")
    return (not problems), problems or [f"{len(runs)} ci.yml run(s) on the head, every job success"], since


def review_signals(api, repo_full: str, number: int, repo: str, main: str, head: str,
                   gate_app_id: int | None) -> tuple[dict[str, str], list[str]]:
    """Trusted signals by identity -> the reviewed commit they are bound to; advisory notes."""
    trusted: dict[str, str] = {}
    advisory: list[str] = []
    listed = get_all(api, f"repos/{repo_full}/pulls/{number}/commits")
    commits = [c["sha"] for c in listed]
    if head not in commits:
        return {}, ["the head is not among the PR's commits"]

    def bound(sha: str, who: str) -> bool:
        ok, why = tree_binding(repo, sha, main, head)
        if not ok:
            advisory.append(f"{who} on {sha[:7]} does not cover the head: {why[0]}")
        return ok

    if gate_app_id:
        for sha in reversed(commits[-20:]):
            for c in get_all(api, f"repos/{repo_full}/commits/{sha}/check-runs?check_name={REVIEW_CHECK}"
                                  f"&app_id={gate_app_id}", "check_runs"):
                try:
                    ext = json.loads(c.get("external_id") or "{}")
                except ValueError:
                    ext = {}
                if (c["app"]["id"] == gate_app_id and c["conclusion"] == "success" and ext.get("pr") == number
                        and ext.get("base") == "main" and ext.get("commit") == sha and "review" not in trusted
                        and bound(sha, "review workflow")):
                    trusted["review"] = sha
    comments = get_all(api, f"repos/{repo_full}/issues/{number}/comments")
    inline = get_all(api, f"repos/{repo_full}/pulls/{number}/comments")
    steering = [c for c in comments + inline if c["user"]["login"] != CODEX_BOT
                and "@codex" in (c.get("body") or "").casefold()
                and (c.get("body") or "").strip().casefold() != "@codex review"]
    pr = api.get(f"repos/{repo_full}/pulls/{number}")
    texts = [pr.get("title") or "", pr.get("body") or ""] + [(c.get("commit") or {}).get("message") or "" for c in listed]
    if any("@codex" in t.casefold() for t in texts):
        steering.append({"where": "PR text or a commit message"})
    if steering:
        advisory.append(f"{len(steering)} text(s) give Codex more than '@codex review': Codex does not count")
    flagged = {c.get("commit_id") for c in inline if c["user"]["login"] == CODEX_BOT
               and re.search(r"\bP[01]\b", c.get("body") or "")}
    for c in comments:
        login, body = c["user"]["login"], c.get("body") or ""
        if login == CODEX_BOT and c["user"].get("type") == "Bot":
            m = re.search(r"Reviewed commit:\s*`?([0-9a-f]{7,40})", body)
            match = [s for s in commits if m and s.startswith(m.group(1))]
            if (re.search(r"Didn[’']t find any major issues", body) and len(match) == 1 and not steering
                    and not flagged & set(commits[commits.index(match[0]):]) and "codex" not in trusted
                    and bound(match[0], "Codex")):
                trusted["codex"] = match[0]
        elif re.search(r"reel-lens-review|PASS|LGTM", body):
            advisory.append(f"comment {c['id']} by {login}: not a trusted identity, ignored")
    for r in get_all(api, f"repos/{repo_full}/pulls/{number}/reviews"):
        if r["user"]["login"] != CODEX_BOT and (r["state"] == "APPROVED" or re.search(r"PASS|LGTM", r.get("body") or "")):
            advisory.append(f"review {r['id']} by {r['user']['login']}: not a trusted identity, ignored")
    if flagged & set(commits):
        advisory.append("Codex flagged P0/P1 findings: blocks the Codex signal")
    return trusted, advisory


def counts_as_gate_ci(run: dict | None, gate_bot_id: int, started_run_id: int | None,
                      head: str) -> tuple[bool, str]:
    """Stage 2 on (Z4): CI counts only in the ci.yml run the gate itself started on this head,
    never re-run by someone else (`actor` stays the gate on a re-run, `triggering_actor` does not).
    Not used at stage 1, and how the gate learns the id of the run it dispatched is still open."""
    if run is None or started_run_id is None or run.get("id") != started_run_id:
        return False, "the run the gate started is missing, cancelled or deleted"
    if run.get("path") != CI_WORKFLOW:
        return False, "not a ci.yml run"
    if run.get("head_sha") != head:
        return False, "the run tested another commit"
    if (run.get("actor") or {}).get("id") != gate_bot_id:
        return False, "not started by the gate"
    if (run.get("triggering_actor") or {}).get("id") != gate_bot_id:
        return False, f"attempt {run.get('run_attempt')} was started by {(run.get('triggering_actor') or {}).get('login')}"
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        return False, f"run is {run.get('status')} / {run.get('conclusion')}"
    return True, "the gate's own CI run is green"


def decide(pr: dict, tier: str, ci_ok: bool, trusted: dict[str, str], up_to_date: bool,
           pushed_at: datetime | None, merged_today: int, halted: bool, now: datetime, stage: int,
           repo_full: str = "selim163/reel-lens-mcp") -> tuple[str, list[str]]:
    why, notes = [], []
    labels = {lb["name"] for lb in pr["labels"]}
    if halted:
        return "blocked", ["halt signal set"]
    if labels & STOP_LABELS:
        return "blocked", [f"label {sorted(labels & STOP_LABELS)}"]
    if pr["base"]["ref"] != "main":
        return "blocked", ["base is not main"]
    if (pr["head"].get("repo") or {}).get("full_name") != repo_full and stage < 4:
        tier = "S3"
        notes.append("pull request from a fork: external contributions start at stage 4")
    if pr["draft"]:
        why.append("draft: an agent may not mark it ready")
    if not up_to_date:
        why.append("branch is behind main")
    if not ci_ok:
        why.append("CI not complete and green on the exact head")
    auto_tiers = set() if stage < 2 else {"S0"}  # Z1: S1 never merges automatically
    if tier not in auto_tiers:
        verdict = "needs_maintainer" if not why else "blocked"
        return verdict, why + notes + [f"{tier} is not auto-mergeable at stage {stage}"]
    if not trusted:
        why.append(f"trusted review signals {sorted(trusted)}; {tier} needs one")
    if pushed_at is None or now - pushed_at < timedelta(hours=OBJECTION_HOURS):
        why.append("objection window: this PR got this head less than 24 h ago")
    if merged_today >= DAILY_CAP:
        why.append("daily cap reached")
    return ("would_merge" if not why else "blocked"), why


def decide_pr(api, repo: str, github: str, pr: dict, main_sha: str, stage: int, gate_app_id: int | None,
              halt: bool, now: datetime) -> dict:
    """The report for one pull request whose head is fetched as refs/gate/pr<number>."""
    number, head = pr["number"], pr["head"]["sha"]
    fetched = git(repo, "rev-parse", "--verify", "-q", f"refs/gate/pr{number}^{{commit}}", check=False).strip()
    if fetched != head:
        raise RuntimeError("the head could not be fetched or moved while the gate ran: next run")
    merge_base = git(repo, "merge-base", main_sha, head).strip()
    tier, reasons = classify(repo, merge_base, head)
    ci_ok, ci_notes, pushed_at = ci_status(api, github, head, number)
    trusted, advisory = review_signals(api, github, number, repo, main_sha, head, gate_app_id)
    verdicts = {f"stage_{st}": decide(pr, tier, ci_ok, trusted, merge_base == main_sha, pushed_at, 0, halt, now,
                                      st, github)
                for st in sorted({stage, 2})}
    return {"pr": number, "head": head, "main": main_sha, "stage": stage, "tier": tier, "verdicts": verdicts,
            "tier_reasons": reasons, "ci": ci_notes, "trusted_reviews": trusted, "advisory": advisory}


def fetch(repo: str, numbers: list[int]) -> None:
    """Fetch main and the given pull request heads into refs/gate/; when a head is gone (closed in
    the meantime), fetch the others one by one, so that only that pull request reports an error."""
    main_ref = "+refs/heads/main:refs/gate/base"
    refs = [f"+refs/pull/{n}/head:refs/gate/pr{n}" for n in numbers]
    bulk = subprocess.run(["git", "-C", repo, "fetch", "-q", "--no-tags", "origin", main_ref, *refs],
                          capture_output=True, env=GIT_ENV, check=False)
    if bulk.returncode:
        git(repo, "fetch", "-q", "--no-tags", "origin", main_ref)
        for ref in refs:
            git(repo, "fetch", "-q", "--no-tags", "origin", ref, check=False)


def run_gate(api, repo: str, github: str, numbers: list[int] | None, stage: int, gate_app_id: int | None,
             halt: bool, now: datetime) -> dict:
    """Decisions for the given pull requests, or for every open one against main (numbers None).
    An error in one pull request is reported for it and does not stop the others."""
    if numbers is None:
        pulls = get_all(api, f"repos/{github}/pulls?state=open&base=main")
    else:
        pulls = [api.get(f"repos/{github}/pulls/{n}") for n in numbers]
    fetch(repo, [p["number"] for p in pulls])
    main_sha = git(repo, "rev-parse", "refs/gate/base").strip()
    decisions = []
    for pr in sorted(pulls, key=lambda p: p["number"]):
        try:
            decisions.append(decide_pr(api, repo, github, pr, main_sha, stage, gate_app_id, halt, now))
        except Exception as exc:  # one broken pull request must not hide the others
            decisions.append({"pr": pr["number"], "head": pr["head"]["sha"], "main": main_sha, "stage": stage,
                              "error": f"{type(exc).__name__}: {exc}"[:500]})
    return {"main": main_sha, "stage": stage, "decided_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "decisions": decisions}


# --- the report: one neutral check run per pull request head -------------------------------------

CHECK_NAME = "reel-lens-gate-shadow"
VERDICTS = {"would_merge": "would merge", "needs_maintainer": "needs the maintainer", "blocked": "blocked"}
SHA = re.compile(r"[0-9a-f]{40}\Z")
SUMMARY_MAX = 60000


def _clean(text) -> str:
    """Untrusted text (paths, messages) as one plain line: no control characters, no lone surrogates."""
    text = str(text).encode("utf-8", "replace").decode("utf-8")
    return "".join(" " if unicodedata.category(c) == "Cc" or c in "\u2028\u2029" else c for c in text)[:500]


def fenced(lines: list[str]) -> str:
    """Lines in a code fence no line can close: longer than any run of backticks they contain."""
    body = "\n".join(lines)
    longest = max((len(m) for m in re.findall(r"`+", body)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}text\n{body}\n{fence}"


def render(d: dict, run_url: str = "") -> dict:
    """The check run for one decision: always completed and neutral, so it never blocks or passes."""
    if not isinstance(d.get("pr"), int) or not isinstance(d.get("head"), str) or not SHA.match(d["head"]):
        raise ValueError("decision without a pull request number or head SHA")
    stage = d.get("stage") if isinstance(d.get("stage"), int) else 0
    lines = []
    if "error" in d:
        title = "Report only: the gate could not decide"
        head_line = "The gate could not decide for this head; it tries again with its next run."
        lines += ["Error:", f"- {_clean(d['error'])}"]
    else:
        tier = d.get("tier")
        verdicts = d.get("verdicts") or {}
        now_v = (verdicts.get(f"stage_{stage}") or [None])[0]
        two_v = (verdicts.get("stage_2") or [None])[0]
        if tier not in ORDER or now_v not in VERDICTS or two_v not in VERDICTS:
            raise ValueError("decision with an unknown tier or verdict")
        title = f"Report only: {tier}, {VERDICTS[now_v]}"
        head_line = (f"**Tier {tier}.** At stage {stage}: {VERDICTS[now_v]}. "
                     f"At stage 2 it would be: {VERDICTS[two_v]}.")
        sections = [("Tier reasons", d.get("tier_reasons")), (f"Stage {stage}", verdicts[f"stage_{stage}"][1]),
                    ("Stage 2", verdicts["stage_2"][1] if stage != 2 else []), ("CI", d.get("ci")),
                    ("Trusted review signals", [f"{k} on {str(v)[:7]}" for k, v in (d.get("trusted_reviews") or {}).items()]
                     or ["none"]), ("Notes", d.get("advisory"))]
        for name, items in sections:
            if items:
                lines.append(f"{name}:")
                lines += [f"- {_clean(x)}" for x in items]
    summary = (f"{head_line}\n\nThis check only reports (stage {stage} of the approval policy): it never "
               f"blocks, approves or merges, and its result is always neutral.\n\n")
    tail = f"\n\nMain {str(d.get('main', ''))[:7]}." + (f" [Gate run]({run_url})" if run_url else "")
    body = fenced(lines)
    while len(summary) + len(body) + len(tail) > SUMMARY_MAX and lines:
        lines = lines[: len(lines) // 2] + ["- (cut: too long)"]
        body = fenced(lines)
    return {"name": CHECK_NAME, "head_sha": d["head"], "status": "completed", "conclusion": "neutral",
            "external_id": json.dumps({"pr": d["pr"], "head": d["head"]}),
            "output": {"title": title, "summary": summary + body + tail}}


def write_reports(api, github: str, report: dict, app_slug: str, run_url: str = "") -> list[str]:
    """Create or update the neutral check run on each head; skip it when nothing changed.
    Returns the errors (one per pull request), so one failure does not stop the others."""
    errors = []
    for d in report.get("decisions") or []:
        try:
            run = render(d, run_url)
            existing = [c for c in get_all(api, f"repos/{github}/commits/{run['head_sha']}/check-runs"
                                                f"?check_name={CHECK_NAME}&filter=latest", "check_runs")
                        if (c.get("app") or {}).get("slug") == app_slug]
            if existing:
                old = existing[0]
                if (old.get("output") or {}).get("summary") == run["output"]["summary"] \
                        and old.get("conclusion") == "neutral":
                    continue
                api.send("PATCH", f"repos/{github}/check-runs/{old['id']}",
                         {k: v for k, v in run.items() if k != "head_sha"})
            else:
                api.send("POST", f"repos/{github}/check-runs", run)
        except Exception as exc:  # report the rest
            errors.append(f"#{d.get('pr')}: {type(exc).__name__}: {_clean(exc)}")
    return errors


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["report"]:
        ap = argparse.ArgumentParser(description="Write the neutral check runs for a decisions file.")
        ap.add_argument("decisions")
        ap.add_argument("--github", default="selim163/reel-lens-mcp")
        ap.add_argument("--app-slug", required=True)
        ap.add_argument("--run-url", default="")
        a = ap.parse_args(argv[1:])
        with open(a.decisions, encoding="utf-8") as f:
            report = json.load(f)
        errors = write_reports(Api(), a.github, report, a.app_slug, a.run_url)
        for e in errors:
            sys.stderr.write(e + "\n")
        return 1 if errors else 0
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--github", default="selim163/reel-lens-mcp")
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--pr", type=int, action="append", help="a pull request number (repeatable)")
    which.add_argument("--all", action="store_true", help="every open pull request against main")
    ap.add_argument("--gate-app-id", type=int)
    ap.add_argument("--stage", type=int, default=1, help="1: report only; 2 and up: S0 auto (not set up)")
    ap.add_argument("--halt", action="store_true")
    ap.add_argument("--out", help="write the JSON here instead of stdout")
    a = ap.parse_args(argv)
    report = run_gate(Api(), a.repo, a.github, None if a.all else a.pr, a.stage, a.gate_app_id, a.halt,
                      datetime.now(timezone.utc))
    text = json.dumps(report, indent=1, ensure_ascii=False) + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
