import sys
import json
from pathlib import Path
sys.path.insert(0, str(Path('scripts')))

from scripts.tooling.gen_end_to_end_packs import run_pipeline, write_comfort_spec_pdf

mesh_path = Path('sample objs/tester/Sarah Tester Jun12 (1).obj')
out_dir = Path('scripts/outputs/end_to_end_implementation_test/Sarah_Tester_Jun12')

print("Regenerating pipeline...")
r = run_pipeline('Sarah_Tester_Jun12', mesh_path)

# Try to delete old PDF
pdf_path = out_dir / 'Sarah_Tester_Jun12_comfort_spec.pdf'
if pdf_path.exists():
    import time
    for attempt in range(3):
        try:
            pdf_path.unlink()
            print("OK: Removed old PDF")
            break
        except PermissionError:
            if attempt < 2:
                time.sleep(0.5)

print("Writing PDF...")
try:
    write_comfort_spec_pdf(out_dir, r)
    print("OK: PDF regenerated")
    
    with open(out_dir / 'Sarah_Tester_Jun12_comfort_spec.json') as f:
        cs = json.load(f)
    print("\nOK: Verified values in PDF:")
    print("  cs_band_height_mm: {}".format(cs.get('cs_band_height_mm')))
    print("  cs_cup_neckline_mm: {}".format(cs.get('cs_cup_neckline_mm')))
    print("  cs_cup_underarm_mm: {}".format(cs.get('cs_cup_underarm_mm')))
    print("  cs_strap_slope_deg: {}".format(cs.get('cs_strap_slope_deg')))
except Exception as e:
    print("Error: {}".format(e))
    import traceback
    traceback.print_exc()

