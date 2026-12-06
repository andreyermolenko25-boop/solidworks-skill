"""Photo-to-model exam: specs written by looking at the Fusion 360 Gallery renders only, given just
the largest overall dimension (as a user would give one known size). The truth (volume, bounding
box) is read from the dataset JSON only when scoring, in photo_exam.py.

Reading notes per part (isometric renders: lengths along the three axes share one scale; a circle
of diameter d in a vertical face spans 0.707*d*k wide and 0.913*d*k tall, k = axis scale / 0.816):
"""
SPECS = {
    # Washer. OD 20 given. ID/OD from the ellipse widths 405/675 -> 0.6 -> ID 12.
    # Ellipse axis ratio 0.738 -> tilt; rim 115 px / (33.75 px/mm * 0.675) -> t 5.
    "54747_8e62bef9_0011": {"features": [
        {"type": "extrude", "on": "Z=0", "sketch": [{"circle": [0, 0, 20]}, {"circle": [0, 0, 12]}],
         "depth": 5}]},
    # Plate 120 given (888 px -> 7.4 px/mm along axes). Height 382 px -> ~50, thickness 58 px -> 8.
    # Two opposite corners chamfered ~5 x 5. Holes: ellipse 90 x 119 px -> d 14, centres ~(25,25),
    # (105,25). A shallow step on the top edge is ignored.
    "45360_cb4bac3f_0012": {"features": [
        {"type": "extrude", "on": "Z=0", "sketch": [
            {"poly": [[5, 0], [120, 0], [120, 45], [115, 50], [0, 50], [0, 5]]},
            {"circle": [25, 25, 14]}, {"circle": [105, 25, 14]}], "depth": 8}]},
    # Cube 8 given. Two perpendicular through holes, centred: ellipse 205 px wide at
    # 72 px/mm -> d 4. No hole on the top face.
    "33655_f8991a06_0004": {"features": [
        {"type": "extrude", "on": "Z=0", "sketch": [{"rect": [0, 0, 8, 8]}], "depth": 8},
        {"type": "extrude", "on": "X=4", "sketch": [{"circle": [0, 4, 4]}], "depth": 8, "dir": "-",
         "cut": True, "through": True},
        {"type": "extrude", "on": "Y=4", "sketch": [{"circle": [0, 4, 4]}], "depth": 8, "dir": "-",
         "cut": True, "through": True}]},
    # Disk D31 given (major axis ~700 px -> 22.6 px/mm). Rim offset 46 px -> t 2.5.
    # Three pins d3, ~1 high, on a circle r ~6.5 at 180, 60, -60 degrees.
    "55197_77c1ca4a_0003": {"features": [
        {"type": "extrude", "on": "Z=0", "sketch": [{"circle": [0, 0, 31]}], "depth": 2.5},
        {"type": "extrude", "on": "+Z face", "sketch": [
            {"circle": [-6.5, 0, 3]}, {"circle": [3.25, 5.63, 3]}, {"circle": [3.25, -5.63, 3]}],
         "depth": 1}]},
    # Two bodies. Block: height 472 px taken as 60 (largest given 60.77 overall), width 260 px
    # -> 33, depth 95 px -> 12; two slots 7 wide, 20 deep with round ends, from the left side.
    # Bushing: cylinder d12 x 16 + hex 15 across flats x 7, through hole d6. Placed apart.
    "21822_7d3db422_0002": {"features": [
        {"type": "extrude", "on": "Z=0", "sketch": [
            {"poly": [[0, 0], [33, 0], [33, 60], [0, 60], [0, 38.5], [16.5, 38.5], [16.5, 31.5],
                      [0, 31.5], [0, 13.5], [16.5, 13.5], [16.5, 6.5], [0, 6.5]]}], "depth": 12},
        {"type": "extrude", "on": "Z=0", "sketch": [{"circle": [16.5, 35, 7]}, {"circle": [16.5, 10, 7]}],
         "depth": 12},
        {"type": "extrude", "on": "Y=-20", "sketch": [{"circle": [10, 0, 12]}], "depth": 16, "dir": "-"},
        {"type": "extrude", "on": "Y=-36", "sketch": [
            {"poly": [[18.66, 0], [14.33, 7.5], [5.67, 7.5], [1.34, 0], [5.67, -7.5], [14.33, -7.5]]}],
         "depth": 7, "dir": "-"},
        {"type": "extrude", "on": "Y=-20", "sketch": [{"circle": [10, 0, 6]}], "depth": 30,
         "dir": "-", "cut": True}]},
    # Shelf, 2500 long given (900 px -> 2.78 mm/px). Five 500-wide sections along X, 500 deep (Y),
    # open front and back: tall sections 1, 3, 5 (1000 high, middle shelf), low sections 2, 4
    # (~700 high). Walls ~40 (14 px).
    "115522_1ebe7a94_0000": {"features": [
        {"type": "extrude", "on": "Y=0", "sketch": [
            {"rect": [u + 250, 500, 500, 1000]}, {"rect": [u + 250, 260, 420, 440]},
            {"rect": [u + 250, 740, 420, 440]}], "depth": 500, "dir": "+"}
        for u in (0, 1000, 2000)] + [
        {"type": "extrude", "on": "Y=0", "sketch": [
            {"rect": [u + 250, 350, 500, 700]}, {"rect": [u + 250, 350, 420, 620]}],
         "depth": 500, "dir": "+"} for u in (500, 1500)]},
}
