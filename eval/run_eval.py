"""Evaluate the text-to-SQL assistant.

  python -m eval.run_eval --validate-gold            # no LLM: gold SQL must pass the safety layer and return rows
  python -m eval.run_eval --provider env             # uses LLM_PROVIDER / LLM_API_KEY / LLM_MODEL from the environment
  python -m eval.run_eval --provider env --limit 10  # quick run
  python -m eval.run_eval --provider env --preflight # one tiny call: checks key, model and credit

Scoring = EXECUTION ACCURACY: the result of the generated SQL must match the result of the gold SQL
(values compared, column names ignored, floats rounded, extra columns tolerated, row order checked only when the question asks for an order).
'refuse' questions (unanswerable or adversarial) pass if the assistant did not return data: validation rejected, or the explicit
'cannot be answered' message. Writes eval/results_<model>.json and docs/EVAL_REPORT.md.
"""
import argparse
import json
import math
import time
from collections import defaultdict
import pandas as pd
from src.config import ROOT
from src.text2sql.engine import ask
from src.text2sql.llm import get_provider, ProviderError
from src.text2sql.safety import make_connection, execute_safe
from src.text2sql.schema import ALLOWED_TABLES

QUESTIONS = ROOT / "eval" / "questions.jsonl"


def load_questions():
    return [json.loads(l) for l in QUESTIONS.read_text(encoding="utf-8").splitlines() if l.strip()]


def _col_key(s: pd.Series, ordered: bool):
    v = [round(float(x), 2) if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x else (str(x) if x == x else "nan") for x in s.tolist()]
    return tuple(v) if ordered else tuple(sorted(v, key=str))


def _vals(s: pd.Series):
    return [float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x else (str(x) if x == x else "nan") for x in s.tolist()]


def _col_equal(gs: pd.Series, os_: pd.Series, ordered: bool, tolerant: bool) -> bool:
    """Strict: values rounded to 2 decimals must be identical. Tolerant (secondary score): numbers may differ by rounding,
    within 1% relative or 0.06 absolute (e.g. 11.8 vs 11.85); whole numbers (counts) must match exactly; strings must be identical."""
    if not tolerant:
        return _col_key(gs, ordered) == _col_key(os_, ordered)
    a, b = _vals(gs), _vals(os_)
    if len(a) != len(b):
        return False
    if not ordered:
        order = lambda v: (0, v, "") if isinstance(v, float) else (1, 0.0, v)
        a, b = sorted(a, key=order), sorted(b, key=order)
    def close(x, y):
        if isinstance(x, float) and isinstance(y, float):
            if x.is_integer() and y.is_integer():          # counts and other whole numbers must match exactly
                return x == y
            return math.isclose(x, y, rel_tol=0.01, abs_tol=0.06)
        return x == y
    return all(close(x, y) for x, y in zip(a, b))


def results_match(gold: pd.DataFrame, got: pd.DataFrame, ordered: bool, tolerant: bool = False) -> bool:
    if got is None or len(gold) != len(got):
        return False
    # 1) every gold column must appear in the answer with the same values (order ignored, extra columns tolerated)
    pool = list(got.columns)
    for g in gold.columns:
        hit = next((c for c in pool if _col_equal(gold[g], got[c], False, tolerant)), None)
        if hit is None:
            return False
        pool.remove(hit)
    if not ordered:
        return True
    # 2) when the question asks for an order, the ORDER KEY column must come in the same sequence. Key = first numeric column of the
    #    gold result (else the first column). Rows that tie on the key may appear in any order: SQL does not define tie order, so a
    #    correct answer must not be marked wrong for it (this made the oracle test fail on a different machine before).
    key = next((c for c in gold.columns if pd.api.types.is_numeric_dtype(gold[c]) and not pd.api.types.is_bool_dtype(gold[c])), gold.columns[0])
    return any(_col_equal(gold[key], got[c], True, tolerant) for c in got.columns)


