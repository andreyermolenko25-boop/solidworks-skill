# Drawings and drawing norms

## 1. Ask once, then never deviate

Before the first drawing of a job, ask the user which norm to follow. Offer exactly these
(profiles in `norms/profiles.json`):

| Key | For | Projection | Decimal | Title block |
|---|---|---|---|---|
| `ISO` | international / EU (EN ISO) | first angle | comma | ISO 7200 |
| `PN-EN-ISO` | Poland | first angle | comma | ISO 7200, Polish labels (Opracował, Sprawdził, Zatwierdził…) |
| `ASME` | USA | third angle | point | ASME Y14.100 |

DIN, JIS, BSI, GOST and GB exist in SolidWorks but have no profile here yet: say so if asked.

Record the choice and pass the same key to every drawing call. Do not mix: no third-angle views
on an ISO sheet, no point decimals on a PN-EN ISO drawing, no sheet sizes from another profile.
If the user asks for something the norm forbids (a 1:3 scale on ISO, say), tell them the norm
does not allow it and offer the nearest allowed option; change norms only if the user says so.

## 2. Make the drawing

```
python scripts/drawing.py <part.SLDPRT> <ISO|PN-EN-ISO|ASME> fields.json --pdf
```

`fields.json` holds what only a person can supply. Signing means filling the role fields
with a person's name; the date printed next to each name is `<role>_date` or the date of issue.

```json
{"title": "Wspornik", "identification_number": "WSP-001", "legal_owner": "Studio X",
 "creator": "A. Kowalski", "checker": "B. Nowak", "approval_person": "C. Wiśniewski",
 "date_of_issue": "2026-12-06", "document_type": "Rysunek wykonawczy", "material": "S235JR"}
```

Never invent names for creator / checker / approver: ask. The agent may sign only as creator if
the user says so, and must not fill the approver with anyone the user did not name.

What `drawing.py` does from the profile:
- tries sheet/scale candidates (smallest sheet, then largest allowed scale) and keeps the first
  where all views **with their dimensions** sit inside the frame above the title block;
- sets the projection method, drafting standard, units, no trailing zeros, decimal marker;
- places front / top / side views for first angle (top view below) or third angle (above);
- inserts the model's dimensions and lays them out in rows on the free side of each view,
  smallest nearest the view, text centred between extension lines; hides true duplicates
  (same value, direction and extension lines);
- draws the frame (ISO 5457: 20 mm filing margin, 10 mm others), a title block of at most
  180 mm width in the lower right (ISO 7200 fields; text shrinks to fit its cell; signature =
  name, with the date on a second line) and the projection symbol (ISO 5456-2);
- writes every field as a custom property `NORM_<key>` and `NORM_PROFILE`;
- saves `.SLDDRW`, a PDF with `--pdf`, and always a `.PNG` preview.

Things SolidWorks does that cost hours to find (all handled):
- The sheet is **re-scaled automatically** when the first view goes in: set the scale again
  after creating the views (`Sheet.SetScale`) and check it stuck.
- Sketch lines on a sheet are in the sheet's model space: on a 1:2 sheet the frame came out half
  size. Divide sheet geometry by the scale; notes are not scaled.
- `View.Position` is where the model origin lands, not the view's centre. Only the front view
  has an orientation name; projected views return "". Projected views move with the front view.
- `GetOutline` does not include dimensions: lay out by outline + dimension text positions.
- `InsertModelAnnotations3` with only `swInsertDimensions` (8) inserted nothing for API-made
  sketch dimensions: add 32768 and 524288 (marked and not marked for drawing).
- The decimal marker for dimensions is an application option, not saved in the drawing:
  `drawing.py` sets it while saving the PDF/PNG and restores the user's setting.
- Linear dimensions report type 2 whatever their direction; ANSI splits the dimension line
  around the text. Direction = the two extension lines as far apart as the value.
- The first version drew the projection symbols mirrored (first ↔ third angle) and the checker
  passed it. First angle: trapezoid left, circles right; third angle: circles left; the small
  end of the trapezoid points left in both.

**Look at the PNG** before handing a drawing over. The checker caught none of the layout faults
above until checks for them were added.

Good drawings start in the model: put the sketch origin of hole sketches on a datum edge or
corner of the part, so position dimensions run from a real edge (dimensions from an origin in
the middle of a plate run from an invisible point).

Make holes with the Hole Wizard (`wizard` in a part spec), not as plain cuts: the drawing then
gets SolidWorks' own hole callout ("4 x ⌀ 6,6 THRU ALL" / "4X ⌀ 6.6 THRU ALL"), counted by
SolidWorks, linked to the part and in the norm's decimal marker, and the wizard's position
dimensions locate the holes. The drawing never edits the part: model dimension texts are
shared with the part, so nothing is written into them.

## 4. Limits

- The profiles hold parameters from the standards, not their text. Fields marked
  `verify: true` need checking against a purchased copy before production use.
- Dimensioning style beyond what SolidWorks' drafting standard does (choice of datum,
  tolerancing) is the designer's call: ask, and use ISO 2768-m / the profile default when
  nothing else is given.
