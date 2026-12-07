"""AL-41F1 (izdeliye 117) style afterburning turbofan at 1:20, as separate parts:

  ENG_case     outer casing (quarter cut away), front frame with nose bullet and inlet guide
               vanes, 4 fan stator rows, splitter and bypass struts, accessory gearbox,
               spherical socket for the nozzle                                 (static)
  ENG_stators  HP-compressor stator rows on their shroud rings, core casing    (static)
  ENG_hot      combustor, turbine nozzle guide vanes, tail cone, afterburner liner with
               flame-holder rings and radial gutters (quarter cut away)        (static)
  ENG_lp       low-pressure spool: 4 fan stages + shaft + 1 LP turbine stage   (rotates)
  ENG_hp       high-pressure spool: 9 compressor stages + drum + 1 HP turbine  (rotates)
  ENG_nozzle   thrust-vectoring nozzle: swivel ring, 16 convergent and 16 divergent flaps
               (swivels about the local Z axis through x = NOZ_PIVOT)

Each part is one solid body. The three static parts have a quarter cut away so the spools
inside can be seen.

Published data used (see README.md in this folder): length 4990 mm, fan diameter 932 mm,
maximum diameter 1180 mm (with accessories), 4-stage fan, 9-stage HP compressor, 1+1 turbine
stages, afterburner, axisymmetric vectoring nozzle +-16 deg (all-aspect on the real engine; the
model swivels in one plane, as the AL-31FP does).
Everything inside (stage positions, blade counts, chords, radii) is an engineering estimate
laid out on the generic two-spool low-bypass turbofan scheme, not a manufacturer drawing.

Engine frame: X along the axis from the inlet face (x = 0) to the nozzle exit (x = 4990
full size), Y up, Z to the side. Numbers below are full-size millimetres; E() applies 1:20.

    python engine.py [part ...]        (default: all parts)
"""
import math
import os
import subprocess
import sys
import time

import enginelib as L

E = lambda v: v / L.SCALE  # full-size mm -> model mm
PIC = os.path.join(L.HERE, "pictures")

LENGTH = 4990.0
FAN_R = 466.0           # 932 / 2
CASE_R = 500.0          # outer casing
NOZ_PIVOT = 4120.0      # swivel ring centre (x)
NOZ_EXIT = LENGTH
CUT_X = (90.0, 4060.0)  # cut-away window, quadrant y > 0, z > 0

def axial(chord_in, chord_out, stag_in, stag_out, t_rel=0.07):
    """Axial length a blade row takes (chord turned by the stagger angle, plus thickness)."""
    return max(c * (math.cos(math.radians(a)) + t_rel * abs(math.sin(math.radians(a))))
               for c, a in ((chord_in, stag_in), (chord_out, stag_out)))


def layout(x0, stages, gap):
    """Place rotor/stator rows one after another from x0. stages: list of dicts with rotor
    'rc' (hub chord, tip chord, hub stagger, tip stagger) and stator 'sc' (same). Adds 'xr',
    'xs' (row centres) and 'ar', 'as' (axial lengths)."""
    x = x0
    for st in stages:
        st["ar"] = axial(*st["rc"])
        st["xr"] = x + st["ar"] / 2
        x += st["ar"] + gap
        st["as"] = axial(*st["sc"])
        st["xs"] = x + st["as"] / 2
        x += st["as"] + gap
    return x - gap


# fan: 4 stages behind the inlet guide vanes, casing inner radius FAN_CASE_IN
FAN_CASE_IN = 470.0
FAN = [dict(hub=h, tip=466 - 4 * k, hub_s=h2, nb=nb, ns=ns,
            rc=(c, c * 1.12, 30, 58), sc=(0.62 * c, 0.66 * c, 18, 12))
       for k, (h, h2, c, nb, ns) in enumerate([(175, 205, 104, 24, 30), (215, 238, 92, 28, 34),
                                               (248, 262, 80, 32, 38), (272, 282, 68, 36, 42)])]
FAN_END = layout(150.0, FAN, 7.0)

