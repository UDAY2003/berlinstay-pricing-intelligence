"""Re-score saved evaluation runs OFFLINE (no LLM calls): re-executes each run's generated SQL against the gold SQL.

  python -m eval.rescore                      # all runs in eval/runs/*.json
Reports the STRICT score (headline, values rounded to 2 decimals must match) and the secondary ROUNDING-TOLERANT score
(non-integer numbers may differ within 1% relative / 0.06 absolute, e.g. 11.8 vs 11.85; counts must be exact). Format differences (month name vs number,
fraction vs percent) are NOT tolerated by either score: they are listed for manual adjudication in docs/EVAL.md.
"""
import json
from src.config import ROOT
from src.text2sql.safety import make_connection, execute_safe
from src.text2sql.schema import ALLOWED_TABLES
from eval.run_eval import load_questions, results_match, is_refusal


def rescore(path, con, qs):
    run = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for row in run["rows"]:
        q = qs[row["id"]]
        if row["stage"] == "llm":
            continue
        if q["expect"] == "refuse":
            strict = tolerant = row["ok"]
        else:
            gold, _, _ = execute_safe(con, q["gold_sql"], ALLOWED_TABLES)
            try:
                got, _, _ = execute_safe(con, row["generated_sql"], ALLOWED_TABLES)
            except Exception:
                got = None
            strict = got is not None and results_match(gold, got, q["ordered"])
            tolerant = got is not None and results_match(gold, got, q["ordered"], tolerant=True)
        out[row["id"]] = (strict, tolerant)
    return run, out


def main():
    con = make_connection(ROOT / "app" / "data")
    qs = {q["id"]: q for q in load_questions()}
    for path in sorted((ROOT / "eval" / "runs").glob("*.json")):
        run, res = rescore(path, con, qs)
        n = len(res)
        strict, tol = sum(v[0] for v in res.values()), sum(v[1] for v in res.values())
        flips = [i for i, v in res.items() if v[1] and not v[0]]
        recorded = round(run["accuracy"] * run["n_scored"])
        print(f"{path.stem:40s} strict {strict}/{n} = {strict / n:.1%} (recorded {recorded}) | rounding-tolerant {tol}/{n} = {tol / n:.1%} | rescued by tolerance: {flips}")


if __name__ == "__main__":
    main()
