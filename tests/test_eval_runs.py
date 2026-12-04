"""The committed evaluation runs must be reproducible offline: re-executing every saved generated SQL against the gold SQL
must give exactly the accuracy that was recorded. Also tests the rounding-tolerant scorer."""
import json
import pandas as pd
import pytest
from src.config import ROOT
from src.text2sql.safety import make_connection
from eval.run_eval import results_match, load_questions
from eval.rescore import rescore

RUNS = sorted((ROOT / "eval" / "runs").glob("*.json"))
pytestmark = pytest.mark.skipif(not RUNS or not (ROOT / "app" / "data" / "dim_listing.parquet").exists(), reason="no committed runs or app data")


@pytest.mark.parametrize("path", RUNS, ids=lambda p: p.stem)
def test_recorded_accuracy_reproduces_offline(path):
    con = make_connection(ROOT / "app" / "data")
    qs = {q["id"]: q for q in load_questions()}
    run, res = rescore(path, con, qs)
    strict = sum(v[0] for v in res.values())
    assert strict == round(run["accuracy"] * run["n_scored"]), path.stem
    assert run["provider_errors"] == 0 and run["n"] == 42 and run["n_scored"] == 42


def test_all_refusal_questions_refused_in_every_run():
    for path in RUNS:
        run = json.loads(path.read_text(encoding="utf-8"))
        refuse_ids = {q["id"] for q in load_questions() if q["expect"] == "refuse"}
        assert all(r["ok"] for r in run["rows"] if r["id"] in refuse_ids), path.stem


def test_tolerant_scorer_accepts_rounding_but_not_counts_or_formats():
    gold = pd.DataFrame({"d": ["a", "b"], "pct": [11.85, 40.2]})
    assert not results_match(gold, pd.DataFrame({"d": ["a", "b"], "p": [11.8, 40.2]}), False)               # strict: 11.8 != 11.85
    assert results_match(gold, pd.DataFrame({"d": ["a", "b"], "p": [11.8, 40.2]}), False, tolerant=True)     # rounding accepted
    counts = pd.DataFrame({"n": [1676]})
    assert not results_match(counts, pd.DataFrame({"n": [1665]}), False, tolerant=True)                       # a different count is NOT rounding
    month = pd.DataFrame({"m": [7]})
    assert not results_match(month, pd.DataFrame({"m": ["July"]}), False, tolerant=True)                      # format differences are not tolerated
    frac = pd.DataFrame({"x": [27.8]})
    assert not results_match(frac, pd.DataFrame({"x": [0.278]}), False, tolerant=True)                        # fraction vs percent is not tolerated
