"""time_if_held_up in conftest.py: which tests are made once more, and what is red all the same.

A pytest of its own runs one test for each case, with a clock that only the case turns: how long its search takes, how much
of that the computer stood still, and how long it let it wait for a core.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

CASES = {  # for each try: seconds of the search, which has 2; standstill; wait for a core
    "in time": [(1.9, 0, 0)],
    "in time, although the computer stood still": [(1.9, 1.5, 0)],
    "too slow": [(2.1, 0, 0)],
    "too slow, and a little standstill that is none": [(2.1, 0.07, 0)],
    "too slow, and it had to wait a little": [(2.1, 0, 0.9)],
    "held up once": [(5, 4, 0), (1, 0, 0)],
    "held up twice": [(5, 4, 0), (5, 3.5, 0)],
    "a busy computer": [(5, 0, 4), (5, 0, 4)],
    "too slow, and held up": [(5, 4, 0), (2.1, 0, 0)],
    "too slow each time, and held up each time": [(5, 2, 0), (5, 2, 0)],
    "too slow on a busy computer": [(5, 0, 2), (5, 0, 2)],
    "wrong, and held up": [(1, 4, 0), (1, 4, 0)],
}
GREEN = ["in time", "in time, although the computer stood still", "held up once", "held up twice", "a busy computer"]
INNER = """
import collections, json
from pathlib import Path
from types import SimpleNamespace

import conftest
import pytest
from reel_lens import cut_short

now, tries, case = [0.0], collections.Counter(), SimpleNamespace()
conftest.time = SimpleNamespace(perf_counter=lambda: now[0], process_time=lambda: 0.0, sleep=lambda seconds: None)
conftest.crowded_out = lambda computed: case.wait
CASES = json.loads(Path("cases.json").read_text())


def search():
    now[0] += case.took
    case.machine.stopped = max(case.machine.stopped, case.still)
    case.machine.lost += case.still
    return case.took < cut_short.SEARCH_SECONDS


cut_short._search = search


@pytest.fixture
def machine():
    return SimpleNamespace(stopped=0.0, lost=0.0)


@pytest.mark.parametrize("name", CASES, ids=str)
def test_it(name, tmp_path, machine, time_if_held_up):
    assert not list(tmp_path.iterdir()), "a folder of its own for each try"
    (tmp_path / "made").touch()
    case.took, case.still, case.wait = CASES[name][tries[name]]
    case.machine = machine
    tries[name] += 1
    Path("tries.json").write_text(json.dumps(tries))
    assert time_if_held_up == (1.0 if tries[name] == 1 else 20.0)
    assert cut_short._search() and not name.startswith("wrong")
"""


@pytest.fixture(scope="module")
def ran(tmp_path_factory):
    folder = tmp_path_factory.mktemp("held-up")
    (folder / "cases.json").write_text(json.dumps(CASES))
    (folder / "test_inner.py").write_text(INNER)
    paths = [str(Path(__file__).parent), *filter(None, [os.environ.get("PYTHONPATH")])]
    command = [sys.executable, "-m", "pytest", "-p", "conftest", "-p", "no:cacheprovider", "-rA", "--rootdir", str(folder)]
    done = subprocess.run(
        [*command, "--basetemp", str(folder / "tmp"), "test_inner.py"],
        cwd=folder, env={**os.environ, "PYTHONPATH": os.pathsep.join(paths)}, capture_output=True, text=True, timeout=300,
    )
    return done.stdout, json.loads((folder / "tries.json").read_text())


@pytest.mark.parametrize("name", CASES)
def test_a_test_is_made_once_more_only_when_the_computer_held_it_up(ran, name):
    said, tries = ran
    told = set(re.findall(rf"^(PASSED|FAILED|ERROR) test_inner.py::test_it\[{re.escape(name)}\]", said, re.MULTILINE))
    assert tries[name] == len(CASES[name]), said
    assert told == {"PASSED"} if name in GREEN else told & {"FAILED", "ERROR"}, said


def test_each_test_counts_once_and_the_log_names_what_was_made_once_more(ran):
    said, tries = ran
    again = {name for name in CASES if f"because the computer held it up: test_inner.py::test_it[{name}]" in said}
    assert again == {name for name in CASES if tries[name] == 2}, said
    ends = said.strip().splitlines()[-1]
    assert "4 failed, 8 passed, 7 warnings, 3 errors" in ends, said
    assert re.search(r"search took 5\.00 s, not under 2; the computer stood still for 2\.00", said)
