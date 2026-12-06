"""Blind check of the corrected photo method on a part not seen before (picked at random from
the dataset outside the 100 rebuild parts, seed 20261206). The spec was written from its render
only plus the largest size (19.5), the same protocol as photo_exam_specs.py, and scored once.

    python tests/photo_exam.py photo_exam_blind_specs

The other part drawn (99094, the letters "M24" on a slanted plate) was skipped: tracing letter
outlines from pixels was too long for this check.
"""
SPECS = {
    # Plate with a window, a tongue behind it with a slot across it. Axes: X across the front
    # face (down-right in the picture), Y back (up-right), Z up. Height: front left edge
    # 255..745 px = 490 px = 19.5 given -> 25.13 px/mm along an axis (21.76 px/mm horizontally
    # along X or Y). Width: window and plate edges on row 600 at 120.5 / 207.5 / 446.5 px ->
    # window from X 4.0 to 15.0; plate 477 px along its bottom edge -> 19. Plate depth: top edge
    # 110 px across -> 5. Window margins at column 300: 89 px above and below -> 3.5, so the
    # window is 11 x 12.5 (rounded corners, R ~2, left square: +17 mm3). Tongue: starts 88 px
    # (4.0) from the left, 239 px (11) wide, 260 px (12) long behind the plate, full height
    # (column 815: 229..719.5 px). Slot across it: 183.5 / 124.5 / 182.5 px -> 7.25 / 5 / 7.25.
    # A shallow round groove where the slot meets the plate (about 1.4 deep) is left out.
    # The window is a pocket: its left wall shows 54 px wide on rows 550 and 600 -> 2.5 deep.
    # (First written as 5 deep, open to the tongue. SolidWorks refused every order of building
    # that: with the window's sides flush with the tongue's sides the two solids would touch
    # along an edge only, which no real part does. Re-read before anything was scored.)
    "21734_7cf58bd0_0001": {"features": [
        {"type": "extrude", "on": "Y=0", "sketch": [{"rect": [9.5, 9.75, 19, 19.5]}], "depth": 5, "dir": "+"},
        {"type": "extrude", "on": "Y=5", "sketch": [{"rect": [9.5, 9.75, 11, 19.5]}], "depth": 12, "dir": "+"},
        {"type": "extrude", "on": "Y=0", "sketch": [{"rect": [9.5, 9.75, 11, 12.5]}], "depth": 2.5,
         "dir": "+", "cut": True},
        {"type": "extrude", "on": "X=0", "sketch": [{"rect": [11, 9.75, 12, 5]}], "depth": 19,
         "dir": "+", "cut": True, "through": True}]},
}