# HP compressor: 9 stages inside a core casing that narrows from r 300 to 284
CORE_IN = lambda x: 300.0 - 16.0 * (x - 905.0) / 785.0
HPC = [dict(hub=205 + 5 * k, nb=40 + 4 * k, ns=48 + 4 * k,
            rc=(46 - 1.6 * k, 0.9 * (46 - 1.6 * k), 34, 50),
            sc=(0.66 * (46 - 1.6 * k), 0.66 * (46 - 1.6 * k), 14, 10)) for k in range(9)]
HPC_END = layout(925.0, HPC, 5.0)
for st in HPC:
    st["tip"] = CORE_IN(st["xr"]) - 4.0
    st["hub_s"] = st["hub"] + 3.0
    st["tip_s"] = CORE_IN(st["xs"])

HPT = (2215, 235, 345, 62, 60)    # x, hub r, tip r, chord, blades
LPT = (2385, 250, 400, 72, 54)
HPT_NGV = (2150, 232, 342, 46, 40)
LPT_NGV = (2310, 242, 392, 50, 36)
KIND = "spline"  # blade sections: closed splines (polygons with camber made the loft fail)
SOCKET_R = (496.0, 508.0)   # spherical socket on the casing, centred on the swivel point
BALL_R = (478.0, 490.0)     # spherical band on the nozzle


# ------------------------------------------------------------------ helpers
def ring(sw, doc, x0, x1, ri0, ro0, ri1=None, ro1=None, merge=True):
    ri1 = ri0 if ri1 is None else ri1
    ro1 = ro0 if ro1 is None else ro1
    pts = [(E(x0), E(ri0)), (E(x1), E(ri1)), (E(x1), E(ro1)), (E(x0), E(ro0))]
    return L.revolve_x(sw, doc, pts, merge=merge)


def profile(sw, doc, xr, merge=True):
    """Revolve a closed (x, r) full-size polygon."""
    return L.revolve_x(sw, doc, [(E(x), E(r)) for x, r in xr], merge=merge)


def sphere_band(cx, R0, R1, x0, x1, n=10):
    """(x, r) polygon of a spherical shell between radii R0 < R1 (centre on the axis at cx),
    cut by the planes x0 and x1."""
    def arc(R):
        a0, a1 = math.asin((x0 - cx) / R), math.asin((x1 - cx) / R)
        return [(cx + R * math.sin(a0 + (a1 - a0) * k / n), R * math.cos(a0 + (a1 - a0) * k / n))
                for k in range(n + 1)]
    return arc(R0) + arc(R1)[::-1]


def blade_row(sw, doc, xc, r_in, r_out, chord_in, chord_out, stag_in, stag_out, n,
              t_rel=0.07, camber=0.05, embed=(4.0, 4.0), vortex=False):
    """One blade on the +Y side (loft between two airfoil sections on Y planes), patterned n
    times about the engine axis. Sections are (x, z) on planes Y = r. `embed` (full-size mm)
    pushes the root / the tip into the hub / the shroud so the blade merges with them."""
    def sec(chord, stag):
        af = L.airfoil(E(chord), t_rel, m=8, camber=camber)
        af = [(u - E(chord) / 2, v) for u, v in af]
        return L.shift(L.rotate2(af, stag), E(xc), 0.0)
    if vortex:
        # free-vortex twist: tan(stagger) grows in proportion to the radius;
        # three sections (root, mid-span, tip) so the loft follows the law, not a straight line
        radii = [r_in - embed[0], (r_in + r_out) / 2, r_out + embed[1]]
        secs = []
        for r in radii:
            f_ = (r - r_in) / (r_out - r_in)
            stag = L.free_vortex_stagger(r, r_in, stag_in)
            secs.append((f"Y={E(r):.5f}", KIND, sec(chord_in + (chord_out - chord_in) * f_, stag)))
        f = L.loft(sw, doc, secs)
    else:
        f = L.loft(sw, doc, [(f"Y={E(r_in - embed[0]):.5f}", KIND, sec(chord_in, stag_in)),
                             (f"Y={E(r_out + embed[1]):.5f}", KIND, sec(chord_out, stag_out))])
    return L.circular(doc, [f], n)


