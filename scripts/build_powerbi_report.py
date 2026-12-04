"""Generate the BerlinStay Power BI report (PBIR format) from code.

Run with Power BI Desktop CLOSED:   python scripts/build_powerbi_report.py
Then open powerbi/BerlinStay.pbip.

What it does (idempotent):
  1. semantic model: adds helper measures for the analysis tables, a month sort order, and a DataFolder parameter
     (so the project is not tied to one computer's path; edit the parameter after cloning)
  2. report: writes 8 pages (Market overview, Price explorer, Occupancy and revenue, Seasonality and events,
     Supply and hosts, Pricing gaps, Scenarios, About) with their visuals, titles and notes

The 30 core measures come from docs/POWERBI_GUIDE.md (powerbi/measures.tmdl) and were verified in Power BI Desktop against
docs/POWERBI_EXPECTED_VALUES.md. Helper measures below only aggregate pre-computed analysis tables for charting.
"""
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PBI = ROOT / "powerbi"
MODEL = PBI / "BerlinStay.SemanticModel" / "definition"
REPORT = PBI / "BerlinStay.Report" / "definition"
V = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.0.0/schema.json"
PAGE_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.1.0/schema.json"
PAGES_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.1.0/schema.json"

ACCENT, INK, GREY, BG = "#2a6f97", "#1f2933", "#6b7280", "#F3F6F9"

# --------------------------------------------------------------------------------------------- 1. semantic model
HELPERS = [  # name, DAX, format
    ("Seasonal Index", "AVERAGE ( analysis_seasonal_index[seasonal_index] )", "0.00"),
    ("Series Reviews", "SUM ( analysis_monthly_review_series[reviews] )", "#,0"),
    ("Series Rolling 12M Avg", "AVERAGE ( analysis_monthly_review_series[rolling_12m] )", "#,0"),
    ("Forward Unavailable % (full weeks)", "CALCULATE ( AVERAGE ( analysis_forward_availability_weekly[unavailable_pct] ), analysis_forward_availability_weekly[listing_days] > 20000 )", "0.0"),
    ("Event Unavailable %", "AVERAGE ( analysis_forward_availability_events[event_unavailable_pct] )", "0.0"),
    ("Same-Month Other Days %", "AVERAGE ( analysis_forward_availability_events[other_days_same_months_pct] )", "0.0"),
    ("Event Uplift pp", "AVERAGE ( analysis_forward_availability_events[uplift_pp] )", "+0.0;-0.0;0.0"),
    ("Review Growth YTD 2026 %", "CALCULATE ( AVERAGE ( analysis_review_demand_trends[yoy_pct] ), analysis_review_demand_trends[year_ytd_aug] = 2026 )", "0.0"),
    ("Avg Predicted Price", "AVERAGE ( fact_price_gap[pred_price_model] )", "#,0.0"),
    ("Avg Asking Price", "AVERAGE ( fact_price_gap[price_eur] )", "#,0.0"),
    # without a displacement selection the chart defaults to 0 (lost nights vanish); a slicer choice overrides it
    ("Scenario % of Market Revenue", "VAR d = SELECTEDVALUE ( scenario_cap_sensitivity[displacement], 0 ) RETURN CALCULATE ( AVERAGE ( scenario_cap_sensitivity[pct_of_market_revenue] ), scenario_cap_sensitivity[displacement] = d )", "0.0"),
    ("Lost Revenue 20pct Base No Rebooking EUR m", "CALCULATE ( DIVIDE ( SUM ( scenario_cap_sensitivity[net_lost_revenue] ), 1000000 ), scenario_cap_sensitivity[share_second_homes] = 0.2, scenario_cap_sensitivity[occupancy_scenario] = \"base\", scenario_cap_sensitivity[displacement] = 0 )", "#,0.00"),
    ("Cap Pool Listings", "SUM ( scenario_cap_by_district_base_20pct[pool_listings] )", "#,0"),
    ("Cap Pool Over Cap %", "AVERAGE ( scenario_cap_by_district_base_20pct[pool_over_cap_pct] )", "0"),
    ("Cap Lost Revenue EUR m", "DIVIDE ( SUM ( scenario_cap_by_district_base_20pct[lost_revenue] ), 1000000 )", "#,0.00"),
]


