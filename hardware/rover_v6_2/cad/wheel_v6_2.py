"""The one wheel used at all four corners: AndyMark am-4189, 6 in, air filled, 120 lb.

Drawn from the maker's numbers and photo: grey ribbed 150 x 50 tyre (2.5 x 50-85 class), black plastic hub in two halves
with six hex pockets on a 1-7/8 in circle, 0.96 in hole, a 1-1/8 in bearing pocket 3/8 in deep each side, 2.190 in across
the middle. Tyre section and rim size are scaled off the photo, +-2 mm.

Everything is centred on the origin, axle along y, outside of the rover toward +y.

Back:  bolted to a hex hub and driven (am-4124, six screws through the hub).
Front: rolls on a plain 1/2 in bolt with two R8-2RS ball bearings (1/2 x 1-1/8 x 5/16 in) in the same pockets and a
       tube between their inner rings, so the nut can be done up tight and the wheel still turns.
"""
import math

from build123d import Axis, Box, Circle, Cylinder, Polyline, Pos, RegularPolygon, Spline, extrude, make_face, revolve

OD, TYRE_W, RIM, WIDTH, CORE = 152.4, 46.0, 98.0, 55.63, 62.0
BORE, POCKET, DEEP, PCD = 24.4, 28.575, 9.525, 47.625
R8 = (12.7, 28.575, 7.94)             # bore, outside, width
SHIM = (12.8, 19.05, 1.6)             # 1/2 x 3/4 in shim ring, 1/16 in: touches the bearing's inner ring only
TUBE_L = WIDTH - 2 * DEEP             # between the two inner rings
PRESSURE = "25 psi"


def cyl(r, y0, y1, x=0.0, z=0.0):
    return Pos(x, (y0 + y1) / 2, z) * Cylinder(r, y1 - y0).rotate(Axis.X, -90)


def hexa(af, y0, y1, x=0.0, z=0.0, turn=0.0):
    return Pos(x, y0, z) * extrude(RegularPolygon(af / math.sqrt(3), 6), amount=y1 - y0).rotate(Axis.X, -90).rotate(Axis.Y, turn)


def holes():
    return [(PCD / 2 * math.cos(math.radians(60 * k + 30)), PCD / 2 * math.sin(math.radians(60 * k + 30))) for k in range(6)]


def tyre():
    """Half section turned about y: bead, side wall, shoulder, crown, with the ribs of the real tread."""
    r, b, w = OD / 2, RIM / 2, TYRE_W / 2
    side = [(b, w - 7.6), (b + 2.6, w - 6.4), (b + 6.2, w - 2.0), (b + 11.5, w), (b + 18.5, w - 2.6), (r - 3.4, w - 7.2), (r - 0.9, w - 13.0), (r, 0.0)]
    pts = side + [(q, -y) for q, y in side[-2::-1]]
    top = Spline(*[(q, y, 0) for q, y in pts])
    f = make_face([top, Polyline((b, -(w - 7.6), 0), (b, w - 7.6, 0))])
    t = revolve(f, Axis.Y)
    for y in (3.2, 8.4, 13.4):                                                # grooves between the ribs
        for s in (1, -1):
            rr = r - {3.2: 1.3, 8.4: 1.6, 13.4: 2.9}[y]
            t -= cyl(r + 3, s * y - 0.7, s * y + 0.7) - cyl(rr, s * y - 1, s * y + 1)
    for q in (b + 7.0, b + 9.5):                                              # two raised lines on the side wall
        for s in (1, -1):
            y = s * (w - (0.55 if q > b + 8 else 1.0))
            t += cyl(q + 0.5, *sorted((y - s * 3, y + s * 0.5))) - cyl(q - 0.5, *sorted((y - s * 4, y + s * 1)))
    return t


