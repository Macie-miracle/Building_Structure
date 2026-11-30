# Assumptions and open questions (Phase 1)

The brief asks to confirm the architecture and list assumptions before coding. To avoid blocking, Phase 1 was built
on the assumptions below. Each one can be changed. Please answer the open questions before Phase 2 starts.

## Assumptions made

### Product and technology
1. **Phase 1 is a headless Python core + CLI.** The 3D modeller UI, FEM solver and drawings come in later phases.
   The modeller is delivered as commands (`rcstruct.modeller.Modeller`). The UI will call these commands, and they are already usable from Python scripts.
2. **Stack for later phases:** Rust FEM solver with Python bindings, Electron + React + Three.js desktop app with
   an optional web build. See `architecture.md`.
3. **The project file is JSON.** Analysis results will go in a SQLite side file (Phase 2).

### Codes
4. **ACI 318-19 (SI, 318M-19)** and **EN 1992-1-1:2004+A1:2014 with CEN recommended values** are implemented first,
   paired with **ASCE 7-22** and **EN 1990 Annex A1** for combinations. ACI 318-25 is listed as *planned*. It will be
   added as its own module after its changes are reviewed clause by clause.
5. **National Annexes** are profiles over the recommended-value module. Two built-in examples are included, UK NA for EC2
   (αcc = 0.85) and UK NA for EN 1990 (ξ = 0.925, 6.10a/b). The UK uses BS 8500 for cover, and that is *not* modelled yet.
6. **ACI cover** uses the three exposure *conditions* of Table 20.5.1.3.1 (cast against earth / exposed to weather /
   not exposed). Durability categories (F, S, W, C) are stored for concrete-mix requirements but do not change cover.
7. **EC2 cover against ground** (§4.4.1.3(4)): k1 = 40 mm / k2 = 75 mm are applied as minimum *nominal* cover. This is
   common practice. It can be changed per profile.
8. **EC2 structural class** starts at S4 and applies the Table 4.3N adjustments for 100-year life, strength class, slab
   geometry and special QC. The "special QC" adjustment is opt-in.
9. **EC2 anchorage/laps** default to α1…α5 = 1.0, which is conservative. The user can pass the product.
10. **ACI development length** uses the general equation §25.4.2.4 with cb = min(cover + db/2, s/2), and Ktr = 0 unless
    given.

### Loads and combinations
11. **Earth pressure H:** ASCE 7 uses 1.6H when adverse, and 0.9H when resisting in the stability combinations (5)/(7). In EN 1990 it
    is a permanent action (γG).
12. **Fluid F (pool water, groundwater at a defined level):** ASCE 7 applies the D factor. EN 1990 treats it as
    permanent by default (`fluid_as_permanent`, which can be switched off).
13. **Wind and seismic cases are reversed (±) by default.** With two or more seismic cases the 100 % + 30 % orthogonal
    rule is applied. Both can be switched off with `CombinationOptions`.
14. **EN 1990 accompanying actions may be absent**, since variable actions are omitted where favourable. This gives a complete
    envelope at the cost of more combinations.
15. **ASCE 7 live-load factor in combinations 3, 4 and 6** is 1.0 by default. 0.5 is a parameter (`live_factor_reduced`).
16. **Self-straining loads T** are included at 1.0 in ASCE gravity combinations. EN 1990 uses ψ from Table A1.1.
17. **Pattern live load:** pattern cases in the same `pattern_group` are alternatives. `pattern_live_layouts(n)` gives
    the span arrangements (all, alternate, adjacent pairs). The FEM phase will generate the pattern cases automatically.
18. **EN 1991-1-1 imposed-load reduction:** for columns the smaller of αA and αn is used. They are not multiplied.
19. **Wind and seismic storey forces in the sample project are placeholders.** The code-based generators (ASCE 7 Ch. 26–30 /
    12, EN 1991-1-4 / EN 1998) are planned with the analysis phase.

### Model
20. Z is up. Level elevations are top of structural slab. Beam `level` is top of beam.
21. Self-weight uses 25 kN/m³ for reinforced concrete (EN 1991-1-1 Table A.1). It can be changed per material.
22. Soil profiles between boreholes are interpolated by inverse-distance weighting of layer interfaces when boreholes log
    the same layer sequence. Otherwise the nearest borehole is used and the location should be reviewed.

