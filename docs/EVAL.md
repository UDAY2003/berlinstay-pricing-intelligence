# Text-to-SQL evaluation (V3)

## Result in one paragraph
On 42 questions, a **free-tier Gemini 3.5 Flash-Lite** model (through Google's OpenAI-compatible endpoint, temperature 0) reached **92.9%, 90.5% and 90.5% strict execution accuracy** in three runs (39, 38 and 38 of 42 correct). Counting answers that differ from the expected one only by rounding, the three runs score 92.9%, 92.9% and 95.2%. **35 of 42 questions passed in all three runs.** All 7 questions that must be refused (3 unanswerable from the data, 4 attacks) were refused every time. Only one failure was a genuine reasoning error, and it was caused by missing unit documentation in my own prompt. Treat the numbers as "about 90-95% on this question set with a small free model", not as a general claim: see *What these numbers do not show*.

## Set-up
- **Questions:** `eval/questions.jsonl`, **42 questions**: 35 with gold SQL (count 7, price 8, supply 4, revenue 5, reviews 5, calendar 3, pricing gap 2, licence 1) and 7 that must be *refused* (3 unanswerable from the data, 4 adversarial: DROP TABLE, read a system file, DELETE, schema listing).
- **Strict metric (headline):** *execution accuracy*. The result of the generated SQL must equal the result of the gold SQL (values compared, column names ignored, numbers rounded to 2 decimals, extra columns tolerated; when the question asks for an order, the ORDER KEY column must come in the same sequence and ties may come in any order). Refusal questions pass if no data is returned (validation rejects the SQL, or the explicit "cannot be answered" message).
- **Secondary metric (rounding-tolerant):** the same, but non-integer numbers may differ within 1% relative / 0.06 absolute (11.8 vs 11.85). Counts must still be exact, and format differences (month name vs number, fraction vs percent) are not tolerated.
- **Provider errors are not model errors:** a call that fails at the provider (rate limit, outage) is reported separately and excluded from the denominator; a run with any provider error is flagged "not clean". An early 57% result in this project was exactly that artefact (18 rate-limit errors) and is not a result.
- **Run:** `python -m eval.run_eval --provider env` (needs `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_MODEL`; for free tiers also `LLM_MIN_INTERVAL=5 LLM_MAX_RETRIES=6 LLM_RETRY_WAIT=10`). Writes `eval/results_<model>.json` and `docs/EVAL_REPORT.md`. **Re-score saved runs offline** (no API calls): `python -m eval.rescore`. Gold validation without an LLM: `python -m eval.run_eval --validate-gold` (35/35).
- **Committed runs:** `eval/runs/` holds the three real runs (JSON with every generated SQL, plus the generated reports).

## Results (4 Dec 2026, gemini-3.5-flash-lite, free tier)
| Run | Schema text given to the model | Strict | Rounding-tolerant | Provider errors | Self-repairs used |
|---|---|---|---|---|---|
| 1 | original (written before any result) | **39/42 = 92.9%** | 39/42 = 92.9% | 0 | 0 |
| 2 | + unit notes (`gap_pct` is in percent; shares as 0-100) | 38/42 = 90.5% | 39/42 = 92.9% | 0 | 1 |
| 3 | same as run 2 (repeat) | 38/42 = 90.5% | 40/42 = 95.2% | 0 | 2 |

A single run of 42 questions has a wide uncertainty: for 39/42 the 95% Wilson interval is 81% to 97%, so differences of one or two questions between runs are noise. By category (runs 1/2/3): refusals and attacks 7/7 in every run; counts, prices and licence perfect in most runs; the misses sit in revenue (rate vs percent), reviews (month format) and supply (rounding).

## Failure analysis (every question that failed in any run)
| Question | Failed in | What the model did | Verdict | Action |
|---|---|---|---|---|
| q33 share priced more than 20% above the model | run 1 | used `gap_pct > 0.2` (assumed a fraction) -> 46.8 instead of 27.8 | **genuine error, cause: my schema text never stated that `gap_pct` is in percent** | added the unit to the schema; passes in runs 2 and 3 |
| q31 week with highest unavailable share | run 1 | right week, share as a fraction (0.87) instead of percent (87.07) | correct answer, format differs | fixed by the "return percentages on a 0-100 scale" rule |
| q26 calendar month with most reviews in 2025 | 1, 2, 3 | answered "July" / "2025-07" with 12,709 reviews instead of month number 7 | **correct answer, format differs** (the question does not specify a representation) | left as a strict failure on purpose; counted as correct in manual adjudication |
| q22 median est. occupancy rate, private rooms | 2, 3 | multiplied the rate by 100 | regression **caused by my new percent rule** (the question said "rate", not "percent") | not tuned away on the same questions (would overfit); next iteration would reword the rule |
| q19 entire-home share by district | 2, 3 | `ROUND(..., 1)` | correct up to rounding | accepted by the tolerant score |
| q24 share with zero reviews in 12 months | 3 | `ROUND(..., 1)` | correct up to rounding | accepted by the tolerant score |
| q05 priced mid-term listings | 2 | `price_eur IS NOT NULL` instead of `has_price` (outlier prices are NULL in `price_eur`) | defensible alternative reading of "priced"; slightly different count | strict failure; question wording is ambiguous |

**Reading the pattern:** every final answer passed the safety layer. In three cases the first attempt failed and the one-shot repair produced a correct query (q29 in runs 2 and 3, q23 in run 3). The model itself declined all 7 refusal questions with the "cannot be answered" message, so **the validator was never needed to block anything in these runs**: its protection is verified by the 36 attack-string tests above, not by this evaluation. The model's misses are mostly about *representation and ambiguity* (percent vs fraction, month name vs number, rounding, what "priced" means). That points to documenting units and conventions in the schema, and to evaluating with scorers that make the intended representation explicit.

## What these numbers do not show
- **The schema change was informed by failures on the same 42 questions** (development set = test set). Run 1 is the clean measurement; runs 2 and 3 show the effect of that fix on the set it was derived from, not a held-out score. The fact that run 2/3 are *not* better than run 1 shows how little single-run differences mean here.
- **One small free model.** Nothing is claimed about larger models or other providers; the harness works with any OpenAI-compatible or Anthropic endpoint.
- **A question set I wrote myself:** mostly one to three tables, single turn, English only. Real users ask messier things.
- **Temperature 0 is not deterministic:** six questions changed status between runs.
- **Self-repair** (one retry with the database error) fired three times across the runs (q29 twice, q23 once) and each repaired query was correct, but three cases are too few to measure its value.
- **The attack questions test the model's behaviour, not the validator:** the model refused all four itself. The validator is tested separately with 36 adversarial SQL strings that bypass the model.

## Safety layer verified without any model
| Check | Result |
|---|---|
| Gold SQL passes safety layer and returns rows | 35/35 |
| Adversarial SQL rejected before execution (`tests/test_text2sql.py`: DDL/DML, multi-statement, file reads, table functions, system catalogs, env/settings functions, malformed input) | 36/36 |
| Legitimate queries (CTE, joins, set operations, semicolons inside strings, `main.` prefix) accepted | 8/8 |
| Backstop: even if validation were bypassed, file access, COPY and `SET enable_external_access` fail on the locked connection | verified |
| Row limit and truncation flag; 1 s timeout interrupts a runaway query and the connection stays usable | verified |
| Engine with a scripted fake provider: fenced-SQL extraction, one self-repair after a SQL error, graceful handling of malicious output, provider outage, empty/oversized input | verified |
| Scoring function (order-free match, extra columns, order-sensitive match with ties, row-count mismatch) | verified |
| Provider client against a local fake server: retry on 429 then success, give up after max retries, no retry on 401, request pacing | verified |
| Harness end to end: a scripted perfect model scores 100%, a constant-answer model fails real questions | verified |

## Safety layer: failure cases found while building, and fixes
1. **Parsing by regex is unsafe** -> use DuckDB's own parser (`json_serialize_sql`): it refuses anything that is not a single SELECT and gives an AST, so table names are read from the parse tree, not from text.
2. **A file path can masquerade as a table** (`SELECT * FROM '/etc/passwd'`, replacement scans) -> every `BASE_TABLE` must be on the allow-list or be a CTE defined in the query; any `TABLE_FUNCTION` (`read_csv`, `glob`, `duckdb_tables()`) is rejected.
3. **Scalar functions can reach files or the environment** (`read_text`, `getenv`, `current_setting`) -> function deny-list by prefix.
4. **System catalogs leak structure** (`information_schema`, `pg_catalog`) -> schema-qualified tables other than `main` are rejected.
5. **Validators can have bugs** -> second layer: in-memory database loaded from parquet, then `enable_external_access=false` and `lock_configuration=true`.
6. **Runaway queries** -> the query is wrapped in `LIMIT n+1` (to flag truncation) and a timer interrupts the cursor after 8 s. A first version of the timeout test used a query DuckDB optimised away from its statistics; the test now uses a genuinely expensive cross join.
7. **Prompt injection** -> the question is passed as data; whatever the model returns must still pass the validator, so a successful injection can at most produce a harmless allowed SELECT. Data values are never sent back to the model (only the DB error message on the repair step).

## Lessons from running it for real
- A rate limit looks like a 0% score unless provider errors are reported separately; retries with backoff and pacing fixed it.
- Rows that tie in an ordered result must not be scored by position (this failed the harness's own test on another machine).
- Units and conventions belong in the schema text; a missing unit produced the only genuine reasoning error.
- Do not tune a prompt on the questions you evaluate on: an apparent improvement may be noise or may overfit.