def quadrant_cut(sw, doc, x0, x1, r=700.0):
    """Remove the y > 0, z > 0 quadrant between x0 and x1 (cut-away view)."""
    ctx = L.sketch(sw, doc, f"X={E(x0):.5f}")
    L.poly(doc, ctx, [(0, 0), (E(r), 0), (E(r), E(r)), (0, E(r))])  # (y, z) on an X plane
    i, off, sf = ctx
    return L.P.extrude(doc, sf, i, {"depth": E(x1 - x0), "dir": "+", "cut": True}, False)


def strut_row(sw, doc, xc, r_in, r_out, chord, n, t_rel=0.12):
    """Straight, untwisted struts (front frame, bypass struts, gutters)."""
    return blade_row(sw, doc, xc, r_in, r_out, chord, chord, 0.0, 0.0, n, t_rel=t_rel, camber=0.0)


# ------------------------------------------------------------------ parts
def build_case(sw, doc):
    # inlet flange, fan case, bypass duct, afterburner casing, spherical socket for the nozzle
    f0 = FAN_END
    wall = [(0, 460), (0, 512), (40, 512), (40, 492), (f0 + 5, 492), (f0 + 60, 520),
            (2700, 520), (2760, 512), (4000, 512), (4000, 500), (2760, 500), (2700, 500),
            (f0 + 60, 500), (f0 + 5, FAN_CASE_IN), (40, FAN_CASE_IN), (40, 460)]
    profile(sw, doc, wall)
    profile(sw, doc, sphere_band(NOZ_PIVOT, SOCKET_R[0], SOCKET_R[1], 3990, 4125))
    ring(sw, doc, 3985, 4015, 480, 512)               # collar joining socket and casing
    for x in (300, 1200, 1900, 2600, 3300):          # stiffening rings
        ring(sw, doc, x, x + 30, 488 if x < FAN_END else 505, 530)   # sits on the wall, not in the duct
    # front frame: static nose bullet and 23 inlet guide vanes
    profile(sw, doc, [(-60, 0), (-40, 60), (0, 115), (50, 150), (135, 168), (140, 168),
                      (140, 0)])
    strut_row(sw, doc, 92, 150, FAN_CASE_IN, 80, 23, t_rel=0.10)
    # splitter between bypass and core, held by 12 bypass struts
    profile(sw, doc, [(f0 + 12, 300), (f0 + 50, 318), (900, 318), (900, 300)])
    strut_row(sw, doc, 840, 316, 500, 70, 12)
    # fan stators, bolted into the fan case: outer band sunk 3 mm into the case wall, inner shroud
    for st in FAN:
        xs, a = st["xs"], st["as"]
        ring(sw, doc, xs - a / 2, xs + a / 2, st["tip"], FAN_CASE_IN + 3)
        ring(sw, doc, xs - a / 2, xs + a / 2, st["hub_s"] - 12, st["hub_s"])
        blade_row(sw, doc, xs, st["hub_s"], st["tip"], *st["sc"], st["ns"], camber=0.06)
    quadrant_cut(sw, doc, *CUT_X)
    # accessory gearbox under the fan case (corners at r 594: 1188 mm over the gearbox, close to
    # the published 1180 mm maximum diameter)
    L.extrude(sw, doc, "Z=0", "poly", [(E(560), E(-503)), (E(1460), E(-503)),
                                       (E(1420), E(-575)), (E(600), E(-575))], E(300), "mid")
    # mount pad bridging the gearbox top to the fan-case wall (r 470..492) where they do not touch
    L.extrude(sw, doc, "Z=0", "poly", [(E(640), E(-503)), (E(700), E(-503)),
                                       (E(700), E(-489)), (E(640), E(-489))], E(60), "mid")


def build_stators(sw, doc):
    # HP compressor stators, and the core casing they hang from (the fan stators are in the case)
    profile(sw, doc, [(905, CORE_IN(905)), (905, 312), (1690, 296), (1690, CORE_IN(1690))])
    for st in HPC:
        xs, a = st["xs"], st["as"]
        ring(sw, doc, xs - a / 2, xs + a / 2, st["hub_s"] - 10, st["hub_s"])
        blade_row(sw, doc, xs, st["hub_s"], st["tip_s"], *st["sc"], st["ns"])
    quadrant_cut(sw, doc, *CUT_X)


