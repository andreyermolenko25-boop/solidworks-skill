"""Drawing-to-model exam: specs written from the drawing PNGs made by drawing_exam_prep.py ONLY
(ISO, first angle, scale in the title block; no hidden lines, partly auto-dimensioned, so sizes
without a dimension were measured on the PNG at the sheet scale: 5.3446 px/mm at 1:1).
The truth (volume, bounding box) is read from the dataset only when scoring, in drawing_exam.py.

125821_16752287_0000 was dropped: its first drawing printed the mass (no material, density 1000),
which gives the volume away, and it had been seen.
"""
SPECS = {
    # 60 x 15 x 40 block. Side view: groove 10 wide (z 15..25, chain dims) x 10 high from the
    # bottom, through along x. "0.3": strips 2 x 15 (x 1..3 and 57..59, z 19..34) and a 2 x 2
    # square (x 30..32, z 1..3) stand 0.3 above the top face (they show as bumps on the top
    # edge of the front and side views), so the body is 14.7 high. Top view, measured: holes
    # d 12.2 at (10.8, 7.5) and d 8.6 at (50, 7.5), taken as through; at (30, 30) a d 14.6 hole
    # whose bottom is the "12" dimension (blind, 2.7 deep) inside a d 16.8 ring taken as a 0.3
    # counterbore.
    "69800_f99575cb_0000": {"features": [
        {"type": "extrude", "on": "Z=0", "sketch": [{"rect": [30, 7.35, 60, 14.7]}], "depth": 40,
         "dir": "+"},
        {"type": "extrude", "on": "X=0", "sketch": [{"rect": [5, 20, 10, 10]}], "depth": 60,
         "dir": "+", "cut": True, "through": True},
        {"type": "extrude", "on": "Y=14.7", "sketch": [{"circle": [10.8, 7.5, 12.2]},
                                                       {"circle": [50, 7.5, 8.6]}],
         "depth": 14.7, "dir": "-", "cut": True, "through": True},
        {"type": "extrude", "on": "Y=14.7", "sketch": [{"circle": [30, 30, 16.8]}], "depth": 0.3,
         "dir": "-", "cut": True},
        {"type": "extrude", "on": "Y=14.7", "sketch": [{"circle": [30, 30, 14.6]}], "depth": 2.7,
         "dir": "-", "cut": True},
        {"type": "extrude", "on": "Y=14.7", "sketch": [{"rect": [2, 26.5, 2, 15]},
                                                       {"rect": [58, 26.5, 2, 15]},
                                                       {"rect": [31, 2, 2, 2]}],
         "depth": 0.3, "dir": "+"}]},
    # Plate 70 x 70 x 9 (side view 70, 9, 14). On it a rounded square 68 x 68 (1 mm in from the
    # edges, measured), 5 high, corner R19 (front/side view tangent lines 19 from the edge; side
    # view "19"). A slit 1 wide, 34 long (dimension), at x = 35, from the front edge, through the
    # boss height. Rounded square = two crossing rectangles + four d38 cylinders.
    "86905_949d0ba4_0000": {"features": [
        {"type": "extrude", "on": "Y=0", "sketch": [{"rect": [35, 35, 70, 70]}], "depth": 9,
         "dir": "+"},
        {"type": "extrude", "on": "Y=9", "sketch": [{"rect": [35, 35, 68, 30]}], "depth": 5, "dir": "+"},
        {"type": "extrude", "on": "Y=9", "sketch": [{"rect": [35, 35, 30, 68]}], "depth": 5, "dir": "+"},
    ] + [{"type": "extrude", "on": "Y=9", "sketch": [{"circle": [cx, cz, 38]}], "depth": 5, "dir": "+"}
         for cx, cz in ((20, 20), (50, 20), (20, 50), (50, 50))] + [
        {"type": "extrude", "on": "Y=14", "sketch": [{"rect": [35, 17.5, 1, 35]}], "depth": 5,
         "dir": "-", "cut": True}]},
    # Scale 2:1. Flange d30 x 2, boss d18 standing 9.36 on it, bore d16.0 (measured; the boss
    # corners are sharp, so it is a bore, not a chamfer) taken as through (no hidden lines; a
    # pipe flange), four d3 holes on a 24 pitch circle at 0/90/180/270 degrees.
    "41717_3bb49f29_0000": {"features": [
        {"type": "extrude", "on": "Y=0", "sketch": [{"circle": [0, 0, 30]}], "depth": 2, "dir": "+"},
        {"type": "extrude", "on": "Y=2", "sketch": [{"circle": [0, 0, 18]}], "depth": 9.36, "dir": "+"},
        {"type": "extrude", "on": "Y=11.36", "sketch": [{"circle": [0, 0, 16]}], "depth": 11.36,
         "dir": "-", "cut": True, "through": True},
        {"type": "extrude", "on": "Y=2", "sketch": [{"circle": [12, 0, 3]}, {"circle": [-12, 0, 3]},
                                                    {"circle": [0, 12, 3]}, {"circle": [0, -12, 3]}],
         "depth": 2, "dir": "-", "cut": True, "through": True}]},
}
