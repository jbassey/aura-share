"""Smoke test for Stage 5: adapter_base, adapter_generic, export_comfort_spec."""
import json, sys
from pathlib import Path

# Make project root importable (handles direct execution from any directory)
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

fg_files = list(Path('scripts/outputs/fit_graph').glob('*.json'))
if not fg_files:
    print('No fit graph JSON found - generating one first...')
    import subprocess
    subprocess.run([sys.executable, 'scripts/fit_graph.py',
                    '--mesh', 'sample objs/FitWomanHOH.obj', '--demo',
                    '--output', 'scripts/outputs/fit_graph/FitWomanHOH_fit_graph.json'], check=True)
    fg_files = list(Path('scripts/outputs/fit_graph').glob('*.json'))

payload_path = fg_files[0]
print(f'Using payload: {payload_path}')

from scripts.adapters.adapter_base import build_comfort_spec
from scripts.adapters.adapter_generic import GenericAdapter

with open(payload_path) as f:
    payload = json.load(f)

adapter = GenericAdapter()
spec = adapter.build_comfort_spec(payload)
rows = adapter.translate(spec)
meta = adapter.get_metadata(spec)
missing = adapter.validate(spec)

print(f'Comfort Spec fields: {len(spec)}')
print(f'Output rows: {len(rows)}')
print(f'Missing required: {missing}')
print(f'Scan: {meta["scan_id"]}  Verdict: {meta["overall_verdict"]}')
print()
for r in rows:
    status = 'LIVE    ' if r['value'] is not None else 'DEFERRED'
    print(f'  [{status}] {r["field"]}: {r["value"]} {r["unit"]}  {r["note"][:40]}')