def build_hot(sw, doc):
    # diffuser, annular combustor casings and flame tube
    profile(sw, doc, [(1690, 284), (1760, 345), (2110, 345), (2140, 342), (2140, 334),
                      (2105, 337), (1760, 337), (1690, 276)])
    profile(sw, doc, [(1690, 196), (1760, 205), (2110, 222), (2140, 226), (2140, 232),
                      (2105, 230), (1760, 213), (1690, 204)])
    profile(sw, doc, [(1800, 225), (1840, 228), (2080, 236), (2080, 248), (1840, 330),
                      (1800, 327)])
    ring(sw, doc, 1790, 1810, 255, 300)                       # dome
    inj = L.extrude(sw, doc, f"X={E(1770):.5f}", "circle", [(E(278), 0), E(22)], E(40), "+")
    L.circular(doc, [inj], 24)                                # fuel injectors
    pin = L.extrude(sw, doc, f"Y={E(282):.5f}", "circle", [(E(1950), 0), E(16)], E(58), "+")
    L.circular(doc, [pin], 8)                                 # flame-tube mounting pins
    # turbine nozzle guide vanes with their bands
    for x, hub, tip, chord, n in (HPT_NGV, LPT_NGV):
        ring(sw, doc, x - chord * 0.5, x + chord * 0.5, tip + 3, tip + 14)
        ring(sw, doc, x - chord * 0.5, x + chord * 0.5, hub - 14, hub - 3)
        blade_row(sw, doc, x, hub - 3, tip + 3, chord, chord, 40, 36, n, t_rel=0.14,
                  camber=0.12)
    # turbine casing (close over the HP rotor tips, clear of the LP tip shroud) and the exhaust cone
    profile(sw, doc, [(2140, 350), (2250, 350), (2280, 385), (2340, 412), (2450, 416), (2750, 430),
                      (2750, 440), (2450, 426), (2340, 422), (2280, 395), (2250, 360), (2140, 360)])
    profile(sw, doc, [(2446, 0), (2446, 240), (2520, 228), (2700, 150), (2820, 60), (2850, 0)])
    strut_row(sw, doc, 2600, 185, 428, 60, 8, t_rel=0.14)     # turbine rear frame holds the cone
    ring(sw, doc, 2735, 2760, 436, 458)                       # flange: turbine casing -> liner
    # afterburner liner (ends short of the swivelling nozzle), V-gutter flame holders,
    # radial gutters and the spray-bar ring
    profile(sw, doc, [(2750, 452), (2750, 462), (3900, 468), (3900, 458)])
    for r in (210, 330):
        profile(sw, doc, [(2960, r), (3020, r - 24), (3020, r - 16), (2970, r),
                          (3020, r + 16), (3020, r + 24)])
    strut_row(sw, doc, 2990, 160, 454, 50, 12, t_rel=0.35)
    ring(sw, doc, 2972, 2986, 395, 405)                       # spray-bar ring on the gutters
    quadrant_cut(sw, doc, 1700, 3900)


def build_lp(sw, doc):
    # fan drum (hub rises stage by stage, dips under each stator shroud), shaft, LPT disc
    xr = [(146, 0), (146, 165)]
    for st in FAN:
        xr += [(st["xr"] - st["ar"] / 2, st["hub"]), (st["xr"] + st["ar"] / 2, st["hub"]),
               (st["xs"] - st["as"] / 2 - 3, st["hub_s"] - 18),
               (st["xs"] + st["as"] / 2 + 3, st["hub_s"] - 18)]
    xr += [(FAN_END + 25, 240), (FAN_END + 60, 70), (2330, 70), (2340, 245), (2430, 245),
           (2440, 120), (2440, 0)]
    profile(sw, doc, xr)
    for st in FAN:
        blade_row(sw, doc, st["xr"], st["hub"], st["tip"], *st["rc"], st["nb"], t_rel=0.06,
                  embed=(4.0, 0.0), vortex=True)
    x, hub, tip, chord, nb = LPT
    blade_row(sw, doc, x, hub - 5, tip, chord, chord * 0.9, -38, -46, nb, t_rel=0.12,
              camber=0.10, embed=(4.0, 1.0), vortex=True)
    ring(sw, doc, x - chord * 0.45, x + chord * 0.45, tip - 1, tip + 6)  # tip shroud