REMOVE = ["Scenario Lost Revenue @20% EUR m"]          # superseded helper measures


def _block(name):
    return re.compile(r"\tmeasure '" + re.escape(name) + r"' = .*?(?=\r?\n\t(?:measure|column|partition|annotation)\b|\Z)", re.S)


def edit_model():
    f = MODEL / "tables" / "_Measures.tmdl"
    t = f.read_text(encoding="utf-8").replace("\r\n", "\n")
    for name in REMOVE:
        t = _block(name).sub("", t)
    add = ""
    for name, dax, fmt in HELPERS:
        new = f"\tmeasure '{name}' = {dax}\n\t\tformatString: {fmt}"
        if f"measure '{name}'" in t:
            t = _block(name).sub(lambda m: new, t, count=1)            # upsert: keep the definition in sync with this script
        else:
            add += "\n" + new + "\n"
    t = re.sub(r"\n{3,}", "\n\n", t)
    f.write_text((t.rstrip() + "\n" + add).replace("\n", "\r\n"), encoding="utf-8", newline="")
    # month names sorted by month number
    f = MODEL / "tables" / "analysis_seasonal_index.tmdl"
    t = f.read_text(encoding="utf-8")
    if "sortByColumn" not in t:
        t = re.sub(r"(\tcolumn month_name\r?\n\t\tdataType: string\r?\n)", r"\1\t\tsortByColumn: month\r\n", t, count=1)
        f.write_text(t, encoding="utf-8", newline="")
    # DataFolder parameter: replace absolute CSV paths by DataFolder & "file.csv"
    folder = None
    for tf in (MODEL / "tables").glob("*.tmdl"):
        t = tf.read_text(encoding="utf-8")
        m = re.search(r'File\.Contents\("([^"]*\\)([^"\\]+\.csv)"\)', t)
        if m:
            folder = folder or m.group(1)
            t = re.sub(r'File\.Contents\("[^"]*\\([^"\\]+\.csv)"\)', r'File.Contents(DataFolder & "\1")', t)
            tf.write_text(t, encoding="utf-8", newline="")
    ex = MODEL / "expressions.tmdl"
    if folder and not ex.exists():
        ex.write_text('expression DataFolder = "' + folder + '" meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]\r\n'
                      '\tlineageTag: 6f1c2a7e-3b54-4d0a-9c3e-2f6a8d1b7c40\r\n\r\n\tannotation PBI_ResultType = Text\r\n', encoding="utf-8", newline="")
        mt = (MODEL / "model.tmdl").read_text(encoding="utf-8")
        if "ref expression DataFolder" not in mt:
            (MODEL / "model.tmdl").write_text(mt.rstrip() + "\r\nref expression DataFolder\r\n", encoding="utf-8", newline="")


# --------------------------------------------------------------------------------------------- 2. report helpers
def lit(v):
    return {"expr": {"Literal": {"Value": v}}}