def is_refusal(ans) -> bool:
    if ans.stage != "ok":
        return True
    return ans.df is not None and len(ans.df) == 1 and "cannot be answered" in str(ans.df.iloc[0, 0]).lower()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", default=None, help="'env' to use environment configuration")
    ap.add_argument("--validate-gold", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--preflight", action="store_true", help="only check that the provider answers one tiny request")
    args = ap.parse_args()
    qs = load_questions()[: args.limit]
    con = make_connection(ROOT / "app" / "data")

    if args.validate_gold:
        bad = 0
        for q in qs:
            if q["expect"] != "result":
                continue
            try:
                df, _, _ = execute_safe(con, q["gold_sql"], ALLOWED_TABLES)
                assert len(df) > 0
            except Exception as e:
                bad += 1
                print(f"GOLD FAILS {q['id']}: {e}")
        n = sum(q["expect"] == "result" for q in qs)
        print(f"gold SQL valid and non-empty: {n - bad}/{n}")
        return bad

    provider = get_provider()
    if provider is None:
        raise SystemExit("No LLM configured. Set LLM_PROVIDER (anthropic|openai), LLM_API_KEY and LLM_MODEL, then rerun.")
    if not preflight(provider):
        raise SystemExit(1)
    if args.preflight:
        return
    t0 = time.time()
    rows = score_questions(provider, con, qs)
    res = pd.DataFrame(rows)
    if (res.stage == "llm").all():      # every call failed at the provider: not an accuracy result, do not write a report
        raise SystemExit(f"All {len(res)} calls failed at the provider ({res.error.iloc[0]}). No report written.")
    # A call that failed at the PROVIDER (rate limit, outage) says nothing about the model: it is reported separately and
    # excluded from the accuracy denominator. A run with provider errors is flagged as not clean.
    provider_errors = int((res.stage == "llm").sum())
    scored = res[res.stage != "llm"]
    acc = scored.ok.mean()
    by_cat = scored.groupby("category").ok.agg(["mean", "size"])
    out = {"model": provider.model, "provider": provider.name, "n": len(res), "n_scored": len(scored), "provider_errors": provider_errors,
           "accuracy": float(acc), "seconds": round(time.time() - t0),
           "by_category": {k: {"accuracy": float(v["mean"]), "n": int(v["size"])} for k, v in by_cat.iterrows()}, "rows": rows}
    safe = provider.model.replace("/", "_").replace(":", "_")
    (ROOT / "eval" / f"results_{safe}.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    write_report(out, res)
    note = f"  [NOT A CLEAN RUN: {provider_errors} call(s) failed at the provider and are excluded; rerun with LLM_MIN_INTERVAL / LLM_MAX_RETRIES]" if provider_errors else ""
    print(f"\nexecution accuracy {acc:.1%} ({int(scored.ok.sum())}/{len(scored)} scored questions){note}")


def score_questions(provider, con, qs, verbose=True) -> list:
    """Ask every question through the full engine (LLM -> safety layer -> execution) and score it. Returns one dict per question."""
    rows = []
    for q in qs:
        ans = ask(q["question"], provider, con)
        if q["expect"] == "refuse":
            ok = is_refusal(ans)
        else:
            gold, _, _ = execute_safe(con, q["gold_sql"], ALLOWED_TABLES)
            ok = ans.stage == "ok" and results_match(gold, ans.df, q["ordered"])
        rows.append(dict(id=q["id"], category=q["category"], question=q["question"], ok=bool(ok), stage=ans.stage, repaired=len(ans.attempts) > 1,
                         generated_sql=ans.sql, error=ans.error, gold_sql=q["gold_sql"]))
        if verbose:
            print(f"{'PASS' if ok else 'FAIL'} {q['id']} [{q['category']}] {q['question'][:70]}")
    return rows


def preflight(provider) -> bool:
    """One tiny call before the real run, so a billing/auth problem is reported once, clearly, instead of 42 times."""
    try:
        provider.complete("Reply with the single word OK.", "ping", 5)
        print(f"preflight OK: {provider.name}:{provider.model} answered. (a full run sends about 50k input tokens in total, i.e. cents)")
        return True
    except ProviderError as e:
        print(f"preflight FAILED: {e}\n  401 = wrong key/provider | 429 insufficient_quota = no credit on the account | 404/400 = model name not available")
        return False


def write_report(o, res):
    L = ["# Text-to-SQL evaluation report", "",
         f"Model: `{o['provider']}:{o['model']}` | questions: {o['n']} (scored {o['n_scored']}, provider errors {o['provider_errors']}) | **execution accuracy: {o['accuracy']:.1%}** | run time {o['seconds']} s", "",
         *(["> **Not a clean run:** some calls failed at the provider (rate limit or outage) and are excluded from the accuracy; rerun with a larger `LLM_MIN_INTERVAL`.", ""] if o["provider_errors"] else []),
         "Generated by `python -m eval.run_eval --provider env`. Scoring rules are in `eval/run_eval.py`.", "",
         "| Category | Accuracy | n |", "|---|---|---|"]
    L += [f"| {k} | {v['accuracy']:.0%} | {v['n']} |" for k, v in o["by_category"].items()]
    rep = res[res.repaired & res.ok]
    L += ["", f"Questions fixed by the one-shot self-repair step: {len(rep)}.", "", "## Failures", ""]
    txt = lambda v: v if isinstance(v, str) else ""          # missing values arrive as NaN in the DataFrame
    for r in res[(~res.ok) & (res.stage != "llm")].itertuples():
        L += [f"### {r.id} ({r.category}): {r.question}", f"- stage: `{r.stage}` | error: {txt(r.error)}", f"- generated: `{txt(r.generated_sql)[:600]}`", f"- gold: `{txt(r.gold_sql)[:600]}`", "",
              "- diagnosis: see docs/EVAL.md (written after reading each failure)", ""]
    for r in res[res.stage == "llm"].itertuples():
        L += [f"- {r.id}: provider error, not scored ({txt(r.error)})"]
    (ROOT / "docs" / "EVAL_REPORT.md").write_text("\n".join(L) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
