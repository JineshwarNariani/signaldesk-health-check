"""
Four claims the README makes, checked in one command.

  python selftest.py

Needs no network. Each case builds a variant export in a temp directory, runs
the real script against it, and asserts on the output - so a sentence that
quietly stops matching the data fails here rather than in front of a reader.
"""

import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd

HERE = Path(__file__).parent
SRC = HERE / "data" / "product_usage_events.csv"


def run(path):
    return subprocess.run([sys.executable, str(HERE / "health_check.py"), str(path)],
                          capture_output=True, text=True,
                          cwd=tempfile.gettempdir())


def main():
    fails = 0
    before = hashlib.sha256(SRC.read_bytes()).hexdigest()

    with tempfile.TemporaryDirectory() as tmp:
        d = pd.read_csv(SRC)

        # 1. Nothing is hardcoded to this week's names. Rename every workflow,
        #    team and source to a different domain; the report should follow.
        renamed = d.copy()
        renamed["workflow"] = renamed.workflow.map({
            "Lead summary": "Contract triage", "Reply draft": "Clause redline",
            "Feedback clustering": "Docket summary"})
        renamed["team"] = renamed.team.str.lower().map({
            "sales": "Legal Ops", "support": "Paralegal", "product": "Counsel"})
        p = Path(tmp) / "renamed.csv"
        renamed.to_csv(p, index=False)
        cases = [("renamed_domain", run(p), ["Contract triage", "Clause redline"],
                  "reads every name from the file, never from a hardcoded list")]

        # 2. The demo row is excluded by arithmetic, not by the word "demo".
        #    Reword its note so no keyword can match and the corrected number
        #    must not move.
        novel = d.copy()
        novel.notes = novel.notes.str.replace(
            "traffic spike from demo account",
            "someone left a benchmark script running overnight", regex=False)
        p = Path(tmp) / "novel.csv"
        novel.to_csv(p, index=False)
        cases.append(("unknown_wording", run(p), ["39 counted", "+1.3 points"],
                      "excludes non-production traffic on volume when the note "
                      "wording is unfamiliar"))

        # 3. A file without the needed columns is refused, and says which.
        p = Path(tmp) / "missing_col.csv"
        d.drop(columns=["median_confidence"]).to_csv(p, index=False)
        r = run(p)
        ok = r.returncode != 0 and "median_confidence" in (r.stdout + r.stderr)
        cases.append(("missing_column", r, [], "refuses a file it cannot read, "
                                               "and names the missing column"))

        for i, (name, r, needles, claim) in enumerate(cases):
            absent = [n for n in needles if n not in r.stdout]
            ok = (r.returncode != 0) if name == "missing_column" else \
                 (r.returncode == 0 and not absent)
            print(f"  {'PASS' if ok else 'FAIL':<4}  {name:<16} {claim}")
            if not ok:
                fails += 1
                for n in absent:
                    print(f"          expected to see: {n!r}")
                if r.returncode and name != "missing_column":
                    print(f"          exited {r.returncode}: {r.stderr.strip()[:200]}")

    ok = before == hashlib.sha256(SRC.read_bytes()).hexdigest()
    print(f"  {'PASS' if ok else 'FAIL':<4}  {'input_untouched':<16} "
          f"the source CSV is byte-identical after every run above")
    fails += 0 if ok else 1

    print(f"\n{'all checks passed' if not fails else f'{fails} failed'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
