# From a photo or a drawing to a model

Both end in a part spec (`references/partspec.md`) built by `partspec.py`, then a check.

## From a dimensioned drawing

1. Find the views and the projection method (the symbol in the title block: first angle = ISO /
   PN-EN, third angle = ASME). In first angle the top view sits *below* the front view.
2. Pick the datum the dimensions start from; make it the sketch origin.
3. Write every dimension into the spec. A size that is not on the drawing is not guessed: ask, or
   derive it from other dimensions and say how.
4. Order: base solid, cuts and holes, patterns, fillets and chamfers.
5. After building, compare the overall box (`swlib.part_box`) and every dimensioned feature
   with the drawing. Report mismatches; do not hand over a part that disagrees with its drawing.

Mapping drawing views to sketch planes (first angle): front view → plane `Z=…` in (x, y),
top view → plane `Y=…` in (x, z), left/right view → plane `X=…` in (y, z).

## From a photo (no dimensions)

1. Ask the user for **one** real dimension (the largest is best).
2. Identify the view. In an isometric view all three axes share one scale: measure every length
   along an axis direction in pixels and convert with that one scale. A circle of diameter d on
   a face appears as an ellipse; its *major* axis is about d·k (k = pixel scale / 0.816), its
   minor/major ratio tells the face's tilt.
3. Count features (holes, slots, ribs, patterns) before sizing them; symmetry and repeated
   spacings are usually real design intent, so use them.
4. Round to sensible design values (whole mm, standard hole sizes) unless the photo clearly
   says otherwise.
5. Build, then show the user the model with a list of every assumed size, so they can correct
   it. A photo gives shape and proportions, not tolerances.

## Exam results (first attempt, scored once, not tuned afterwards)

Truth = the dataset's volume and bounding box, read only by the scorer
(`python tests/photo_exam.py [drawing_exam_specs]`). Pass: every box extent within 10 %, volume
within 20 %.

**From a drawing** (`tests/drawing_exam_prep.py` rebuilds an unseen dataset part, draws it to
ISO with auto-dimensions, exports a PNG; the spec was written from the PNG only): **3 / 3**.

| part | volume | worst extent | what went wrong |
|---|---|---|---|
| 86905 plate + rounded boss + slit | +0.3 % | 0 % | — |
| 41717 flange with tube | 0.0 % | 0 % | bore depth guessed (through) — right |
| 69800 block, groove, holes, 0.3 pads | −8.3 % | 2 % | read the 0.3 pads as inside the 15 height; they stand on top (15.3) |

**From a picture** (renders of six parts + one given size): **4 / 6**.

| part | result | what went wrong |
|---|---|---|
| plate with holes, cube with cross holes, disk with pins, shelf | pass (0–4 %) | — |
| washer | fail, volume +25 % | thickness read 5, is 4 (the rim is a few pixels; a 1 mm error = 25 %) |
| block + bushing (two parts) | fail, +261 % | the one given size (60.77) was the whole scene's size, not the block's; and the round slot ends were modelled as added material instead of a cut |

Lessons, now rules:
- Ask for a size **of a named feature of one part** ("the block is 35 tall"), never the
  overall size of a picture with several parts.
- Thin features (thickness, small steps) carry the largest relative error from pixels: ask for
  them, or say they are guesses.
- On a drawing, check what a stacked dimension is measured to: a small dimension (0.3) next to an
  overall one (15) may be *added* above it, not part of it. Compare the views' outlines.
- A drawing without hidden lines does not show blind or through: say which you assumed.
- Measure undimensioned sizes on the drawing at its scale (`PIL` on the PNG: find edges along a
  row or column); sheet scale and px/mm come from the frame.
- A drawing that prints the mass with no material set gives the volume away: leave mass empty
  in exam drawings.
