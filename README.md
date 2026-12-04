# BerlinStay Pricing Intelligence

[![CI](https://github.com/UDAY2003/berlinstay-pricing-intelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/UDAY2003/berlinstay-pricing-intelligence/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.13-blue) ![DuckDB](https://img.shields.io/badge/DuckDB-SQL-yellow) ![dbt](https://img.shields.io/badge/dbt-duckdb-orange) ![License](https://img.shields.io/badge/license-MIT-green) [![Live app](https://img.shields.io/badge/live%20app-Streamlit-ff4b4b)](https://uday2003-berlinstay-pricing-intelligenc-appstreamlit-app-r7kuvt.streamlit.app/)

> How should a host or small property manager in Berlin price a listing, what income is realistic, and how do seasonality and local rules change that?

An end-to-end analytics project on public [Inside Airbnb](http://insideairbnb.com/get-the-data/) data for Berlin (12,376 listings, 4.5M calendar rows, 709k reviews), built in three releases that each upgrade the last: **SQL/BI analytics -> dbt + pricing model + scenarios -> a Streamlit app with a safe text-to-SQL assistant.**

**Live app:** https://uday2003-berlinstay-pricing-intelligenc-appstreamlit-app-r7kuvt.streamlit.app/ ([deploy steps](docs/DEPLOY.md)) | **Case study:** [docs/CASE_STUDY.md](docs/CASE_STUDY.md) | **Memo for hosts:** [docs/MEMO_V2.md](docs/MEMO_V2.md)

| Market Explorer | Price Estimator |
|---|---|
| ![Market Explorer](docs/img/app_market_explorer.png) | ![Price Estimator](docs/img/app_price_estimator.png) |
| **Scenario Simulator** | **Ask the data (demo mode, no key needed)** |
| ![Scenario Simulator](docs/img/app_scenario_simulator.png) | ![Ask the data](docs/img/app_ask_the_data.png) |

## Quick start (no data download needed)
The app runs from a 2.3 MB committed sample and a saved model.
```bash
git clone https://github.com/UDAY2003/berlinstay-pricing-intelligence && cd berlinstay-pricing-intelligence
pip install -r app/requirements.txt
streamlit run app/streamlit_app.py
```
Windows PowerShell without activating a venv: `python -m venv venv; .\venv\Scripts\python.exe -m pip install -r app\requirements.txt; .\venv\Scripts\python.exe -m streamlit run app\streamlit_app.py`

## What is in it
| Release | Content |
|---|---|
| **V1 Market Analytics** | DuckDB star schema, 15 SQL files (CTEs, window functions), generated data-quality report, EDA notebook, Power BI build guide with DAX and expected values, memo |
| **V2 Pricing and Scenarios** | dbt-duckdb models (staging -> intermediate -> marts, 44 tests) reconciled against V1, LightGBM price model vs a median baseline, revenue what-if calculator, 90-night-cap scenario |
| **V3 AI Pricing Assistant** | Streamlit app (4 tabs), text-to-SQL with a layered safety design, 42-question evaluation harness, deploy guide |

## Key findings (estimates are marked)
- **Market:** only 52% of listings are priced short-stay listings (6,456); 34% have no price, 13.5% are mid-term (28+ nights). Hosts with 4+ listings: about 10% of hosts, 42% of listings, 47% of estimated revenue.
- **Prices:** median **181 EUR/night** for entire homes (middle half 135-256) and **91 EUR** for private rooms; Mitte highest (205), Reinickendorf lowest (115).
- **Income (estimate, gross):** median entire home **16.8k / 26.0k / 29.1k EUR per year** (low / base / high). The mean is about 31% above the median; the top 10% of listings earn about a third of revenue.
- **Seasonality (review proxy):** strongest September, July, June, October; weakest January-February. Review activity Jan-Aug 2026 is +15.4% vs 2025. The calendar has no prices, so price premiums cannot be measured.
- **Price model:** on hosts it never saw, **MAE 53.6 EUR vs 66.7 EUR** for the district x room-type median (95% CI of the difference -15.8 to -10.5). It is **not better** for private rooms or the 150-250 EUR band, and its 80% range covers 72% ([report](docs/PRICE_MODEL_REPORT.md)).
- **90-night cap (scenario, not legal advice):** if 20% of single-host entire homes were capped second homes, about 2.6% of estimated market revenue would be affected ([scenario](docs/REGULATION_SCENARIO.md)).
- **Assistant safety:** the LLM writes SQL but is never trusted: one SELECT validated by DuckDB's parser, table allow-list, locked in-memory database with no file access, 200-row limit, 8 s timeout; 36 of 36 attack strings blocked in tests. Measured on 42 questions with a small free model: about **91-93% strict execution accuracy** (3 runs), refusals 7/7 ([docs/EVAL.md](docs/EVAL.md)).

## Results gallery
**Market (V1)**

| | |
|---|---|
| ![Price map](docs/img/05_price_map.png)<br>**Where prices are high:** median nightly price by neighbourhood; the centre (Mitte, Prenzlauer Berg) is dearest, areas with under 20 listings are greyed out. | ![Price by district](docs/img/04_price_by_district.png)<br>**Entire homes by district:** Mitte 205 EUR down to Reinickendorf 115 EUR; sample sizes shown. |
| ![Seasonality](docs/img/06_seasonality.png)<br>**Seasonality (review proxy):** September, July, June, October strongest; January weakest (index 0.63). The 2020 dip is COVID-19. | ![Revenue](docs/img/08_revenue.png)<br>**Estimated income is skewed:** median 19.6k vs mean 25.7k EUR/year; the top 10% of listings earn about a third of revenue. Low/base/high = model uncertainty. |
| ![Forward calendar](docs/img/07_forward_availability.png)<br>**Forward calendar:** share of nights booked or blocked by week, with event labels. Mixes seasonality with booking lead time, so read it as directional. | ![Demand growth](docs/img/09_demand_growth.png)<br>**Demand growth Jan-Aug 2026 vs 2025:** 10 of 12 districts grew (de-duplicated reviews); small districts have small bases. |

**Pricing model and scenario (V2)**

| | |
|---|---|
| ![SHAP](docs/img/10_shap_importance.png)<br>**What drives the predicted price:** room type, bedrooms, neighbourhood and guest capacity (mean absolute SHAP on log price). | ![Model error](docs/img/11_model_error_segments.png)<br>**Where the model helps and where it does not:** MAPE by capacity and price band, baseline vs LightGBM, on hosts the model never saw. |
| ![Cap scenario](docs/img/12_cap_scenario.png)<br>**90-night-cap scenario:** share of estimated market revenue affected vs the assumed share of capped second homes (about 2.6% at 20%). A scenario, not a forecast. | ![Correlations](docs/img/03_correlations.png)<br>**What correlates with price:** guest capacity (0.61), bedrooms (0.51), beds (0.49); review scores barely (0.06). |

**Data model, lineage and tests**
- dbt lineage diagram (generated from the real manifest, renders on GitHub): [docs/DBT_LINEAGE.md](docs/DBT_LINEAGE.md); table grain and keys: [docs/DATA_MODEL.md](docs/DATA_MODEL.md); V1 vs dbt reconciliation: [docs/V1_V2_RECONCILIATION.md](docs/V1_V2_RECONCILIATION.md).
- Committed result tables: [reports/](reports/README.md) (all 11 SQL answers, model metrics, scenario tables). Executed EDA notebook: [notebooks/01_eda.ipynb](notebooks/01_eda.ipynb).
- **Power BI:** an 8-page dashboard as a version-controlled Power BI Project ([`powerbi/BerlinStay.pbip`](powerbi/BerlinStay.pbip), PDF: [`powerbi/BerlinStay_Dashboard.pdf`](powerbi/BerlinStay_Dashboard.pdf)); build guide: [docs/POWERBI_GUIDE.md](docs/POWERBI_GUIDE.md); DAX verification: [docs/POWERBI_VERIFICATION.md](docs/POWERBI_VERIFICATION.md).

### Power BI dashboard (executed in Power BI Desktop; 29 of 29 measure values verified)
| | |
|---|---|
| ![Market overview](docs/img/pbi_01_market.png)<br>**Market overview:** 6,456 benchmark listings, median 150.16 EUR, supply and price by district. | ![Price explorer](docs/img/pbi_02_price.png)<br>**Price explorer:** median by district x room type, P25-P75 spread, guest capacity. |
| ![Occupancy and revenue](docs/img/pbi_03_revenue.png)<br>**Occupancy and revenue (estimates):** low / base / high scenarios, price vs nights. | ![Seasonality and events](docs/img/pbi_04_season.png)<br>**Seasonality and events:** review-based index, forward calendar, event uplifts. |
| ![Supply and hosts](docs/img/pbi_05_hosts.png)<br>**Supply and hosts:** share of listings vs revenue by host size, review growth. | ![Pricing gaps](docs/img/pbi_06_gaps.png)<br>**Pricing gaps (V2):** asking price vs model prediction, 27.8% above / 27.7% below. |
| ![Scenario](docs/img/pbi_07_scenario.png)<br>**Scenario (V2):** 90-night cap, 4.26 EUR m at an assumed 20% share (base, no re-booking). | ![About](docs/img/pbi_08_about.png)<br>**About:** definitions, estimates, known limits. |

## Architecture
```mermaid
flowchart LR
  A[Inside Airbnb files<br/>data/raw, git-ignored] --> B[(DuckDB)]
  B --> C[raw -> stg -> mart<br/>star schema]
  C --> D[SQL analysis pack<br/>V1: sql/ , V2: dbt]
  C --> E[Exports -> Power BI]
  C --> F[Price model, calculator,<br/>cap scenario]
  C --> G[app/data parquet sample]
  F --> H[Streamlit app]
  G --> H
  H --> I[Ask the data:<br/>LLM -> parser check -> allow-list -> locked DB]
```

## Reproduce everything
```bash
python -m venv venv && source venv/Scripts/activate      # Git Bash; Python 3.13 used here
pip install -r requirements.txt
# put the 5 Inside Airbnb files (scrape 2026-09-19) in data/raw/ :
#   listings.csv.gz, calendar.csv.gz, reviews.csv.gz, neighbourhoods.csv, neighbourhoods.geojson
#   https://data.insideairbnb.com/germany/be/berlin/2026-09-19/data/listings.csv.gz  (same folder: calendar, reviews;
#   .../visualisations/neighbourhoods.csv and .geojson)
bash scripts/check.sh                 # rebuild V1+dbt+model+scenario+app data, Power BI reference values, tests (PowerShell: .\scripts\check.ps1)
```
Or step by step: `python -m src.run_pipeline` (V1, about 25 s), `python -m src.run_v2` (everything incl. dbt and model), `python -m src.build_app_data`, `python -m pytest -q tests` (136 tests; the ones needing the database skip when it is absent, as in CI).

Power BI project: `python scripts/set_powerbi_data_folder.py`, then open `powerbi/BerlinStay.pbip` and click Refresh now (details: [docs/POWERBI_VERIFICATION.md](docs/POWERBI_VERIFICATION.md)).

dbt docs and lineage: `cd dbt_project && dbt docs generate --profiles-dir . && dbt docs serve --profiles-dir .`

## Verification status
| Item | Status |
|---|---|
| Automated tests | 136 pass locally; CI runs the ones that need no database and passed on GitHub |
| dbt | 73 nodes pass (29 models/seeds, 44 tests); 19 of 19 tables reconcile with V1 |
| Power BI | **DAX executed in Power BI Desktop 2.160 on 2026-12-04: 29 of 29 compared values match** an independent pandas calculation, for two slicer scenarios, including year-over-year and rolling-12-month measures ([record](docs/POWERBI_VERIFICATION.md), [expected values](docs/POWERBI_EXPECTED_VALUES.md)). Real execution also exposed 6 issues (wrong auto-detected relationships, a misleading scenario default, a slicer that does not reach one table, ...) that are fixed and documented |
| LLM assistant accuracy | **Measured (4 Dec 2026), 3 runs with a free-tier Gemini 3.5 Flash-Lite: strict 92.9% / 90.5% / 90.5%** (39, 38, 38 of 42), 92.9% / 92.9% / 95.2% if rounding-only differences are accepted; 35 of 42 questions passed in all runs; all 7 refusal/attack questions refused. One genuine error (missing unit in my prompt); the rest are format or ambiguity differences. Caveats: small free model, my own 42 questions, prompt fix informed by the same questions, 95% interval for one run roughly 81-97%. Full analysis: [docs/EVAL.md](docs/EVAL.md), runs in `eval/runs/` |
| Event dates (cap/event analysis) | checked against official sources on 2026-11-23 |
| Live deployment | deployed on Streamlit Community Cloud; all four tabs checked on the live URL (same model output as local: 160 EUR, range 110-222, baseline 178) |

## Repo map
| Path | What |
|---|---|
| `sql/`, `src/` | V1 SQL build and analysis, loader, pipeline, data-quality report, exports |
| `dbt_project/` | V2 dbt-duckdb models, seeds, tests |
| `src/features.py`, `src/price_model.py`, `models/` | features, model training, saved model |
| `src/revenue_calculator.py`, `src/scenario_cap.py` | what-if tool, cap scenario |
| `app/`, `src/text2sql/`, `src/predict.py` | Streamlit app, safe text-to-SQL, single-listing prediction |
| `eval/` | 42-question evaluation set and scoring script |
| `tests/` | pytest suite (data model, model, safety, app smoke test, Power BI) |
| `notebooks/01_eda.ipynb`, `powerbi/` | EDA with takeaways; CSVs for Power BI |
| `docs/` | data model, quality report, memos, case study, model report, scenario, Power BI guide and expected values, evaluation, deploy, CV bullets, learning notes |
| `scripts/`, `.github/workflows/ci.yml` | one-command check, CI |

## Honest limits
Occupancy and revenue are **estimates** (review-rate model, reconciled to Inside Airbnb's own estimate). The calendar cannot separate booked from blocked nights and has **no prices** in this release. Locations are anonymised (~150 m); one snapshot (19 Sep 2026); results are aggregated and no host is identified. Nothing here is legal, tax or investment advice; regulatory points must be verified with official sources.

## License and data credit
Code and documentation: MIT ([LICENSE](LICENSE)). Data: [Inside Airbnb](http://insideairbnb.com/get-the-data/), Berlin, scraped 19 Sep 2026, **CC BY 4.0** - keep the attribution when reusing. Not affiliated with or endorsed by Inside Airbnb or Airbnb.