### Analysis and detailing (3D diagrams and 2D Detail)
23. Analysis is simplified: 45° yield-line load sharing from slabs to beams, continuous beams on pinned
    supports (slope-deflection), gross-section stiffness, column axial loads accumulated top-down,
    wind by the portal method, and superposition for combinations. Torsion and frame action under
    gravity are not computed. Loads on the lowest level are taken by the ground.
24. Beam design uses the support-centreline moments and shear at the support (conservative). Top
    support bars run 0.25 × clear span (or the anchorage length) past the face; two hanger bars lap
    with them. Links: closer spacing over max(0.25 × clear span, 2h) at each end.
25. Columns are treated as braced with an effective length of 0.85 × storey height. Slender columns
    get the code's additional moment (BS 8110 3.8.3 with K = 1, EC2 nominal curvature with Kr = Kφ = 1,
    ACI moment magnification with βdns = 0.6). Axial design uses BS 8110 Eq 38, EC2 fcd·Ac + fyd·As or
    ACI 22.4.2.1, plus face steel for the moment beyond the minimum eccentricity.
26. Slab panels use the simply supported two-way coefficients of BS 8110 3.5.3.3 (one-way when
    ly/lx > 2) for every code, which is conservative for continuous panels. Top edge bars are nominal.
27. Pad footings: bending at the column face, beam shear at d from the face and punching at 1.5d (BS),
    2d (EC2) or d/2 (ACI). The bearing pressure is reported for the user to compare with the soil.
28. Bars are scheduled with BS 8666:2005 shape codes for every design code. Bend radii follow BS 8666
    Table 2 / EC2 8.3 (2d up to 16 mm, 3.5d from 20 mm) or ACI 25.3.

### Pile foundations (Piles tab)
29. Single-pile resistance: shaft α·cu in clay (α = 0.5 bored, API curve driven, capped at 110 / 150 kPa),
    K·σ′v·tanδ in sand (bored K = 0.7, δ = φ′; driven K = 1.0, δ = 0.8φ′; capped at 100 / 150 kPa),
    rock sockets per FHWA; toe 9cu, Nq·σ′v (bearing-capacity Nq, halved for bored piles, capped at
    5 / 11 MPa) or 2.5 qu in rock. SPT correlations when cu or φ′ is blank: cu = 4.5N, φ′ = 27.1 + 0.3N.
30. Resistance factors: BS 8004:1986 global FS 2.5 (and Qs/1.5 + Qb/3); EC7 DA1-C2 with the UK NA or
    recommended γs, γb and model factor; AASHTO LRFD φ values; custom = your global factor. Downdrag
    from layers marked NSF is added to the load. Tension resistance uses 0.8 × shaft resistance plus the
    buoyant pile weight.
31. Group: rigid cap and identical vertical piles (P = N/n ± M·y/Σy²), horizontal load shared equally
    plus torsion. Efficiency: block failure in clay, FHWA η in sand; p-multipliers for lateral load.
    Raked piles, pile-soil-pile interaction analysis and cap–soil contact are not modelled.
32. Lateral: Broms long fixed-head pile for the ultimate load, Hetényi beam on elastic foundation for
    deflection and head moment (k = 67cu in clay, Terzaghi nh in sand). Settlement is empirical
    (d/100 + PL/AE for a single pile, × √(Bg/d) for the group) – check with a settlement analysis where
    it matters.
33. Pile cap: bending at the column face, one-way shear with the 2d/av enhancement (BS 3.11.4.3 / EC2
    6.2.2(6)) or at d from the face (ACI), punching at the column face, at the critical perimeter and
    around the corner pile. The thickness starts from 2D (D ≤ 550 mm) or (8D + 600)/3 and is iterated
    with its own weight. Strut-and-tie is not used.
