"""Plan 8.2: every widget has a real source, an estimate label, or is removed, and the table says where it is drawn.

twin/docs/ui-widget-sources.md lists each widget with its state and the file of twin/docs/ui-reference/ that draws it.
A real or estimate row must name a file that contains the text it gives, so the table cannot drift from the code;
a removed or not built row must name none. The live modules must not label live data as sample.
"""
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"
UI = DOCS / "ui-reference"
STATES = {"real", "estimate", "removed", "not built"}
DRAWN = re.compile(r"^`([\w.-]+): (.+)`$")


def rows():
    out = []
    for line in (DOCS / "ui-widget-sources.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == 5 and cells[0] not in ("Widget", "---") and not set(cells[0]) <= {"-"}:
            out.append(cells)
    return out


def test_the_table_has_rows():
    assert len(rows()) >= 30


def test_every_row_has_a_known_state():
    bad = [(r[0], r[2]) for r in rows() if r[2] not in STATES]
    assert not bad, f"unknown state: {bad}"


def test_real_and_estimate_rows_point_at_code_that_draws_them():
    problems = []
    for widget, _source, state, _plan, drawn in rows():
        if state in ("real", "estimate"):
            m = DRAWN.match(drawn)
            if not m:
                problems.append(f"{widget}: 'Drawn by' must be `file: text`, got {drawn!r}")
            elif not (UI / m[1]).is_file():
                problems.append(f"{widget}: {m[1]} does not exist")
            elif m[2] not in (UI / m[1]).read_text(encoding="utf-8"):
                problems.append(f"{widget}: {m[1]} does not contain {m[2]!r}")
    assert not problems, "\n".join(problems)


def test_removed_and_not_built_rows_name_no_file():
    bad = [r[0] for r in rows() if r[2] in ("removed", "not built") and r[4] != "none"]
    assert not bad, f"these should say none: {bad}"


def test_estimates_are_labelled_in_the_code():
    live = (UI / "live-views.js").read_text(encoding="utf-8")
    assert live.count("Estimate (rule-based)") >= 1
    assert "estimate()" in live, "forecast and risk must show the estimate label"


def test_live_modules_do_not_call_live_data_a_sample():
    for name in ("live.js", "live-views.js", "live-brain.js", "live-citizens.js", "live-cities.js"):
        code = "\n".join(l for l in (UI / name).read_text(encoding="utf-8").splitlines() if not l.strip().startswith(("/*", "*", "//")))
        assert "(sample)" not in code, f"{name} labels something a sample"
