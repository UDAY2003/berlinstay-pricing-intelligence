"""Integrity tests for the Power BI project (powerbi/BerlinStay.*): every visual must reference a field that exists in the model,
the JSON must be valid, and no personal absolute path may be committed (except the DataFolder parameter, set per computer)."""
import json
import re
import pytest
from src.config import ROOT

PBI = ROOT / "powerbi"
REPORT = PBI / "BerlinStay.Report" / "definition"
MODEL = PBI / "BerlinStay.SemanticModel" / "definition"
pytestmark = pytest.mark.skipif(not (PBI / "BerlinStay.pbip").exists(), reason="Power BI project not present")


def visuals():
    return sorted((REPORT / "pages").glob("*/visuals/*/visual.json"))


def fields_in(node):
    """yield (kind, entity, property) for every Column / Measure reference in a visual."""
    if isinstance(node, dict):
        for kind in ("Column", "Measure"):
            if kind in node and isinstance(node[kind], dict) and "Property" in node[kind]:
                ent = node[kind].get("Expression", {}).get("SourceRef", {}).get("Entity")
                if ent:
                    yield kind, ent, node[kind]["Property"]
        for v in node.values():
            yield from fields_in(v)
    elif isinstance(node, list):
        for v in node:
            yield from fields_in(v)


def model_names():
    tables = {}
    for f in (MODEL / "tables").glob("*.tmdl"):
        t = f.read_text(encoding="utf-8-sig")
        m = re.match(r"table (\S+|'[^']+')", t)
        name = m.group(1).strip("'")
        cols = {c.strip("'") for c in re.findall(r"^\tcolumn (\S+|'[^']+')", t, re.M)}
        meas = {c.strip("'") for c in re.findall(r"^\tmeasure ('[^']+'|\S+) =", t, re.M)}
        tables[name] = (cols, meas)
    return tables


def test_all_visual_json_valid_and_pages_listed():
    pages = json.loads((REPORT / "pages" / "pages.json").read_text(encoding="utf-8"))["pageOrder"]
    assert len(pages) == 8 and all((REPORT / "pages" / p / "page.json").exists() for p in pages)
    assert len(visuals()) >= 60
    for v in visuals():
        j = json.loads(v.read_text(encoding="utf-8"))
        assert j["name"] and j["position"]["width"] > 0


def test_every_field_used_by_a_visual_exists_in_the_model():
    tables = model_names()
    missing = []
    for v in visuals():
        for kind, ent, prop in fields_in(json.loads(v.read_text(encoding="utf-8"))):
            cols, meas = tables.get(ent, (set(), set()))
            ok = prop in (meas if kind == "Measure" else cols)
            if not ok:
                missing.append((v.parent.parent.parent.name, kind, ent, prop))
    assert not missing, missing[:10]


def test_all_30_guide_measures_present_in_model_and_script():
    meas = model_names()["_Measures"][1]
    script = (PBI / "model_scripts" / "measures.tmdl").read_text(encoding="utf-8")
    from tests.test_powerbi_measures import guide_measure_names
    for n in guide_measure_names():
        assert n in meas, n
        assert f"measure '{n}'" in script, n


def test_relationships_present():
    rel = (MODEL / "relationships.tmdl").read_text(encoding="utf-8-sig")
    # Power BI also stores hidden "auto date/time" relationships to LocalDateTable_* helper tables; count the real model relationships only
    blocks = [b for b in rel.split("\nrelationship ") if b.strip() and "LocalDateTable_" not in b]
    assert len(blocks) == 8
    for pair in ("fact_listing.neighbourhood_key", "fact_review_month.month_start", "fact_price_gap.listing_id", "fact_availability_week.week_start"):
        assert pair in rel


def test_no_personal_absolute_path_committed():
    bad = []
    for f in list(PBI.glob("BerlinStay.*/**/*")) + list((PBI / "model_scripts").glob("*")):
        if f.is_file() and ".pbi" not in f.parts and f.suffix in {".json", ".tmdl", ".pbip", ".pbir", ".pbism", ".dax", ".tsv", ".platform"} and f.name != "expressions.tmdl":
            if re.search(r"[A-Za-z]:\\Users\\", f.read_text(encoding="utf-8-sig", errors="ignore")):
                bad.append(str(f.relative_to(ROOT)))
    assert not bad, bad
    assert "File.Contents(DataFolder" in (MODEL / "tables" / "fact_listing.tmdl").read_text(encoding="utf-8-sig")


def test_verification_results_file_matches_reference_values():
    import math
    from src.powerbi_expected import compute
    A, B, _ = compute()
    rows = [l.split("\t") for l in (PBI / "model_scripts" / "verification_results_from_powerbi.tsv").read_text(encoding="utf-8").splitlines()[1:] if l.strip()]
    assert len(rows) == 29
    def look(d, name):
        return d[name] if name in d else next(v for k, v in d.items() if k.startswith(name))
    for name, a, b in rows:
        assert math.isclose(float(a), float(look(A, name)), rel_tol=1e-6, abs_tol=1e-9), name
        if b.strip() and not name.startswith("Scenario"):
            assert math.isclose(float(b), float(look(B, name)), rel_tol=1e-6, abs_tol=1e-9), name