def build_hp(sw, doc):
    # drum around the LP shaft (bore r 95), disc rims under each rotor, seal lands under stators
    xr = [(905, 95), (915, 200)]
    for st in HPC:
        xr += [(st["xr"] - st["ar"] / 2, st["hub"]), (st["xr"] + st["ar"] / 2, st["hub"]),
               (st["xs"] - st["as"] / 2 - 2, st["hub_s"] - 15),
               (st["xs"] + st["as"] / 2 + 2, st["hub_s"] - 15)]
    xr += [(HPC_END + 15, 180), (2180, 150), (2185, 228), (2250, 228), (2260, 110), (2265, 95)]
    profile(sw, doc, xr)
    for st in HPC:
        blade_row(sw, doc, st["xr"], st["hub"], st["tip"], *st["rc"], st["nb"], t_rel=0.06,
                  embed=(4.0, 0.0), vortex=True)
    x, hub, tip, chord, nb = HPT
    blade_row(sw, doc, x, hub - 7, tip, chord, chord * 0.85, -40, -50, nb, t_rel=0.14,
              camber=0.12, embed=(4.0, 0.0), vortex=True)


def build_nozzle(sw, doc):
    # spherical band riding inside the casing socket, then a short cone to the flap hinges
    profile(sw, doc, sphere_band(NOZ_PIVOT, BALL_R[0], BALL_R[1], 4090, 4200))
    profile(sw, doc, [(4190, 470), (4195, 488), (4232, 462), (4232, 446), (4215, 446)])
    # 16 convergent flaps (r 446 -> throat r 328) and 16 divergent flaps (-> exit r 345)
    xa, xb, xc = 4228.0, 4600.0, NOZ_EXIT
    for (x0, r0, w0), (x1, r1, w1), t in (((xa, 440, 180), (xb, 328, 132), 12),
                                          ((xb, 328, 132), (xc, 345, 140), 10)):
        sec = lambda r, w, t=t: [(E(r), E(-w / 2)), (E(r), E(w / 2)), (E(r + t), E(w / 2)),
                                 (E(r + t), E(-w / 2))]
        f = L.loft(sw, doc, [(f"X={E(x0):.5f}", "poly", sec(r0, w0)),
                             (f"X={E(x1):.5f}", "poly", sec(r1, w1))])
        L.circular(doc, [f], 16)
    ring(sw, doc, xb - 15, xb + 15, 322, 352)                  # throat ring
    # outer fairing flaps
    sec = lambda r, w: [(E(r), E(-w / 2)), (E(r), E(w / 2)), (E(r + 8), E(w / 2)),
                        (E(r + 8), E(-w / 2))]
    f = L.loft(sw, doc, [(f"X={E(4226):.5f}", "poly", sec(462, 188)),
                         (f"X={E(xc - 10):.5f}", "poly", sec(362, 150))])
    L.circular(doc, [f], 16)


PARTS = {
    "ENG_case": (build_case, (0.42, 0.42, 0.45)),
    "ENG_stators": (build_stators, (0.70, 0.70, 0.72)),
    "ENG_hot": (build_hot, (0.55, 0.42, 0.32)),
    "ENG_lp": (build_lp, (0.78, 0.80, 0.84)),
    "ENG_hp": (build_hp, (0.80, 0.68, 0.45)),
    "ENG_nozzle": (build_nozzle, (0.30, 0.28, 0.27)),
}


def main():
    names = sys.argv[1:] or list(PARTS)
    if len(names) == 1:
        fn, rgb = PARTS[names[0]]
        t = time.time()
        os.makedirs(PIC, exist_ok=True)
        L.run_part(fn, names[0], rgb, os.path.join(PIC, f"part_{names[0]}.png"))
        print(f"{names[0]} built in {time.time() - t:.0f} s", flush=True)
        return
    failed = []
    for n in names:  # each part in its own process: a crash or hang loses one part only
        try:
            r = subprocess.run([sys.executable, __file__, n], timeout=1800)
        except subprocess.TimeoutExpired:
            r = None
        if r is None or r.returncode:
            print(f"{n} failed", flush=True)
            failed.append(n)
    if failed:
        sys.exit("failed: " + ", ".join(failed))


if __name__ == "__main__":
    main()
