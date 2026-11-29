# Verification – Phase 1

Each code-module value below is checked by an automated test against an independent hand calculation (`tests/`).
The tolerance is ±0.1 %, tighter than the ±1 % acceptance limit in the brief. Run `python -m pytest`.

> Results from this software must be checked and approved by a qualified, licensed structural engineer.

## ACI 318-19 (`tests/test_aci318.py`)

| Check | Clause | Input | Hand result |
|---|---|---|---|
| Ec | 19.2.2.1(b) | f'c = 28 MPa | 4700·√28 = 24 870 MPa |
| fr | 19.2.3.1 | f'c = 28 MPa | 0.62·√28 = 3.281 MPa |
| β1 | Table 22.2.2.4.3 | 17 / 28 / 35 / 42 / 55 / 70 MPa | 0.85 / 0.85 / 0.80 / 0.75 / 0.65 / 0.65 |
| f'c minimum | 19.2.1.1 | 15 MPa | fails |
| As,min beam | 9.6.1.2 | b = 300, d = 540, f'c 28, fy 420 | 1.4/420·300·540 = 540 mm² |
| As,max beam (εt = 0.004) | 9.3.3.1 | same | c = 231.4 mm, As = 3 344 mm² |
| Column limits | 10.6.1.1 | 500 × 500 | 0.01·Ag, 0.08·Ag |
| Slab minimum | 7.6.1.1 | 1000 × 200 | 0.0018·Ag = 360 mm² |
| Cover | Table 20.5.1.3.1 | 7 cases | 75 / 50 / 40 / 20 / 40 / 40 / 20 mm |
| Clear spacing | 25.2.1 / 25.2.3 | db 20, 32; dagg 20 | 26.7 / 32 / 48 mm |
| ld | 25.4.2.4 | db 20, f'c 28, fy 420, cover 40, s 150 | 420/(1.1·√28·2.5)·20 = 577 mm |
| ld top bar | 25.4.2.4, ψt = 1.3 | same | 750 mm |
| ld db 16 (ψs 0.8) | 25.4.2.4 | db 16 | 369 mm |
| ld minimum, ψg (Gr 550) | 25.4.2.1, Table 25.4.2.5 | db 10, f'c 70 | 300 mm, ψg = 1.15 |
| Class B lap | 25.5.2.1 | db 20 | 1.3·ld |

## EN 1992-1-1 (`tests/test_ec2.py`)

| Check | Clause | Input | Hand result |
|---|---|---|---|
| fctm, fctk,0.05, Ecm, fcd | Table 3.1, 3.1.6 | C30/37 | 2.897, 2.028, 32 837, 20.0 MPa |
| High strength | Table 3.1, 3.1.7(3) | C60/75 | fctm = 2.12·ln(1 + 6.8) = 4.354 MPa; εcu3 = 2.884 ‰; λ = 0.775; η = 0.95 |
| UK NA profile | NA to 3.1.6 | C30/37, αcc = 0.85 | fcd = 17.0 MPa |
| fyd | 3.2.7 | B500 | 434.8 MPa |
| Cover (8 cases) | 4.4.1, Tables 4.3N/4.4N | XC1, XD2, XC2, design life, against soil | 26, 22, 20, 50, 45, 35, 75, 40 mm |
| Clear spacing | 8.2(2) | φ16 / φ32, dg 20 | 25 / 32 mm |
| As,min beam | 9.2.1.1 | C30, B500, 300 × 540 | 0.26·2.897/500·300·540 = 244 mm² |
| As,min column | 9.5.2 | 500², NEd 2 000 / 6 000 kN | 500 mm² / 1 380 mm² |
| fbd, lb,rqd | 8.4.2, 8.4.3 | φ20, C30, B500 | 3.041 MPa, 714.8 mm |
| Poor bond | 8.4.2 | η1 = 0.7 | lb,rqd / 0.7 |
| Bond strength cap | 8.4.2(2) | C90 vs C60 | equal fbd |
| α6 and l0 | 8.7.3 | 20 / 50 / 100 % lapped | 1.0 / 1.414 / 1.5 |
| θi | 5.2(5) | l = 17.5 m, m = 20 | 1/200·(2/3)·0.7246 = 0.002415 |
| wmax | Table 7.1N | XC1 / XS3 | 0.4 / 0.3 mm |

## BS 8110-1:1997 + Amd 3 (`tests/test_bs8110.py`)

