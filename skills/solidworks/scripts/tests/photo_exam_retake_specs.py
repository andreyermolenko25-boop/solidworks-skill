"""Retake of the two photo-exam parts that failed (photo_exam_specs.py keeps the first attempt).
Written after the failure analysis, so this is not blind: it checks that the corrected method
gets these renders right, not how well a first reading does. Sizes are read from the PNGs with
PIL (edge positions along rows and columns), not by eye.

    python tests/photo_exam.py photo_exam_retake_specs

Isometric rules used (k = px per mm at true size; an axis length shows at 0.816 k):
  - a circle of diameter d in any face: major axis of its ellipse = d * k;
  - a length L along any of the three axes, the vertical one included: L * 0.816 * k;
  - a circle in a vertical face spans 0.707 d k across and 0.913 d k up.
"""
SPECS = {
    # Washer, OD 20 given. Outer ellipse 174..849 px -> 675 px = 20 mm, k = 33.75.
    # Inner ellipse 309..715 -> 406 px -> ID 12.0. Wall below the top ellipse at x = 512:
    # 651..761 -> 110 px = t * 0.816 * 33.75 -> t = 4.0. (First attempt divided by 0.675, the
    # ellipse ratio, instead of 0.816 and read 5.)
    "54747_8e62bef9_0011": {"features": [
        {"type": "extrude", "on": "Z=0", "sketch": [{"circle": [0, 0, 20]}, {"circle": [0, 0, 12]}],
         "depth": 4}]},
    # Block + bushing, two bodies. Given (as the new rule asks: a size of a named feature of one
    # part, not the scene): the block is 40 tall. Block left edge 116..593 px -> 477 px = 40 mm,
    # axis scale 11.93 px/mm (k = 14.62). Width edge 260 px -> 21.8 -> 22; depth edge 94.5 px
    # -> 7.9 -> 8. Two slots cut through the 8, open on the left side: opening 290..350 and
    # 456..516 px at the edge -> 5 wide, centres 17 and 31 below the top (23 and 9 above the
    # bottom); round end reaches x = 455 px -> 137.5 px across / 0.865 -> 13.3 deep from the edge,
    # so the end arc's centre sits 13.3 - 2.5 = ~10.8 in. Slots are cuts (the first attempt
    # added the round ends as material).
    # Bushing, axis along the depth direction: silhouettes 809..939 px at x = 540 across an axis
    # sloping -0.573 -> 113 px apart -> OD 7.7 -> 8. Bore ~38 px across at its centre row
    # / (0.707 k) -> 3.7 -> 4. Hex: 152 px tall -> 11.4 across corners -> 10 across flats; its
    # side band 40 px along the axis / (0.867 * 11.93) -> 3.9 -> 4. Total length from the scene's
    # 482..707 px span: 41 (half the round face) + L * 10.34 + 59 (half the hex) -> L = 12.1 ->
    # cylinder 8 + hex 4. Bore through.
    "21822_7d3db422_0002": {"features": [
        {"type": "extrude", "on": "Z=0", "sketch": [{"rect": [11, 20, 22, 40]}], "depth": 8},
        {"type": "extrude", "on": "Z=0", "sketch": [
            {"slot": [-5, 23, 10.8, 23, 5]}, {"slot": [-5, 9, 10.8, 9, 5]}],
         "depth": 8, "dir": "+", "cut": True, "through": True},
        {"type": "extrude", "on": "Y=-20", "sketch": [{"circle": [10, 0, 8]}], "depth": 8, "dir": "-"},
        {"type": "extrude", "on": "Y=-28", "sketch": [
            {"poly": [[15.77, 0], [12.89, 5], [7.11, 5], [4.23, 0], [7.11, -5], [12.89, -5]]}],
         "depth": 4, "dir": "-"},
        {"type": "extrude", "on": "Y=-20", "sketch": [{"circle": [10, 0, 4]}], "depth": 12,
         "dir": "-", "cut": True}]},
}