34. RC piles: minimum steel 0.4 % (BS 8004 / ICE SPERW), EC2 Table 9.6N or 0.25 % (ACI); axial plus
    head moment plus tension. The cage stops where the moment falls below 10 % of the head moment and
    the cracking moment (plus a lap, at least L/3 and 6 m) unless the pile is in tension or driven.
    Closer ties over max(3 × width, 1.5 m) at the head. Identical piles share one cage reference.
    Steel and spun piles get only a simplified structural check and are flagged.
35. Single-pile and two-pile caps need ground beams to take moments; this is flagged, not designed.

## Answers received (2026-11-29)

1. **Codes:** BS codes are the priority. **BS 8110-1:1997 (Amd 3)** with **BS 8110 Table 2.1 / BS 6399-1** load
   combinations is now implemented (`BS8110`, `BS8110-loads`). Next up are BS 8004 (foundations, Phase 4), BS 8007
   (liquid-retaining, Phase 5) and BS 8666 (shape codes / BBS, Phase 6).
   **Language:** English only. The bilingual option has been removed from the plan and the data model.
2. **Desktop:** web-based desktop app, Electron + React + Three.js (confirmed).
3. **DWG:** export to DWG with no paid licence. **Decision: the app writes DXF itself, and the free ODA File Converter
   (installed once by the user) turns it into DWG.** The paid ODA SDK and GPL LibreDWG are not used, so the app's
   licensing stays unrestricted.
4. **Repository:** moved to `Macie-miracle/Building_Structure`.
5. **Desktop icon:** an early app window (`python -m rcstruct gui`) runs in the browser from a local server.
   `scripts/install_windows.ps1` installs it and creates a "Building Structure" Desktop shortcut. This interim UI
   will be replaced by the Electron app.
6. **Web app (Nov 2026):** the app runs in the browser (Pyodide runs the Python engine), hosted on
   GitHub Pages (Miracle chose it over Cloudflare on 2026-11-30). The app repository is public; projects are saved as `.rcs.json` files in `projects/` of the private repository Building_Structure_Projects
   through the GitHub API, with a fine-grained token kept in the browser. The Desktop icon serves the same site
   locally. New projects default to BS 8110.

7. **Floor loads by code (Nov 2026):** the Loads tab uses tabulated values that an engineer must
   confirm for the project and its National Annex:
   - Concrete unit weight: 24 kN/m³ (BS), 25 kN/m³ (EN 1991-1-1 Table A.1), 150 lb/ft³ (ASCE 7).
   - Partition allowance: BS 6399-1 1.0 kN/m², EN 1991-1-1 6.3.1.2(8) 0.8 kN/m², ASCE 7-22 4.3.2 15 psf.
   - Imposed loads: BS 6399-1 Table 1 / BS 6399-3, EN 1991-1-1 Tables 6.2 and 6.10 (recommended values),
     ASCE 7-22 Table 4.3-1.
   - Wind: simplified to F = q·Cp,net·B·h until the wind module is written.

### BS 8110 assumptions to verify
* Strengths are **cube** strengths (fcu). With the BS module, `ConcreteMaterial.fc` is fcu, and grade names are "C35 (fcu)".
* γm for reinforcement is 1.05, per Amendment 3:2005. Profiles can restore the original 1.15.
* Cover follows Table 3.3 (exposure × grade) with ≥ bar size, 75 mm against earth and 40 mm against blinding. BS 8500 cover
  (which Amd 3 points to) and Table 3.4 fire cover are not modelled yet.
* Flexural tensile strength 0.36·√fcu is used for `fct`. **This value should be checked against BS 8110-2.**
* BS 6399-1 reductions use the Table 2 floor count for columns, walls and foundations. The beam area reduction (§5.2) is not
  applied, which is conservative.
* BS 8110 has no seismic combinations, so seismic load cases are rejected with a message. Accidental combinations
  (BS 8110-2 §2.6) are not generated yet.
* The sample project now defaults to BS 8110 and has no seismic cases.

## Remaining open questions

1. **Licensing/activation:** do you have a preferred licensing provider, or should we build our own?
2. **Verification sources:** which worked-example sets are you licensed to use for the ±1 % benchmarks? For BS 8110:
   the IStructE manual, Reynolds handbook, or Mosley & Bungey?
