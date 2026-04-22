# scripts/adapters/__init__.py
#
# Adapter package for Stage 5: Manufacturing Output.
#
# PURPOSE:
#   This package translates Aura's canonical Comfort Spec (cs_* fields, all in mm)
#   into the specific field codes, units, and tolerances required by each
#   manufacturing / sewing partner.
#
# ARCHITECTURE:
#   - adapter_base.py     : Abstract base class all adapters must subclass
#   - adapter_generic.py  : Canonical passthrough (mm, no partner codes)
#   - adapter_<partner>.py: One file per confirmed manufacturing partner
#
# USAGE PATTERN:
#   from scripts.adapters.adapter_generic import GenericAdapter
#   adapter = GenericAdapter()
#   output = adapter.translate(comfort_spec_payload)
#   adapter.export_csv(output, path)
#   adapter.export_pdf(output, path)
#
# WHEN TO ADD A NEW ADAPTER:
#   When a manufacturing/sewing partner is confirmed, create adapter_<partner_id>.py
#   subclassing AdapterBase. Supply a mapping table JSON at:
#   scripts/adapters/mappings/<partner_id>_mapping.json
#
# DESIGN DECISION (see manifold3_decisions.txt Decision 8):
#   Canonical Comfort Spec layer is Aura IP, factory-agnostic.
#   Factory adapters are thin translation layers, not computation layers.
#   All maths happen upstream (Stage 2 Fit Graph + Stage 4 Maddie).
