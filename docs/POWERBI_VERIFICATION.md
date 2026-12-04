# Power BI verification record

**Result: the DAX was executed in Power BI Desktop and 29 of 29 compared values match an independent pandas calculation.**

| | |
|---|---|
| Tool | Power BI Desktop 2.160.1151.0 (Microsoft Store), Windows 11 |
| Date | 4 Dec 2026 |
| Model | the 30 measures of [POWERBI_GUIDE.md](POWERBI_GUIDE.md), unchanged, loaded from [`powerbi/model_scripts/measures.tmdl`](../powerbi/model_scripts/measures.tmdl) (generated from the guide's DAX blocks, not retyped) |
| Relationships | the 8 relationships of the guide, loaded from [`powerbi/model_scripts/relationships.tmdl`](../powerbi/model_scripts/relationships.tmdl) |
| Method | one DAX query ([`verify_measures.dax`](../powerbi/model_scripts/verify_measures.dax)) evaluates every measure for **scenario A** (no slicers) and **scenario B** (`room_type = Entire home/apt`, `district = Mitte`), including the time-intelligence measures for July 2026 (year-over-year and rolling 12 months) and the scenario table |
| Evidence | the result grid was copied out of Power BI ([`verification_results_from_powerbi.tsv`](../powerbi/model_scripts/verification_results_from_powerbi.tsv)) and compared by `tests/test_powerbi_project.py::test_verification_results_file_matches_reference_values` with the reference values of [POWERBI_EXPECTED_VALUES.md](POWERBI_EXPECTED_VALUES.md); tolerance 1e-6 relative |

Examples (Power BI = reference): Benchmark Listings 6,456 / 1,096; Median Price 150.16 / 205; Total Est. Revenue 166.018 / 38.645 EUR m; Reviews YoY (Jul 2026) 16.37% / 13.46%; Reviews Rolling 12M 137,189 / 25,831; Share Priced Above Model 27.80% / 29.47%; Model MAE 54.84 / 67.92 EUR; Scenario lost revenue at 20% (base, no re-booking) 4.26 EUR m.

Not part of the 29 numerically compared values: `Listings Share %` (it is per host type; the bar chart on page 5 shows 39 / 19 / 25 / 17 %, consistent with the expected table) and the 15 helper measures that only aggregate pre-computed analysis tables for charting. Those were checked by reading the rendered pages against the CSVs (seasonal index Jan 0.63 to Sep 1.25, event uplifts, scenario card, pricing-gap cards).

## What running it for real uncovered
1. **Power BI's auto-detect relationships are wrong for this model.** It created about 20 relationships, including analysis tables joined to dimensions and inactive duplicates. They were deleted and replaced with the 8 intended ones (`relationships.tmdl`). Do not use Autodetect.
2. **The scenario page was misleading until fixed.** With no slicer selected, a plain SUM added up six occupancy / re-booking combinations (16.59 EUR m instead of 4.26) and the line chart averaged over re-booking settings. Fixed with explicit measures (`Lost Revenue 20pct Base No Rebooking EUR m`, and `Scenario % of Market Revenue`, which defaults to 0.0 re-booking unless the slicer says otherwise).
3. **Slicers on `dim_listing[room_type]` do not filter `fact_availability_week`** (it has no relationship to `dim_listing`; it carries its own `room_type` column). For availability visuals use `fact_availability_week[room_type]` as the slicer field (this is what scenario B used).
4. **Power BI adds hidden "auto date/time" helper tables and relationships** (`LocalDateTable_*`). They are harmless; they can be switched off in Options > Current File > Data Load.
5. **Absolute file paths.** Power BI stores the CSV folder path inside the model. The project reads it from one parameter, `DataFolder`; run `python scripts/set_powerbi_data_folder.py` after cloning (or Home > Transform data > Edit parameters).
6. **TMDL view** shows "Cannot find name '[Benchmark Listings]'" problems for measures that reference each other inside the same script. They disappear once the script is applied.

## Open it yourself
1. `python scripts/set_powerbi_data_folder.py` (sets `DataFolder` to this clone's `powerbi/` folder; close Power BI first).
2. Open `powerbi/BerlinStay.pbip`. Click **Refresh now** on the yellow banner (twice if two banners appear; the data is not stored in the project).
3. Optional re-verification: open **DAX query view**, paste `model_scripts/verify_measures.dax`, Run, compare with `docs/POWERBI_EXPECTED_VALUES.md`.
4. Regenerate the report pages from code: `python scripts/build_powerbi_report.py` with Power BI closed.

Pages (all 8): Market overview, Price explorer, Occupancy and revenue (estimates), Seasonality and events, Supply and hosts, Pricing gaps (V2), Scenario (V2), About. PDF export: [`powerbi/BerlinStay_Dashboard.pdf`](../powerbi/BerlinStay_Dashboard.pdf); page images are in the README gallery (`docs/img/pbi_*.png`).