def hub():
    """Both black halves as one solid: rim, web with six openings, ribs, core with the six hex pockets."""
    b, h = RIM / 2, WIDTH / 2
    s = cyl(b - 0.05, -18, 18) - cyl(b - 4, -30, 30)
    for k in (1, -1):                                                         # the lip that holds the bead
        s += cyl(b + 2.2, *sorted((k * (TYRE_W / 2 - 6.0), k * (TYRE_W / 2 - 3.2)))) - cyl(b - 4, *sorted((k * 5, k * 30)))
    web = cyl(b - 3.5, -3, 3)
    for k in range(6):                                                        # openings, and ribs between them
        a = math.radians(60 * k + 30)
        web -= cyl(8.2, -5, 5, 36.4 * math.cos(a), 36.4 * math.sin(a))
    s += web
    ribs = None
    for k in range(6):
        r = Pos(33.0, 0, 0) * Box(30, 33, 3.0)
        r = r.rotate(Axis.Y, 60 * k)
        ribs = r if ribs is None else ribs + r
    s += ribs & cyl(b - 1, -20, 20)
    s += cyl(17.0, -h, h)
    for x, z in holes():
        s += cyl(8.6, -h, h, x, z)
    s += cyl(CORE / 2 - 3, -h + 7, h - 7)
    s -= cyl(BORE / 2, -h - 1, h + 1)
    for k in (1, -1):
        s -= cyl(POCKET / 2, *sorted((k * (h - DEEP), k * (h + 1))))
    for x, z in holes():
        s -= cyl(2.55, -h - 1, h + 1, x, z) + hexa(11.0, h - 6.0, h + 1, x, z)
    return s - stem(3.7, 40)                                                  # room for the air valve


def stem(r, length):
    a = math.radians(-60)
    return Pos(37.5 * math.cos(a), 11.5, 37.5 * math.sin(a)) * Cylinder(r, length).rotate(Axis.X, -62).rotate(Axis.Y, 60)


def valve():
    """Brass valve stem, leaning out between two ribs."""
    a = math.radians(-60)
    cap = Pos(0, 0, 9.5) * Cylinder(3.4, 5)
    return stem(2.6, 17) + Pos(37.5 * math.cos(a), 11.5, 37.5 * math.sin(a)) * cap.rotate(Axis.X, -62).rotate(Axis.Y, 60)


def r8(y0):
    """Ball bearing with its shields set in a little."""
    i, o, w = R8
    s = cyl(o / 2 - 0.02, y0, y0 + w) - cyl(i / 2 + 0.02, y0 - 1, y0 + w + 1)
    for a, b in ((y0 - 1, y0 + 0.5), (y0 + w - 0.5, y0 + w + 1)):
        s -= cyl(12.2, a, b) - cyl(9.0, a - 1, b + 1)
    return s


def front_stack():
    """What is inside and beside a front wheel, name -> solid. The inner shims fill the gap to the knuckle."""
    h, (i, o, t) = WIDTH / 2, SHIM
    y0, y1 = -h + DEEP - R8[2], h - DEEP                                      # each bearing sits on the pocket's floor
    ring = lambda a, b: cyl(o / 2, a, b) - cyl(i / 2, a - 1, b + 1)           # noqa: E731
    return {"bearing_1": r8(y0), "bearing_2": r8(y1), "spacer": ring(-TUBE_L / 2, TUBE_L / 2),
            "shim_1": ring(y0 - 2 * t, y0 - t), "shim_2": ring(y0 - t, y0), "shim_3": ring(y1 + R8[2], y1 + R8[2] + t)}


GAP_IN = 2 * SHIM[2] - (DEEP - R8[2])  # knuckle face to the hub's face: 1.6 mm
GRIP = GAP_IN + WIDTH + SHIM[2] - (DEEP - R8[2])  # knuckle face to the bolt head


if __name__ == "__main__":
    import time
    for f in (tyre, hub, valve):
        t = time.time()
        s = f()
        b = s.bounding_box()
        print(f.__name__, s.is_valid, round(s.volume / 1000, 1), "cm3", [round(v, 1) for v in b.min], [round(v, 1) for v in b.max], len(s.solids()), round(time.time() - t, 1), "s")
    print("gap", GAP_IN, "grip", GRIP, "tube", TUBE_L)
