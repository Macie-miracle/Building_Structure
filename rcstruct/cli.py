"""Command-line entry point: ``rcstruct <command>`` (or ``python -m rcstruct``)."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from . import DISCLAIMER, units as U
from .codes import default_registry
from .io import load, save


def _cmd_codes(args) -> int:
    reg = default_registry()
    for area, items in reg.catalogue().items():
        print(f"{area}:")
        for it in items:
            print(f"  [{it['status']:9}] {it['id']}" + (f" – {it['title']}" if it["title"] else ""))
    return 0


def _cmd_params(args) -> int:
    mod = default_registry().get(args.code)
    print(f"{mod.title}  (module {mod.module_version})")
    for prm in mod.parameters():
        val = prm.value if not isinstance(prm.value, (int, float)) or prm.kind == "ratio" \
            else U.fmt(prm.value, prm.kind, args.units)
        if isinstance(val, dict):
            val = "{table}"
        print(f"  {prm.key:24} {str(val):>14}   [{prm.clause}] {prm.description}")
    return 0


def _cmd_material(args) -> int:
    mod = default_registry().get(args.code)
    fc = U.to_si(args.fc, "MPa")
    print(mod.concrete_properties(fc).render(args.units))
    if args.fy:
        print(mod.rebar_properties(U.to_si(args.fy, "MPa")).render(args.units))
    return 0


def _cmd_sample(args) -> int:
    from .samples import build_sample_project
    p = build_sample_project(args.code)
    save(p, args.out)
    print(f"wrote {args.out}: {len(p.elements)} elements, {len(p.combinations)} combinations")
    return 0


def _cmd_info(args) -> int:
    p = load(args.project)
    print(f"{p.info.name} ({p.info.number})   units: {p.unit_system}")
    print(f"codes: concrete={p.code_set.concrete} loads={p.code_set.loads}")
    print("levels: " + ", ".join(f"{lv.name} {U.fmt(lv.elevation, 'length', p.unit_system)}" for lv in p.levels.values()))
    print("elements: " + ", ".join(f"{k} {n}" for k, n in Counter(e.kind for e in p.elements.values()).items()))
    print(f"load cases: {', '.join(p.load_cases)}   combinations: {len(p.combinations)}")
    issues = p.validate()
    print(f"validation: {sum(i.severity == 'error' for i in issues)} errors, "
          f"{sum(i.severity == 'warning' for i in issues)} warnings")
    for i in issues[: args.max_issues]:
        print("  " + str(i))
    return 0


def _cmd_combos(args) -> int:
    p = load(args.project)
    if args.regenerate:
        p.generate_combinations()
        save(p, args.project)
    for c in p.combinations:
        if args.limit_state and c.limit_state.value != args.limit_state:
            continue
        print(f"{c.name:14} {c.limit_state.value:20} [{c.clause}]  {c.describe()}")
    return 0


def _cmd_units(args) -> int:
    p = load(args.project)
    p.unit_system = args.system
    save(p, args.project)
    print(f"display units set to {args.system}")
    return 0


def _cmd_export(args) -> int:
    p = load(args.project)
    json.dump(p.to_dict(), sys.stdout, indent=2)
    return 0


def _cmd_gui(args) -> int:
    from .gui import run
    run(open_browser=not args.no_browser, port=args.port)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="rcstruct", description="RC structural design – Phase 1 core",
                                 epilog=DISCLAIMER)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("codes", help="list available, profile and planned code modules").set_defaults(fn=_cmd_codes)

    s = sub.add_parser("params", help="show a code module's parameters and clauses")
    s.add_argument("code")
    s.add_argument("--units", default="SI", choices=list(U.UNIT_SYSTEMS))
    s.set_defaults(fn=_cmd_params)

    s = sub.add_parser("material", help="concrete / rebar properties with clause references")
    s.add_argument("code")
    s.add_argument("--fc", type=float, required=True, help="f'c / fck (cylinder) or fcu (cube, BS 8110) in MPa")
    s.add_argument("--fy", type=float, help="fy / fyk in MPa")
    s.add_argument("--units", default="SI", choices=list(U.UNIT_SYSTEMS))
    s.set_defaults(fn=_cmd_material)

    s = sub.add_parser("sample", help="write the sample 5-storey project")
    s.add_argument("out")
    s.add_argument("--code", default="BS", choices=["BS", "EC2", "ACI"])
    s.set_defaults(fn=_cmd_sample)

    s = sub.add_parser("info", help="summarise and validate a project")
    s.add_argument("project")
    s.add_argument("--max-issues", type=int, default=20)
    s.set_defaults(fn=_cmd_info)

    s = sub.add_parser("combos", help="list (or regenerate) load combinations")
    s.add_argument("project")
    s.add_argument("--regenerate", action="store_true")
    s.add_argument("--limit-state")
    s.set_defaults(fn=_cmd_combos)

    s = sub.add_parser("units", help="switch display units of a project")
    s.add_argument("project")
    s.add_argument("system", choices=list(U.UNIT_SYSTEMS))
    s.set_defaults(fn=_cmd_units)

    s = sub.add_parser("export-json", help="print the project JSON")
    s.add_argument("project")
    s.set_defaults(fn=_cmd_export)

    s = sub.add_parser("gui", help="open the Building Structure app in your browser")
    s.add_argument("--no-browser", action="store_true")
    s.add_argument("--port", type=int)
    s.set_defaults(fn=_cmd_gui)

    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