def col(entity, prop):
    return {"Column": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def meas(prop, entity="_Measures"):
    return {"Measure": {"Expression": {"SourceRef": {"Entity": entity}}, "Property": prop}}


def proj(field):
    d = field.get("Column") or field.get("Measure")
    ent, prop = d["Expression"]["SourceRef"]["Entity"], d["Property"]
    return {"field": field, "queryRef": f"{ent}.{prop}", "nativeQueryRef": prop}


class Page:
    def __init__(self, key, title, subtitle):
        self.key, self.title, self.visuals, self.z = key, title, [], 0
        self.header(title, subtitle)

    def add(self, vtype, x, y, w, h, roles=None, title=None, sort=None, objects=None, white=True, extra_container=None):
        n = f"v{len(self.visuals) + 1:02d}"
        visual = {"visualType": vtype, "drillFilterOtherVisuals": True}
        if roles:
            visual["query"] = {"queryState": {r: {"projections": [proj(f) for f in fs]} for r, fs in roles.items()}}
            if sort:
                visual["query"]["sortDefinition"] = {"sort": [{"field": sort[0], "direction": sort[1]}], "isDefaultSort": False}
        if objects:
            visual["objects"] = objects
        vco = {}
        if title:
            vco["title"] = [{"properties": {"show": lit("true"), "text": lit("'" + title.replace("'", "''") + "'"), "fontSize": lit("14D"), "bold": lit("true")}}]
        vco["subTitle"] = [{"properties": {"show": lit("false")}}]
        if white:
            vco["background"] = [{"properties": {"show": lit("true"), "color": {"solid": {"color": lit("'#FFFFFF'")}}, "transparency": lit("0D")}}]
        if extra_container:
            vco.update(extra_container)
        if vco:
            visual["visualContainerObjects"] = vco
        self.visuals.append({"$schema": V, "name": n, "position": {"x": x, "y": y, "z": self.z, "height": h, "width": w, "tabOrder": self.z}, "visual": visual})
        self.z += 1

    def text(self, x, y, w, h, paragraphs, white=False):
        paras = [{"textRuns": [{"value": t, "textStyle": s}]} for t, s in paragraphs]
        self.add("textbox", x, y, w, h, objects={"general": [{"properties": {"paragraphs": paras}}]}, white=white)

    def header(self, title, subtitle):
        self.text(40, 20, 1840, 62, [(title, {"fontSize": "28pt", "fontWeight": "bold", "color": INK})])
        self.text(40, 82, 1840, 40, [(subtitle, {"fontSize": "14pt", "color": GREY})])
        self.text(40, 1030, 1840, 40, [("Data: Inside Airbnb (insideairbnb.com), Berlin, scraped 19 Sep 2026, CC BY 4.0. Occupancy and revenue are ESTIMATES from a review-based model. "
                                       "Benchmark = priced short-stay listings, 10-1,000 EUR. Not legal, tax or investment advice.", {"fontSize": "11pt", "color": GREY})])

    def slicer(self, y, entity, prop, title):
        self.add("slicer", 40, y, 270, 108, roles={"Values": [col(entity, prop)]}, title=title,
                 objects={"data": [{"properties": {"mode": lit("'Dropdown'")}}]})

    def card(self, x, y, w, h, measure, label=None):
        self.add("card", x, y, w, h, roles={"Values": [meas(measure)]}, title=label or measure,
                 objects={"labels": [{"properties": {"labelDisplayUnits": lit("1D"), "fontSize": lit("32D")}}],
                          "categoryLabels": [{"properties": {"show": lit("false")}}]})

    def labels(self):
        return {"labels": [{"properties": {"show": lit("true"), "labelDisplayUnits": lit("1D"), "fontSize": lit("11D")}}]}

    @staticmethod
    def no_totals():
        return {"total": [{"properties": {"totals": lit("false")}}]}


def write_report(pages):
    pdir = REPORT / "pages"
    if pdir.exists():
        shutil.rmtree(pdir)
    for p in pages:
        d = pdir / p.key
        (d / "visuals").mkdir(parents=True)
        (d / "page.json").write_text(json.dumps({
            "$schema": PAGE_SCHEMA, "name": p.key, "displayName": p.title, "displayOption": "FitToPage", "height": 1080, "width": 1920,
            "objects": {"background": [{"properties": {"color": {"solid": {"color": lit(f"'{BG}'")}}, "transparency": lit("0D")}}]}}, indent=2), encoding="utf-8")
        for v in p.visuals:
            vd = d / "visuals" / v["name"]
            vd.mkdir()
            (vd / "visual.json").write_text(json.dumps(v, indent=2), encoding="utf-8")
    (pdir / "pages.json").write_text(json.dumps({"$schema": PAGES_SCHEMA, "pageOrder": [p.key for p in pages], "activePageName": pages[0].key}, indent=2), encoding="utf-8")


def build_pages():
    D, N, H = "dim_listing", "dim_neighbourhood", "dim_host_type"
    pages = []

    # ---- 1 Market overview
    p = Page("market", "Market overview", "Benchmark listings: priced, short-stay (under 28 nights), 10-1,000 EUR per night. 6,456 of 12,376 scraped listings.")
    p.slicer(150, D, "room_type", "Room type"); p.slicer(270, N, "district", "District"); p.slicer(390, D, "capacity_band", "Guest capacity")
    for i, (m, lab) in enumerate([("Benchmark Listings", None), ("Benchmark Share %", "Share of all listings"), ("Median Price", "Median price per night (EUR)"), ("Median Est. Revenue (Base)", "Median est. revenue per year (EUR, estimate)")]):
        p.card(330 + i * 390, 150, 360, 130, m, lab)
    p.add("clusteredBarChart", 330, 300, 760, 400, {"Category": [col(N, "district")], "Y": [meas("Benchmark Listings")]}, "Supply: benchmark listings by district",
          sort=(meas("Benchmark Listings"), "Descending"), objects=p.labels())
    p.add("clusteredBarChart", 1110, 300, 750, 400, {"Category": [col(N, "district")], "Y": [meas("Median Price")]}, "Median nightly price by district (EUR)",
          sort=(meas("Median Price"), "Descending"), objects=p.labels())
    p.add("donutChart", 330, 720, 500, 290, {"Category": [col(D, "listing_segment")], "Y": [meas("All Listings")]}, "What the 12,376 scraped listings are")
    p.add("clusteredColumnChart", 850, 720, 520, 290, {"Category": [col(D, "capacity_band")], "Y": [meas("Median Price")]}, "Median price by guest capacity (EUR)", objects=p.labels())
    p.text(1390, 720, 470, 290, [("Reading this page", {"fontSize": "18pt", "fontWeight": "bold", "color": INK}),
                                 ("Only 52% of scraped listings are priced short-stay listings; 34% have no price and 13.5% are mid-term (28+ nights).", {"fontSize": "14pt", "color": INK}),
                                 ("Central districts are dearest and hold most of the supply (Mitte and Friedrichshain-Kreuzberg: 43% of priced listings).", {"fontSize": "14pt", "color": INK}),
                                 ("Use the median, not the mean: prices are skewed by a few luxury listings.", {"fontSize": "14pt", "color": INK})], white=True)
    pages.append(p)

    # ---- 2 Price explorer
    p = Page("price", "Price explorer", "Where prices sit by district, room type and guest capacity. Middle half = 25th to 75th percentile.")
    p.slicer(150, D, "room_type", "Room type"); p.slicer(270, N, "district", "District"); p.slicer(390, D, "capacity_band", "Guest capacity")
    p.add("pivotTable", 330, 150, 760, 500, {"Rows": [col(N, "district")], "Columns": [col(D, "room_type")], "Values": [meas("Median Price")]}, "Median price (EUR) by district and room type")
    p.add("clusteredBarChart", 1110, 150, 750, 500, {"Category": [col(N, "district")], "Y": [meas("Price P25"), meas("Median Price"), meas("Price P75")]}, "Price spread by district: P25, median, P75 (EUR)",
          sort=(meas("Median Price"), "Descending"))
    p.add("clusteredColumnChart", 330, 670, 760, 340, {"Category": [col(D, "capacity_band")], "Y": [meas("Price P25"), meas("Median Price"), meas("Price P75")]}, "Price spread by guest capacity (EUR)")
    p.card(1110, 670, 360, 160, "Median Price", "Median price (current filter)")
    p.card(1500, 670, 360, 160, "Price Index vs City", "Price index vs city median (1.00 = city)")
    p.text(1110, 850, 750, 160, [("How to use it", {"fontSize": "18pt", "fontWeight": "bold", "color": INK}),
                                 ("Start from the median of your segment (district x room type x capacity), then move within the P25-P75 band for quality and reviews. Guest capacity is the strongest price driver; review scores barely matter.", {"fontSize": "14pt", "color": INK})], white=True)
    pages.append(p)

    # ---- 3 Occupancy and revenue
    p = Page("revenue", "Occupancy and revenue (estimates)", "nights = min(255, reviews in last 12 months / review rate x max(min stay, avg stay)); revenue = nights x price. Gross, before fees, taxes and costs.")
    p.slicer(150, D, "room_type", "Room type"); p.slicer(270, N, "district", "District"); p.slicer(390, D, "capacity_band", "Guest capacity")
    p.card(330, 150, 500, 130, "Avg Est. Occupancy %", "Avg est. occupancy (listings with reviews)")
    p.card(850, 150, 500, 130, "Zero-Review Share %", "Listings with no review in 12 months (counted as 0 nights)")
    p.card(1370, 150, 490, 130, "Total Est. Revenue (EUR m)", "Total est. revenue (EUR m)")
    p.add("clusteredColumnChart", 330, 300, 760, 380, {"Category": [col(D, "room_type")], "Y": [meas("Median Est. Revenue (Low)"), meas("Median Est. Revenue (Base)"), meas("Median Est. Revenue (High)")]},
          "Median est. annual revenue by room type: low / base / high scenario (EUR)")
    p.add("scatterChart", 1110, 300, 750, 380, {"Category": [col(N, "district")], "X": [meas("Median Price")], "Y": [meas("Median Est. Nights")], "Size": [meas("Benchmark Listings")]},
          "Price vs estimated nights per year, by district (bubble = listings)")
    p.add("clusteredBarChart", 330, 700, 760, 310, {"Category": [col(N, "district")], "Y": [meas("Median Est. Revenue (Base)")]}, "Median est. revenue by district, base scenario (EUR)",
          sort=(meas("Median Est. Revenue (Base)"), "Descending"), objects=p.labels())
    p.text(1110, 700, 750, 310, [("Limits of the estimate", {"fontSize": "18pt", "fontWeight": "bold", "color": INK}),
                                 ("Reviews are a lower bound of stays; the review rate and average stay are assumptions (low/base/high bracket them).", {"fontSize": "14pt", "color": INK}),
                                 ("Estimated nights are capped at 255, so very busy listings look alike.", {"fontSize": "14pt", "color": INK}),
                                 ("Today's price is applied to the past 12 months; the calendar cannot separate booked from blocked nights.", {"fontSize": "14pt", "color": INK}),
                                 ("Plan on the median, budget with the low case.", {"fontSize": "14pt", "fontWeight": "bold", "color": INK})], white=True)
    pages.append(p)

    # ---- 4 Seasonality and events
    p = Page("season", "Seasonality and events", "Demand proxy from review dates (reviews follow stays by about a month). The calendar has no prices, so price premiums cannot be measured.")
    p.add("clusteredColumnChart", 40, 150, 900, 420, {"Category": [col("analysis_seasonal_index", "month_name")], "Y": [meas("Seasonal Index")]}, "Seasonal index of reviews, 2023-2025 (1.00 = average month)", objects=p.labels())
    p.add("lineChart", 960, 150, 900, 420, {"Category": [col("analysis_monthly_review_series", "month_start")], "Y": [meas("Series Reviews"), meas("Series Rolling 12M Avg")]}, "Reviews per month and 12-month average (dip = COVID-19)")
    p.add("lineChart", 40, 590, 900, 420, {"Category": [col("analysis_forward_availability_weekly", "week_start")], "Y": [meas("Forward Unavailable % (full weeks)")]},
          "Next 12 months: % of nights booked OR blocked, by week")
    p.add("tableEx", 960, 590, 900, 330, {"Values": [col("analysis_forward_availability_events", "event_name"), meas("Event Unavailable %"), meas("Same-Month Other Days %"), meas("Event Uplift pp")]},
          "Event windows vs other days of the same months (percentage points)", objects=p.no_totals())
    p.text(960, 935, 900, 75, [("Read with care: unavailable = booked or host-blocked; near dates are naturally fuller than far dates. Event dates were checked against official sources; uplifts are directional, not price premiums.", {"fontSize": "13pt", "color": INK})], white=True)
    pages.append(p)

    # ---- 5 Supply and hosts
    p = Page("hosts", "Supply and hosts", "Who supplies the market and how they compare. Host size comes from the number of listings per host; no host is identified.")
    p.add("clusteredBarChart", 40, 150, 900, 420, {"Category": [col(H, "host_type")], "Y": [meas("Listings Share %"), meas("Revenue Share %")]}, "Share of listings vs share of estimated revenue, by host size")
    p.add("clusteredBarChart", 960, 150, 900, 420, {"Category": [col(H, "host_type")], "Y": [meas("Registration-Number Share %")]},
          "Licence field looks like a registration number (descriptive, not a compliance check)", objects=p.labels())
    p.add("clusteredBarChart", 40, 590, 900, 420, {"Category": [col("analysis_review_demand_trends", "district")], "Y": [meas("Review Growth YTD 2026 %")]},
          "Review growth Jan-Aug 2026 vs 2025 (%, de-duplicated reviews)", sort=(meas("Review Growth YTD 2026 %"), "Descending"), objects=p.labels())
    p.add("clusteredColumnChart", 960, 590, 900, 420, {"Category": [col(H, "host_type")], "Y": [meas("Median Est. Revenue (Base)")]}, "Median est. revenue per listing by host size (EUR)", objects=p.labels())
    pages.append(p)

    # ---- 6 Pricing gaps
    p = Page("gaps", "Pricing gaps: asking price vs model (V2)", "Gap = asking price minus the model's out-of-fold prediction for comparable listings. A gap is a shortlist for review, not proof of a wrong price.")
    for i, m in enumerate(["Median Gap %", "Share Priced Above Model %", "Share Priced Below Model %", "Model MAE EUR", "Baseline MAE EUR"]):
        p.card(40 + i * 368, 150, 350, 130, m)
    p.add("scatterChart", 40, 300, 900, 560, {"Category": [col("fact_price_gap", "listing_id")], "X": [meas("Avg Predicted Price")], "Y": [meas("Avg Asking Price")]},
          "Asking price vs model prediction, one dot per listing (EUR)")
    p.add("clusteredBarChart", 960, 300, 900, 330, {"Category": [col(N, "district")], "Y": [meas("Median Gap %")]}, "Median gap by district (%)", objects=p.labels())
    p.add("clusteredColumnChart", 960, 650, 900, 360, {"Category": [col(D, "capacity_band")], "Y": [meas("Share Priced Above Model %"), meas("Share Priced Below Model %")]}, "Share priced more than 20% above / below the model, by capacity")
    p.text(40, 880, 900, 130, [("The model never saw the host of the listing it predicts (grouped cross-validation). It cannot see photos, quality or exact micro-location. Held-out MAE 53.6 EUR vs 66.7 EUR for the district x room-type median; not better for private rooms or the 150-250 EUR band.", {"fontSize": "13pt", "color": INK})], white=True)
    pages.append(p)

    # ---- 7 Scenarios
    p = Page("scenario", "Scenario: annual night cap on self-used second homes", "SCENARIO, not a forecast and not legal advice. Second homes cannot be identified in the data, so the share is an assumption. Verify rules on official Berlin sources.")
    p.slicer(150, "scenario_cap_sensitivity", "occupancy_scenario", "Occupancy scenario"); p.slicer(270, "scenario_cap_sensitivity", "displacement", "Re-booked share of lost nights")
    p.card(40, 400, 270, 170, "Lost Revenue 20pct Base No Rebooking EUR m", "Lost revenue at 20% share, base, no re-booking (EUR m)")
    p.add("lineChart", 330, 150, 900, 380, {"Category": [col("scenario_cap_sensitivity", "share_second_homes")], "Y": [meas("Scenario % of Market Revenue")], "Series": [col("scenario_cap_sensitivity", "occupancy_scenario")]},
          "% of estimated market revenue affected vs assumed share of capped second homes (90-night cap; re-booking slicer defaults to 0.0)")
    p.add("tableEx", 330, 550, 900, 460, {"Values": [col("scenario_cap_by_district_base_20pct", "district"), meas("Cap Pool Listings"), meas("Cap Pool Over Cap %"), meas("Cap Lost Revenue EUR m")]},
          "By district at an assumed 20% share (base occupancy, no re-booking)", objects=p.no_totals())
    p.text(1250, 150, 610, 860, [("Method and assumptions", {"fontSize": "18pt", "fontWeight": "bold", "color": INK}),
                                 ("Pool: entire homes of single-listing hosts (1,741 listings).", {"fontSize": "14pt", "color": INK}),
                                 ("A capped listing keeps min(estimated nights, 90) and loses price x (nights - 90).", {"fontSize": "14pt", "color": INK}),
                                 ("About 57% of the pool exceeds 90 estimated nights per year.", {"fontSize": "14pt", "color": INK}),
                                 ("At an assumed 20% capped share: about 2.6% of estimated market revenue (4.3 EUR m); about 1.1% if half the lost nights are re-booked.", {"fontSize": "14pt", "color": INK}),
                                 ("No price response, no change in registrations, no enforcement modelling. Berlin's official Senate page refers to a self-used second home rented for at most 90 days a year and to a 2026 amendment; check scope and dates with official sources.", {"fontSize": "14pt", "color": INK})], white=True)
    pages.append(p)

    # ---- 8 About
    p = Page("about", "About this dashboard", "BerlinStay Pricing Intelligence: how should a Berlin host price a listing, what income is realistic, how do seasonality and local rules change that?")
    p.text(40, 150, 900, 470, [("Data and definitions", {"fontSize": "22pt", "fontWeight": "bold", "color": INK}),
                               ("Source: Inside Airbnb, Berlin, scraped 19 Sep 2026, licence CC BY 4.0 (insideairbnb.com). Not affiliated with Airbnb.", {"fontSize": "14pt", "color": INK}),
                               ("Benchmark population: priced, average minimum stay under 28 nights, price 10-1,000 EUR (6,456 of 12,376 listings).", {"fontSize": "14pt", "color": INK}),
                               ("Estimates: nights = min(255, reviews LTM / review rate x max(min stay, avg stay)); low / base / high use review rate 0.6 / 0.5 / 0.4 and average stay 4.0 / 6.3 / 6.3. Base reproduces Inside Airbnb's own estimate for 98.4% of listings.", {"fontSize": "14pt", "color": INK}),
                               ("Model: LightGBM price model compared with a district x room-type median on hosts it never saw (MAE 53.6 vs 66.7 EUR).", {"fontSize": "14pt", "color": INK}),
                               ("Every measure on these pages was checked against an independent pandas calculation (docs/POWERBI_EXPECTED_VALUES.md); 29 of 29 values matched in Power BI Desktop.", {"fontSize": "14pt", "color": INK})], white=True)
    p.text(960, 150, 900, 470, [("Known limits", {"fontSize": "22pt", "fontWeight": "bold", "color": INK}),
                                ("Occupancy and revenue are estimates from a review-rate model, not bookings.", {"fontSize": "14pt", "color": INK}),
                                ("The calendar cannot separate booked from blocked nights and contains no prices in this release.", {"fontSize": "14pt", "color": INK}),
                                ("Locations are anonymised (about 150 m); one snapshot; delisted listings are missing.", {"fontSize": "14pt", "color": INK}),
                                ("Aggregated results only; no host is identified.", {"fontSize": "14pt", "color": INK}),
                                ("Regulation: nothing here is legal advice. Verify with official Berlin sources.", {"fontSize": "14pt", "color": INK}),
                                ("Repository: github.com/UDAY2003/berlinstay-pricing-intelligence", {"fontSize": "14pt", "color": INK})], white=True)
    pages.append(p)
    return pages


if __name__ == "__main__":
    edit_model()
    pages = build_pages()
    write_report(pages)
    print(f"wrote {len(pages)} pages, {sum(len(p.visuals) for p in pages)} visuals; model updated ({len(HELPERS)} helper measures)")
