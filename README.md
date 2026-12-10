# solidworks — a Claude skill for driving SOLIDWORKS

Lets Claude build parts feature by feature, assemble them with real mates, make technical
drawings checked against a chosen norm (ISO, PN-EN ISO, ASME) with a filled and signed title
block, and check mass and strength with SOLIDWORKS Simulation — all through the SOLIDWORKS COM
API from Python. The skill is in `skills/solidworks/`: `SKILL.md` is the entry point for Claude,
`references/` holds the details.

![An L-bracket drawn by the skill to ISO: first-angle views, dimensions, ISO 7200 title block](docs/drawing-iso.png)

*An L-bracket modelled and drawn by the skill to ISO, then checked by `check_drawing.py`
(names in the title block are test placeholders).*

## What you can ask

- "Model a 120 × 80 × 10 mm steel plate with four M6 clearance holes 10 mm from the corners and
  R5 corners; tell me its mass." → a named feature tree, volume and mass checked.
- "Make an ISO drawing of it, I am the creator, Anna Kowalska checks it." → sheet, views,
  dimensions, title block, PDF, and a check report.
- "Will this bracket hold 500 N at the tip?" → a SOLIDWORKS Simulation static study with the
  factor of safety and the load case stated.
- "Here is a photo / a dimensioned drawing, model it." → a part, with the sizes it had to assume
  listed for you to correct.

## What is different here

- **Drawings to a norm you choose**, not just views: ISO, PN-EN ISO or ASME sheet sizes, scales,
  projection, title block and signatures, verified by an automatic checker.
- **Strength in SOLIDWORKS Simulation**, checked against beam theory.
- **Tested on real data**: 100 parts and 32 assemblies from the Fusion 360 Gallery dataset are
  rebuilt and compared with the originals, not only hand-made examples.
- **Safe beside your work**: it closes only documents it opened itself.

Everything below was run on SOLIDWORKS 2025 SP2 **Student Edition** (Windows 11, Python 3.14,
pywin32). Numbers are from the last run, not hand-picked.

## What it can do, and how well

| Area | Test | Result |
|---|---|---|
| Rebuild parts from sketches + extrudes | 100 Fusion 360 Gallery reconstruction parts; volume, area and box vs. the dataset (0.1 %) | 100 / 100 in one batch (the 3 earlier failures were open profiles, not SolidWorks: two arcs of one circle taken for one, a slit with no area, an 80 nm gap) |
| Feature types (`partspec.py`) | extrude, mid-plane, revolve (solid, ring), through / blind hole, fillet, chamfer, shell, linear and circular pattern, ISO Hole Wizard holes, sweeps, lofts, mirrors vs. volumes worked out by hand | 18 / 18 (17 exact, round loft 3.5e-5) |
| Export (`export.py`) | STEP, IGES, Parasolid, STL, 3MF from a part; STEP, STL from an assembly; PDF, DXF, DWG from a drawing | all written; STEP re-imported to the same volume; STL keeps model coordinates |
| Assembly checks (`asm_check.py`) | 3 blocks: two overlap 10 mm, one only touches | interference 4000 mm³ exact, touching not counted; BOM qty 3, mass 0.1896 kg as by hand |
| Assemblies by transform | 32 Fusion 360 Gallery assemblies; every part's centre of mass vs. the dataset | 32 / 32 in one batch, no reruns (centre of mass within 0.006 cm) |
| Mates from joints | same 32; every free part moved 3–8° / ±3 mm, rebuilt, every joint must close again | 32 / 32 in one batch, no reruns (slowest 114 s) |
| Drawings | L-bracket drawn to ISO, PN-EN ISO and ASME; `check_drawing.py` (sheet, projection, scale, standard, decimal marker, title block, signatures, frame, dimensions in frame, no overlaps) + PNG looked at | 54/54, 55/55, 57/57 checks |
| Mass | AISI 1020 beam vs. hand calculation | exact (0.316 kg) |
| Simulation (static) | cantilever 200×20×10, 100 N: deflection and root stress vs. beam theory | 0.6 % and 0.8 % |
| Model from a drawing | 3 unseen dataset parts, spec written from the drawing image only | 3 / 3 within 10 % box, 20 % volume (worst −8.3 % volume) |
| Model from a picture | 6 dataset renders + one given size | 4 / 6 first attempt; the 2 failures (a wrong isometric factor, a scene size taken for a part size) pass with the corrected method (not blind); 1 / 1 on a new part read blind (volume −1.2 %). Details in `skills/solidworks/references/photo-and-drawing-to-model.md` |