| Check | Clause | Input | Hand result |
|---|---|---|---|
| Ec | BS 8110-2 7.2 | fcu 35 | 20 + 0.2·35 = 27 kN/mm² |
| Stress block | 3.4.4.4 | fcu 35 | 0.67·35/1.5 = 15.63 MPa, depth 0.9x |
| fyd | Table 2.2 (Amd 3) | fy 500 | 500/1.05 = 476 MPa |
| Cover | Table 3.3, 3.3.1.4 | 10 cases | 25/20/35/30/40/40/50/25/75/40 mm; severe exposure with C35 is rejected |
| Steel limits | Table 3.25, 3.12.6 | beam 300 × 600; column 400²; mild-steel slab | 0.13 %, 4 %; 0.4 %, 6 %; 0.24 % |
| Anchorage | 3.12.8.3–4 | φ20, fcu 30, fy 500 | 476·20/(4·0.5·√30) = 869 mm; compression ×0.5/0.63 |
| Laps | 3.12.8.11–13 | normal / top-corner / minimum | 1.0·lb, 1.4·lb, 300 mm |
| Spacing, crack, notional | 3.12.11.1, 3.2.4.1, 3.1.4.2 | | hagg + 5 mm, 0.3 mm, 1.5 % Gk |
| Combinations | Table 2.1, BS 8110-2 3.3 | G, Q, W, H | 1.4G + 1.6Q, 1.0G + 1.6Q, 1.4G ± 1.4W, 1.0G ± 1.4W, 1.2(G + Q + W), earth 1.4; SLS 1.0 / 0.8 |
| Imposed load reduction | BS 6399-1 Table 2 | 1–12 floors | 0/10/20/30/40/50 % |

## Load codes (`tests/test_load_codes.py`)

* ASCE 7-22 §2.3.1: for D, L, Lr and W the generator gives exactly the 9 expected strength combinations (with ± wind).
  §2.4.1 ASD combinations 1–7. Seismic §2.3.6 with SDS = 1.0 gives (1.2 + 0.2·SDS)D = 1.4D and (0.9 − 0.2·SDS)D = 0.7D,
  with the 100/30 rule. Earth pressure is checked as adverse (1.6H) and resisting (0.9H). Pattern cases are mutually exclusive.
* ASCE 7-22 §4.7.2: K_LL·A_T = 200 m² gives 0.573·Lo. Below 37.16 m² there is no reduction. The 0.4 floor applies for multi-storey members. No reduction above 4.79 kPa.
* EN 1990 6.10: 1.35G + 1.5Q + 0.9W, 1.35G + 1.5W + 1.05Q, 1.0G ± 1.5W. With the UK NA (6.10a/b, ξ = 0.925):
  1.35G + 1.05Q + 0.9W and 1.249G + 1.5Q + 0.9W. SLS: characteristic G + Q + 0.6W, frequent G + 0.5Q and G + 0.2W + 0.3Q,
  quasi-permanent G + 0.3Q. EQU 0.9G + 1.5W. Seismic G ± AEd (+0.3 orthogonal) + ψ2Q. Accidental G + Ad + ψ1Q1 + ψ2Qi.
* EN 1991-1-1 §6.3.1.2: αA = 0.7 (cat. B, 50 m²). αn = 0.82 (n = 5). Categories C/D have a lower bound of 0.6.
* Pattern layouts for 4 spans: all, alternate, and adjacent pairs with alternate spans beyond.

## Model, modeller and file (`tests/test_sections_soil.py`, `tests/test_modeller.py`, `tests/test_project_io.py`)

* Section properties: rectangle (polygon = exact), T-section centroid and Iy by parallel axis, circle, L-section Iyz ≠ 0.
* σ'v in a layered borehole with groundwater: 186 − 73.6 = 112.4 kPa at 10 m. Soil-profile interpolation.
* Parametric behaviour: moving grid line 2 moves its columns/beams. Changing a storey height moves the levels above it.
* Copy snaps to grid, mirror, array, copy-to-levels, pile-group copy relinks piles, edit/rename/select.
* Lossless save/load of the sample project. History, restore and autosave. Unit switching leaves stored values unchanged.
* User code profile with audit trail, a per-element code override changing the cover, and locked built-in profiles.
* Validation catches inverted members, zero length, unknown sections, missing dead load and empty load cases.
