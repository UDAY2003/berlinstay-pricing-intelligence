"""Point the Power BI project at the CSV files on THIS computer.

  python scripts/set_powerbi_data_folder.py                 # sets DataFolder to <repo>/powerbi/  (run once after cloning)
  python scripts/set_powerbi_data_folder.py --placeholder   # resets to a neutral placeholder (done before committing)

The project reads its CSVs through one parameter, DataFolder (powerbi/BerlinStay.SemanticModel/definition/expressions.tmdl).
Close Power BI first, run this, then open powerbi/BerlinStay.pbip and click Refresh (twice if two banners appear).
Alternative without the script: in Power BI, Home > Transform data > Edit parameters > DataFolder.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
F = ROOT / "powerbi" / "BerlinStay.SemanticModel" / "definition" / "expressions.tmdl"
PLACEHOLDER = r"C:\path\to\berlinstay-pricing-intelligence\powerbi" + "\\"


def main():
    folder = PLACEHOLDER if "--placeholder" in sys.argv else str(ROOT / "powerbi") + "\\"
    t = F.read_text(encoding="utf-8-sig")
    new = re.sub(r'(expression DataFolder = ")[^"]*(")', lambda m: m.group(1) + folder + m.group(2), t, count=1)
    F.write_text(new, encoding="utf-8", newline="")
    print(f"DataFolder = {folder}")


if __name__ == "__main__":
    main()