Batches used to lose assemblies that passed alone: a run killed by the time limit left its
documents open, and the next runs could not open parts of the same name. The batch runner now
closes what a run left behind, and stops instead of restarting SolidWorks unless told to.

## Example: a turbofan with moving parts

`examples/turbofan_engine/` builds a 1:20 model of an afterburning turbofan from published
data: six parts, one solid body each, with about 1,600 lofted and patterned blades and vanes
and the static parts cut away by a quarter; an assembly where the two spools turn on their own
and the vectoring nozzle swivels to a ±16° limit; and a check that finds no interference and
drags the nozzle against its limits.

![Turbofan model built by the skill, quarter cut away](examples/turbofan_engine/pictures/engine_isometric.png)

## Requirements

- Windows, SOLIDWORKS 2025 (other recent versions likely work; the API traps are version-specific),
  SOLIDWORKS Simulation add-in for strength checks.
- Python 3 with `pywin32`; `Pillow` and `numpy` only for measuring drawing images.
- `scripts/sw_members.json` (the method/property table the COM wrapper needs) is made from
  SOLIDWORKS 2025. On another release, regenerate it once:
  `python skills/solidworks/scripts/tools/dump_members.py`.

## Install

As a Claude Code plugin:

```
/plugin install solidworks --marketplace andreyermolenko25-boop/solidworks-skill
```

or in two steps on older Claude Code:

```
/plugin marketplace add andreyermolenko25-boop/solidworks-skill
/plugin install solidworks@solidworks-skill
```

Or as a plain skill: clone the repository and copy (or link) `skills/solidworks` to
`~/.claude/skills/solidworks`. Then install the Python dependency:

```
pip install pywin32
```

Start SOLIDWORKS and run the self-test once (from the skill folder):

```
python scripts/selftest.py
```

It checks the templates and the Simulation add-in, builds nine small parts against hand
calculations and exports STEP and STL. It closes only what it opened; your documents stay as
they are. Then ask Claude for a part, an assembly, a drawing or a strength check.

The skill never closes documents it did not open, so you can keep your own work open in the same
SOLIDWORKS. Do not run two agents or scripts on one SOLIDWORKS at the same time: they break each
other's documents.

## Author

Andrii Yermolenko ([@andreyermolenko25-boop](https://github.com/andreyermolenko25-boop)),
built together with Claude. Issues and pull requests are welcome.

## Credits

Hole Wizard values, sweep, loft, mirror, STL export settings, interference check and the
self-test idea are adapted from [hjbaard/SolidWorks-MCP](https://github.com/hjbaard/SolidWorks-MCP);
closing only owned documents from [kbedrich/solidworks-agent](https://github.com/kbedrich/solidworks-agent)
(derived from [wzyn20051216/solidworks-automation-skill](https://github.com/wzyn20051216/solidworks-automation-skill)).
All MIT; notices in `NOTICE`. This skill is MIT too (`LICENSE`).

## Data and licences

The Fusion 360 Gallery dataset (Autodesk, research use, non-commercial) was used to test the
skill; it is **not** included and nothing rebuilt from it is committed (`data/`, `models/`,
`results/` are ignored). Get it from the dataset's own repository if you want to rerun the
tests. Drawing norms are encoded as parameters (sheet sizes, scales, fields), not the text of the
standards; check fields marked `verify` against a purchased copy before production use.

SOLIDWORKS Student Edition is for academic use; so were these tests.

## Layout

```
.claude-plugin/             Claude Code plugin and marketplace manifests
docs/                       images for this README
examples/turbofan_engine/     worked example: turbofan parts, assembly with mates, checks
skills/solidworks/          the skill; paths below are inside it
SKILL.md                    instructions for Claude
references/                 partspec, assemblies, drawings-and-norms, simulation,
                            photo-and-drawing-to-model, api-traps
norms/profiles.json         ISO / PN-EN-ISO / ASME drawing profiles
scripts/swlib.py            COM wrapper and helpers
scripts/partspec.py         part from a feature list
scripts/drawing.py          norm-driven drawing; check_drawing.py checks it
scripts/sim_beam.py         Simulation static study, checked against beam theory
scripts/export.py           STEP / IGES / Parasolid / STL / 3MF / PDF / DXF / DWG export
scripts/asm_check.py        interference and bill of materials
scripts/selftest.py         check a new installation
scripts/f360_*.py           dataset rebuild / assembly / mate tests and batch runners
scripts/tests/              feature, drawing and exam tests
```
