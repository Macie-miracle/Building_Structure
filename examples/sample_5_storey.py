"""Build the sample 5-storey RC building on bored piles (basement retaining wall,
rooftop pool), print a summary and some traced design values, and save it.

    python examples/sample_5_storey.py [BS|EC2|ACI]
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from rcstruct import io  # noqa: E402
from rcstruct.samples import build_sample_project  # noqa: E402

code = (sys.argv[1] if len(sys.argv) > 1 else "BS").upper()
p = build_sample_project(code)
print(f"{p.info.name}: {len(p.elements)} elements, {len(p.combinations)} combinations, "
      f"{len(p.validate())} validation issues")

col = p.by_kind("column")[0]
cc = p.concrete_code(col)
mat = p.materials.get(col.concrete)
print(mat.properties(cc).render())
bar = 0.025 if code == "EC2" else 0.0254
kw = {"EC2": {"fck": mat.fc}, "BS": {"fcu": mat.fc}}.get(code, {})
print(cc.min_cover("column", col.exposure, bar, **kw).render())
print(cc.lap_length(bar, mat.fc, p.materials.get(col.rebar).fy).render())

out = os.path.join(os.path.dirname(__file__), f"sample_5_storey_{code.lower()}.rcs.json")
io.save(p, out)
print("saved", out)
