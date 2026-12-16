FeatureScript 3132;
import(path : "onshape/std/common.fs", version : "3132.0");

// Campus Rover v4.4: parametric rebuild of the parts you tune before printing.
// Coordinates follow rover_v4.py: x forward, y left, z up, origin on the ground under the body centre, mm.
// Each feature builds named parts in place (so the STEP-imported reference parts line up) and adds the
// mate connectors the assembly mates use.

// ---------------------------------------------------------------- fixed layout (rover_v4.py)
const RAIL_BOT = 129.0625;
const RAIL_Y = 224.5;
const Z0 = 149.0625;              // floor sheet / top of rails
const CP = 4;
const BW = 490;
const CROSS_X = [-280, -130, 60, 305];

const DRIVE_X = 220;
const TIRE_Y = 278;
const WHEEL_D = 158.7;

// front steering
const FW_D = 152.4;
const AX_R = 6.35;
const KP_X = 220;
const KP_Y = 266;
const FW_S = 50;
const KN_Z = [56.6, 97.4];
const EAR_LO = [42, 55];
const EAR_HI = [99, 112];
const BEAM_FX = 190;
const BEAM_FZ = 95;
const BEAM_FL = 472;
const ROD_Z = 118;
const SV_X = 220;
const SV_Y = 204;
const SV_Z0 = 62;
const LINK_Z = 51;
const C_HUB_BOLTS = [204, 226];

// rear drive (built as the v4.2 front-left corner, then turned round to the back)
const PIV_X = 290;
const PIV_Z = 102;
const PIV_Y = [196, 204, 238, 246];
const ARM_TOP = 96;
const SHK_Y = 186;
const SHK_L = [195, 186, 85];
const SHK_TILT = 10;

const PLA = 1.24 * 0.55;

// ---------------------------------------------------------------- tiny CSG builder
function V(x, y, z) returns Vector
{
    return vector(x, y, z) * millimeter;
}

function inc(B is map) returns number
{
    B.n[] = B.n[] + 1;
    return B.n[];
}

function newB(id is Id) returns map
{
    return { "id" : id, "n" : new box(0) };
}

function bodyOf(B is map) returns Query
{
    return qCreatedBy(B.id, EntityType.BODY);
}

// Every step lives under its own id (B.id + "sN"), so each parent id's operations stay contiguous.
// add a shape (made by f under the id it is given) and union it into the part
function addS(context is Context, B is map, f is function)
{
    const sid = B.id + ("s" ~ inc(B));
    f(context, sid + "shape");
    if (size(evaluateQuery(context, bodyOf(B))) > 1)
        opBoolean(context, sid + "bool", { "tools" : bodyOf(B), "operationType" : BooleanOperationType.UNION });
}

// cut a shape (made by f) out of the part
function cutS(context is Context, B is map, f is function)
{
    const sid = B.id + ("s" ~ inc(B));
    f(context, sid + "shape");
    const tool = qCreatedBy(sid + "shape", EntityType.BODY);
    opBoolean(context, sid + "bool", { "targets" : qSubtraction(bodyOf(B), tool), "tools" : tool,
                "operationType" : BooleanOperationType.SUBTRACTION });
}

function bx(x0, x1, y0, y1, z0, z1) returns function
{
    return function(context is Context, id is Id)
        {
            fCuboid(context, id, { "corner1" : V(x0, y0, z0), "corner2" : V(x1, y1, z1) });
        };
}

// box with its edges parallel to dir filleted (optionally only the ones farthest along `side`)
function bxF(x0, x1, y0, y1, z0, z1, dir is Vector, side, r) returns function
{
    return function(context is Context, id is Id)
        {
            fCuboid(context, id + "b", { "corner1" : V(x0, y0, z0), "corner2" : V(x1, y1, z1) });
            var e = qParallelEdges(qCreatedBy(id + "b", EntityType.EDGE), dir);
            if (side != undefined)
                e = qFarthestAlong(e, side);
            opFillet(context, id + "f", { "entities" : e, "radius" : r * millimeter });
        };
}

function cyl(r, h, base is array, d is array) returns function
{
    return function(context is Context, id is Id)
        {
            const b = vector(base[0], base[1], base[2]);
            const dv = vector(d[0], d[1], d[2]);
            fCylinder(context, id, { "bottomCenter" : b * millimeter, "topCenter" : (b + dv * h) * millimeter, "radius" : r * millimeter });
        };
}

// polygon in a plane (origin, normal, x), extruded `depth` along extDir
function prism(origin is array, normal is Vector, xdir is Vector, pts is array, extDir is Vector, depth) returns function
{
    return function(context is Context, id is Id)
        {
            const sk = newSketchOnPlane(context, id + "sk", { "sketchPlane" : plane(V(origin[0], origin[1], origin[2]), normal, xdir) });
            var p = [];
            for (var q in pts)
                p = append(p, vector(q[0], q[1]) * millimeter);
            p = append(p, p[0]);
            skPolyline(sk, "pl", { "points" : p });
            skSolve(sk);
            opExtrude(context, id + "ex", { "entities" : qSketchRegion(id + "sk"), "direction" : extDir,
                        "endBound" : BoundingType.BLIND, "endDepth" : depth * millimeter });
            opDeleteBodies(context, id + "del", { "entities" : qCreatedBy(id + "sk", EntityType.BODY) });
        };
}

// hexagonal prism (across flats af), first corner along xdir
function hexP(af, h, origin is array, normal is Vector, xdir is Vector) returns function
{
    return function(context is Context, id is Id)
        {
            const r = af / sqrt(3);
            const sk = newSketchOnPlane(context, id + "sk", { "sketchPlane" : plane(V(origin[0], origin[1], origin[2]), normal, xdir) });
            skRegularPolygon(sk, "hx", { "center" : vector(0, 0) * millimeter, "firstVertex" : vector(r, 0) * millimeter, "sides" : 6 });
            skSolve(sk);
            opExtrude(context, id + "ex", { "entities" : qSketchRegion(id + "sk"), "direction" : normal,
                        "endBound" : BoundingType.BLIND, "endDepth" : h * millimeter });
            opDeleteBodies(context, id + "del", { "entities" : qCreatedBy(id + "sk", EntityType.BODY) });
        };
}

function hexZ(af, h, base is array) returns function
{
    return hexP(af, h, base, Z_DIRECTION, X_DIRECTION);
}

// a sub-part (its own adds and cuts) to be unioned in as one shape
function sub(steps is function) returns function
{
    return function(context is Context, id is Id)
        {
            steps(context, newB(id));
        };
}

function finish(context is Context, q is Query, name is string, col is array, matName is string, dens)
{
    setProperty(context, { "entities" : q, "propertyType" : PropertyType.NAME, "value" : name });
    setProperty(context, { "entities" : q, "propertyType" : PropertyType.APPEARANCE, "value" : color(col[0], col[1], col[2]) });
    setProperty(context, { "entities" : q, "propertyType" : PropertyType.MATERIAL, "value" : material(matName, dens * gram / centimeter ^ 3) });
}

function copyT(context is Context, id is Id, q is Query, tr is Transform) returns Query
{
    opPattern(context, id, { "entities" : q, "transforms" : [tr], "instanceNames" : ["c"] });
    return qCreatedBy(id, EntityType.BODY);
}

function mirXZ() returns Transform
{
    return mirrorAcross(plane(V(0, 0, 0), Y_DIRECTION));
}

function mirYZ() returns Transform
{
    return mirrorAcross(plane(V(0, 0, 0), X_DIRECTION));
}

function rotZ180() returns Transform
{
    return rotationAround(line(V(0, 0, 0), Z_DIRECTION), 180 * degree);
}

// mate connector owned by a part, named "<part>.<label>"
function mc(context is Context, id is Id, owner is Query, label is string, o is array, xa is array, za is array)
{
    opMateConnector(context, id, { "coordSystem" : coordSystem(V(o[0], o[1], o[2]), vector(xa[0], xa[1], xa[2]), vector(za[0], za[1], za[2])),
                "owner" : owner });
    try silent
    {
        setProperty(context, { "entities" : qCreatedBy(id, EntityType.BODY), "propertyType" : PropertyType.NAME, "value" : label });
    }
}

const CHAR = [0.20, 0.21, 0.23];
const GREEN = [0.10, 0.55, 0.42];
const ALU = [0.72, 0.74, 0.77];
const STEEL = [0.55, 0.56, 0.58];
const SHOCKRED = [0.78, 0.20, 0.16];

// ================================================================ FRONT STEERING
annotation { "Feature Type Name" : "Rover front steering",
        "Feature Type Description" : "Knuckles, C-hubs, servo horns, pushrods, pivot hub and rod supports for the v4.4 car steering, with their mate connectors." }
export const roverSteering = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Horn = knuckle arm length (ARM_R)" }
        isLength(definition.armR, { (millimeter) : [10, 30, 60] } as LengthBoundSpec);
        annotation { "Name" : "Front wheel hub length (FW_HUB)" }
        isLength(definition.fwHub, { (millimeter) : [30, 63.5, 85] } as LengthBoundSpec);
        annotation { "Name" : "Steer stop, inside (left wheel, + = left)" }
        isAngle(definition.limIn, { (degree) : [20, 43, 50] } as AngleBoundSpec);
        annotation { "Name" : "Steer stop, outside" }
        isAngle(definition.limOut, { (degree) : [10, 26.5, 45] } as AngleBoundSpec);
    }
    {
        const ARM_R = definition.armR / millimeter;
        const FW_HUB = definition.fwHub / millimeter;
        const LIM_IN = definition.limIn / degree;
        const LIM_OUT = definition.limOut / degree;
        const FW_Y = KP_Y + FW_S;
        const FW_Z = FW_D / 2;
        const FW_LO = KP_Y - 14;
        const z0 = KN_Z[0];
        const z1 = KN_Z[1];

        // ---- knuckle (left)
        const K = newB(id + "knL");
        addS(context, K, cyl(14, z1 - z0, [KP_X, KP_Y, z0], [0, 0, 1]));
        addS(context, K, bxF(KP_X - 12, KP_X + 12, KP_Y, FW_Y - FW_HUB / 2, z0, z1, Z_DIRECTION, undefined, 4));
        addS(context, K, sub(function(context is Context, S is map)
                {
                    addS(context, S, bx(KP_X, KP_X + ARM_R, KP_Y - 6, KP_Y + 6, z0, z0 + 8));
                    addS(context, S, cyl(6, 8, [KP_X + ARM_R, KP_Y, z0], [0, 0, 1]));
                }));
        cutS(context, K, cyl(1.6, 20, [KP_X + ARM_R, KP_Y, z0 - 5], [0, 0, 1]));                  // M3 ball stud
        cutS(context, K, cyl(AX_R + 0.2, 80, [KP_X, FW_LO - 10, FW_Z], [0, 1, 0]));               // 1/2 in stub axle
        cutS(context, K, cyl(4.25, z1 - 82 + 1, [KP_X, KP_Y, 82], [0, 0, 1]));
        cutS(context, K, cyl(4.25, 69.5 - z0 + 1, [KP_X, KP_Y, z0 - 1], [0, 0, 1]));
        for (var zd in [[87, 1], [59.5, -1]])
        {
            const zn = zd[0];
            const dx = zd[1];
            cutS(context, K, hexZ(13.4, 6.8, [KP_X, KP_Y, zn]));
            cutS(context, K, bx(min(KP_X, KP_X + 30 * dx), max(KP_X, KP_X + 30 * dx), KP_Y - 6.7, KP_Y + 6.7, zn, zn + 6.8));
        }

        // ---- C-hub (left)
        const H = newB(id + "chL");
        for (var ear in [EAR_LO, EAR_HI])
        {
            const e0 = ear[0];
            const e1 = ear[1];
            addS(context, H, prism([0, 0, e0], Z_DIRECTION, X_DIRECTION, [[176, 198], [200, 198], [200, 240], [206, 250], [204, 270], [176, 252]], Z_DIRECTION, e1 - e0));
            addS(context, H, cyl(18, e1 - e0, [KP_X, KP_Y, e0], [0, 0, 1]));
        }
        addS(context, H, bx(176, 193, 198, 252, EAR_LO[0], EAR_HI[1]));                          // web behind the knuckle
        addS(context, H, bx(176, 204, 198, BEAM_FL / 2 + 2, BEAM_FZ - 14, BEAM_FZ + 14));         // clamp on the beam end
        addS(context, H, bx(202, 208, 186, 226, 72.5, BEAM_FZ + 14));                              // servo cradle
        addS(context, H, bx(202, 262, 186, 226, 72.5, 78.5));
        cutS(context, H, bx(SV_X - 10.4, SV_X + 30.4, SV_Y - 10.4, SV_Y + 10.4, 60, 79));
        for (var xx in [SV_X - 13.5, SV_X + 33.5])
            for (var dy in [-5, 5])
                cutS(context, H, cyl(1.25, 12, [xx, SV_Y + dy, 70], [0, 0, 1]));                   // M3 self-tap
        for (var ang in [LIM_IN + 21.8, -LIM_OUT - 21.8])                                          // horn stops
            addS(context, H, cyl(3, 78.5 - 57, [SV_X + 20 * cos(ang * degree), SV_Y + 20 * sin(ang * degree), 57], [0, 0, 1]));
        cutS(context, H, bx(BEAM_FX - 10.2, BEAM_FX + 10.2, 190, BEAM_FL / 2 + 0.2, BEAM_FZ - 10.2, BEAM_FZ + 10.2));
        cutS(context, H, cyl(2.75, 10, [BEAM_FX, C_HUB_BOLTS[0], BEAM_FZ + 6], [0, 0, 1]));
        cutS(context, H, cyl(2.75, 10, [172, C_HUB_BOLTS[1], BEAM_FZ], [1, 0, 0]));
        cutS(context, H, cyl(4.5, 200, [KP_X, KP_Y, 0], [0, 0, 1]));
        cutS(context, H, cyl(11.05, 7.1, [KP_X, KP_Y, EAR_LO[1] - 7], [0, 0, 1]));
        cutS(context, H, cyl(8, 7, [KP_X, KP_Y, EAR_LO[0] - 1], [0, 0, 1]));
        cutS(context, H, cyl(11.05, 7.1, [KP_X, KP_Y, EAR_HI[0] - 0.1], [0, 0, 1]));
        cutS(context, H, cyl(8, 7, [KP_X, KP_Y, EAR_HI[1] - 6], [0, 0, 1]));

        // ---- servo horn (left), MKS X8 arm, straight ahead
        const R = newB(id + "hnL");
        addS(context, R, cyl(8, 5, [SV_X, SV_Y, SV_Z0 - 5], [0, 0, 1]));
        addS(context, R, prism([SV_X, SV_Y, SV_Z0 - 5], Z_DIRECTION, X_DIRECTION, [[0, -5], [ARM_R, -4], [ARM_R, 4], [0, 5]], Z_DIRECTION, 3.5));
        addS(context, R, cyl(4, 3.5, [SV_X + ARM_R, SV_Y, SV_Z0 - 5], [0, 0, 1]));
        cutS(context, R, cyl(1.6, 10, [SV_X + ARM_R, SV_Y, SV_Z0 - 7], [0, 0, 1]));                   // M3 hole for the ball stud

        // ---- pushrod (left): M3 rod + two ball links, 62 mm between ball centres
        const P = newB(id + "prL");
        const px = KP_X + ARM_R;
        addS(context, P, cyl(1.5, KP_Y - SV_Y, [px, SV_Y, LINK_Z], [0, 1, 0]));
        for (var yy in [SV_Y, KP_Y])
        {
            addS(context, P, cyl(5.5, 9, [px, yy, LINK_Z - 4.5], [0, 0, 1]));
            addS(context, P, cyl(1.5, yy == KP_Y ? 56 - LINK_Z + 1 : 57 - LINK_Z, [px, yy, LINK_Z], [0, 0, 1]));
        }

        // ---- pivot hub (centre)
        const PH = newB(id + "phub");
        addS(context, PH, bx(156, 224, -22, 22, 100, 136));
        addS(context, PH, bx(176, 204, -22, 22, BEAM_FZ - 14, 100));
        cutS(context, PH, bx(BEAM_FX - 10.2, BEAM_FX + 10.2, -30, 30, BEAM_FZ - 10.2, BEAM_FZ + 10.2));
        cutS(context, PH, cyl(6.6, 80, [150, 0, ROD_Z], [1, 0, 0]));
        for (var x0 in [155.9, 216])
            cutS(context, PH, cyl(14.05, 8.1, [x0, 0, ROD_Z], [1, 0, 0]));                          // 6001 bearings
        for (var yy in [-13, 13])
        {
            cutS(context, PH, cyl(2.75, 40, [BEAM_FX, yy, BEAM_FZ], [0, 0, 1]));
            cutS(context, PH, cyl(4.8, 20, [BEAM_FX, yy, 124], [0, 0, 1]));
        }

        // ---- rod supports under the battery and front cross rails
        var RS = {};
        for (var nx in [["rear", CROSS_X[2]], ["front", CROSS_X[3]]])
        {
            const xr = nx[1];
            const S = newB(id + ("rs" ~ nx[0]));
            addS(context, S, bxF(xr - 14, xr + 14, -24, 24, 104, RAIL_BOT, X_DIRECTION, -Z_DIRECTION, 6));
            cutS(context, S, cyl(6.1, 40, [xr - 20, 0, ROD_Z], [1, 0, 0]));
            for (var yy in [-17, 17])
            {
                cutS(context, S, cyl(2.75, 40, [xr, yy, 100], [0, 0, 1]));
                cutS(context, S, cyl(4.8, 11, [xr, yy, 103], [0, 0, 1]));
            }
            RS[nx[0]] = bodyOf(S);
        }

        // ---- right side = mirror image; names, colours, materials
        const kL = bodyOf(K);
        const hL = bodyOf(H);
        const rL = bodyOf(R);
        const pL = bodyOf(P);
        const kR = copyT(context, id + "knR", kL, mirXZ());
        const hR = copyT(context, id + "chR", hL, mirXZ());
        const rR = copyT(context, id + "hnR", rL, mirXZ());
        const pR = copyT(context, id + "prR", pL, mirXZ());
        finish(context, kL, "knuckle_left", CHAR, "PETG", 1.27 * 0.55 * 1.3);
        finish(context, kR, "knuckle_right", CHAR, "PETG", 1.27 * 0.55 * 1.3);
        finish(context, hL, "c_hub_left", CHAR, "PETG", 1.27 * 0.55 * 1.2);
        finish(context, hR, "c_hub_right", CHAR, "PETG", 1.27 * 0.55 * 1.2);
        finish(context, rL, "servo_horn_left", ALU, "Aluminum 6061", 2.7);
        finish(context, rR, "servo_horn_right", ALU, "Aluminum 6061", 2.7);
        finish(context, pL, "pushrod_left", STEEL, "Steel", 7.85 * 0.3);
        finish(context, pR, "pushrod_right", STEEL, "Steel", 7.85 * 0.3);
        finish(context, bodyOf(PH), "pivot_hub", CHAR, "PLA", PLA * 1.2);
        finish(context, RS["rear"], "rod_support_rear", CHAR, "PLA", PLA * 1.2);
        finish(context, RS["front"], "rod_support_front", CHAR, "PLA", PLA * 1.2);

        // ---- mate connectors: same world pose on both sides of every joint, so every mate reads 0 as designed
        const parts = [["left", 1, kL, hL, rL, pL], ["right", -1, kR, hR, rR, pR]];
        for (var s in parts)
        {
            const sd = s[0];
            const sg = s[1];
            const kpZ = (KN_Z[0] + KN_Z[1]) / 2;
            mc(context, id + ("mcK1" ~ sd), s[2], "kingpin", [KP_X, sg * KP_Y, kpZ], [1, 0, 0], [0, 0, 1]);
            mc(context, id + ("mcK2" ~ sd), s[3], "kingpin", [KP_X, sg * KP_Y, kpZ], [1, 0, 0], [0, 0, 1]);
            mc(context, id + ("mcW" ~ sd), s[2], "wheel_axle", [KP_X, sg * FW_Y, FW_Z], [1, 0, 0], [0, 1, 0]);
            mc(context, id + ("mcS1" ~ sd), s[4], "servo_spline", [SV_X, sg * SV_Y, SV_Z0], [1, 0, 0], [0, 0, 1]);
            mc(context, id + ("mcS2" ~ sd), s[3], "servo_spline", [SV_X, sg * SV_Y, SV_Z0], [1, 0, 0], [0, 0, 1]);
            mc(context, id + ("mcB1" ~ sd), s[4], "ball", [SV_X + ARM_R, sg * SV_Y, LINK_Z], [1, 0, 0], [0, 0, 1]);
            mc(context, id + ("mcB2" ~ sd), s[5], "ball_horn", [SV_X + ARM_R, sg * SV_Y, LINK_Z], [1, 0, 0], [0, 0, 1]);
            mc(context, id + ("mcB3" ~ sd), s[5], "ball_knuckle", [KP_X + ARM_R, sg * KP_Y, LINK_Z], [1, 0, 0], [0, 0, 1]);
            mc(context, id + ("mcB4" ~ sd), s[2], "ball", [KP_X + ARM_R, sg * KP_Y, LINK_Z], [1, 0, 0], [0, 0, 1]);
        }
        mc(context, id + "mcRoll1", bodyOf(PH), "roll_axis", [BEAM_FX, 0, ROD_Z], [0, 1, 0], [1, 0, 0]);
        mc(context, id + "mcRoll2", RS["front"], "roll_axis", [BEAM_FX, 0, ROD_Z], [0, 1, 0], [1, 0, 0]);
    });

// ================================================================ REAR DRIVE
annotation { "Feature Type Name" : "Rover rear drive",
        "Feature Type Description" : "Rear swing arms, axle clamp caps, pivot brackets, shock towers (all four) and two-piece coil-overs, with their mate connectors." }
export const roverRearDrive = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Hub motor axle flats (1 = D, 2 = double-D)" }
        isInteger(definition.axleFlats, { (unitless) : [1, 1, 2] } as IntegerBoundSpec);
        annotation { "Name" : "Axle size across the flat(s) (AXLE_ACROSS_FLAT)" }
        isLength(definition.acrossFlat, { (millimeter) : [6, 13, 20] } as LengthBoundSpec);
        annotation { "Name" : "Axle diameter (AXLE_D)" }
        isLength(definition.axleD, { (millimeter) : [8, 16, 22] } as LengthBoundSpec);
        annotation { "Name" : "Axle fit clearance (AXLE_FIT)" }
        isLength(definition.axleFit, { (millimeter) : [0, 0.15, 1] } as LengthBoundSpec);
        annotation { "Name" : "Shock eye to eye, fully extended (SHK_LEN)" }
        isLength(definition.shkLen, { (millimeter) : [110, 140, 170] } as LengthBoundSpec);
        annotation { "Name" : "Shock stroke (SHK_STROKE)" }
        isLength(definition.shkStroke, { (millimeter) : [20, 40, 60] } as LengthBoundSpec);
    }
    {
        const FLATS = definition.axleFlats;
        const ACROSS = definition.acrossFlat / millimeter;
        const AXLE_D = definition.axleD / millimeter;
        const FIT = definition.axleFit / millimeter;
        const SHK_LEN = definition.shkLen / millimeter;
        const SHK_STROKE = definition.shkStroke / millimeter;
        const SHK_RIDE = SHK_LEN - 10;
        const AXLE_Z = WHEEL_D / 2;
        const CL_Y0 = TIRE_Y - 73;
        const CL_Y1 = TIRE_Y - 34;
        const CLAMP_X0 = DRIVE_X - 30;
        const CLAMP_X1 = DRIVE_X + 30;
        const CAP_Z0 = AXLE_Z - AXLE_D / 2 - 10;
        const THRU = [[DRIVE_X - 19, CL_Y0 + 7], [DRIVE_X + 19, CL_Y0 + 7], [DRIVE_X - 19, CL_Y1 - 7], [DRIVE_X + 19, CL_Y1 - 7]];
        const dU = [-sin(SHK_TILT * degree), 0, cos(SHK_TILT * degree)];
        const SHK_U = [SHK_L[0] + SHK_RIDE * dU[0], SHK_Y, SHK_L[2] + SHK_RIDE * dU[2]];

        // D-shaped (or double-D) axle seat, as a cutting tool
        const axleD = function(y0, y1)
            {
                return function(context is Context, id is Id)
                    {
                        const r = AXLE_D / 2 + FIT;
                        cyl(r, y1 - y0, [DRIVE_X, y0, AXLE_Z], [0, 1, 0])(context, id + "c");
                        var za = AXLE_Z - 20;
                        var zb = AXLE_Z - AXLE_D / 2 + ACROSS + FIT;
                        if (FLATS == 2)
                        {
                            za = AXLE_Z - ACROSS / 2 - FIT;
                            zb = AXLE_Z + ACROSS / 2 + FIT;
                        }
                        bx(DRIVE_X - 20, DRIVE_X + 20, y0 - 1, y1 + 1, za, zb)(context, id + "b");
                        opBoolean(context, id + "i", { "tools" : qCreatedBy(id, EntityType.BODY), "operationType" : BooleanOperationType.INTERSECTION });
                    };
            };

        // ---- swing arm (front-left frame)
        const A = newB(id + "arm");
        const y0 = PIV_Y[1];
        const y1 = PIV_Y[2];
        addS(context, A, prism([0, y0, 0], -Y_DIRECTION, X_DIRECTION,
                    [[CLAMP_X0, AXLE_Z], [CLAMP_X1, AXLE_Z], [PIV_X + 4, PIV_Z - 16], [PIV_X + 14, PIV_Z], [PIV_X, PIV_Z + 16], [CLAMP_X1, ARM_TOP], [CLAMP_X0, ARM_TOP]],
                    Y_DIRECTION, y1 - y0));
        addS(context, A, cyl(16, y1 - y0, [PIV_X, y0, PIV_Z], [0, 1, 0]));
        addS(context, A, bxF(CLAMP_X0, CLAMP_X1, CL_Y0, CL_Y1, AXLE_Z, ARM_TOP, Z_DIRECTION, undefined, 4));
        addS(context, A, sub(function(context is Context, S is map)
                {
                    addS(context, S, bx(SHK_L[0] - 12, SHK_L[0] + 12, SHK_Y - 9, PIV_Y[1] + 0.5, SHK_L[2] - 10, SHK_L[2] + 7));
                    cutS(context, S, bx(SHK_L[0] - 9, SHK_L[0] + 9, SHK_Y - 4, SHK_Y + 4, SHK_L[2] - 6, SHK_L[2] + 8));
                    cutS(context, S, cyl(1.7, 30, [SHK_L[0], SHK_Y - 15, SHK_L[2]], [0, 1, 0]));
                    // v4.4 Onshape check: 10 x 6 mm chamfer on the lug's outer top edge, or the shock's lower spring
                    // cup hits the lug from about 9 mm of wheel bump (the arm swings faster than the shock tilts)
                    cutS(context, S, prism([0, SHK_Y - 14, 0], -Y_DIRECTION, X_DIRECTION,
                                [[SHK_L[0] - 12.5, SHK_L[2] + 7.5], [SHK_L[0] - 12.5, SHK_L[2] + 1], [SHK_L[0] - 2, SHK_L[2] + 7.5]], Y_DIRECTION, 28));
                }));
        cutS(context, A, axleD(CL_Y0 - 1, CL_Y1 + 1));
        for (var t in THRU)
            cutS(context, A, cyl(3.3, ARM_TOP - AXLE_Z + 3, [t[0], t[1], AXLE_Z - 2], [0, 0, 1]));
        for (var t in THRU)
            cutS(context, A, hexZ(10.3, 6.5, [t[0], t[1], ARM_TOP - 6]));
        cutS(context, A, cyl(4.25, 60, [PIV_X, y0 - 5, PIV_Z], [0, 1, 0]));
        for (var yb in [y0 - 0.1, y1 - 7])
            cutS(context, A, cyl(11.05, 7.1, [PIV_X, yb, PIV_Z], [0, 1, 0]));

        // ---- axle clamp cap
        const C = newB(id + "cap");
        addS(context, C, bxF(DRIVE_X - 30, DRIVE_X + 30, CL_Y0, CL_Y1, CAP_Z0, AXLE_Z - 0.5, Z_DIRECTION, undefined, 4));
        cutS(context, C, axleD(CL_Y0 - 1, CL_Y1 + 1));
        for (var t in THRU)
            cutS(context, C, cyl(3.3, AXLE_Z - CAP_Z0 + 2, [t[0], t[1], CAP_Z0 - 1], [0, 0, 1]));
        for (var t in THRU)
            cutS(context, C, cyl(5.75, 6, [t[0], t[1], CAP_Z0 - 1], [0, 0, 1]));

        // ---- pivot bracket
        const PB = newB(id + "pvb");
        const yi0 = PIV_Y[0];
        const yi1 = PIV_Y[1] - 0.5;
        const yo0 = PIV_Y[2] + 0.5;
        const yo1 = PIV_Y[3];
        addS(context, PB, bx(PIV_X - 28, PIV_X + 22, yi0, yo1, RAIL_BOT - 8, RAIL_BOT));
        for (var c in [[yi0, yi1], [yo0, yo1]])
            addS(context, PB, bxF(PIV_X - 20, PIV_X + 20, c[0], c[1], PIV_Z - 18, RAIL_BOT, Y_DIRECTION, -Z_DIRECTION, 10));
        cutS(context, PB, cyl(4.25, 60, [PIV_X, yi0 - 5, PIV_Z], [0, 1, 0]));
        cutS(context, PB, hexP(13.2, 7, [PIV_X, yo1 - 6.5, PIV_Z], Y_DIRECTION, X_DIRECTION));          // captive M8 nut
        for (var xx in [PIV_X - 18, PIV_X + 12])
            cutS(context, PB, cyl(2.75, 20, [xx, RAIL_Y, RAIL_BOT - 15], [0, 0, 1]));

        // ---- shock tower
        const T = newB(id + "twr");
        const ux = SHK_U[0];
        const uz = SHK_U[2];
        addS(context, T, bx(140, 205, SHK_Y + 15, BW / 2 - CP - 1, Z0 + CP, Z0 + CP + 6));
        addS(context, T, bx(140, 205, SHK_Y + 15, SHK_Y + 21, Z0 + CP, 242));
        addS(context, T, bx(140, 205, SHK_Y - 21, SHK_Y - 15, Z0 + CP + 30, 242));
        addS(context, T, bx(140, 146, SHK_Y - 21, SHK_Y + 21, Z0 + CP + 30, 242));
        addS(context, T, bx(140, 230, SHK_Y - 21, SHK_Y + 21, 236, 242));
        for (var c in [[SHK_Y - 10, SHK_Y - 4.2], [SHK_Y + 4.2, SHK_Y + 15]])
            addS(context, T, bx(ux - 12, ux + 12, c[0], c[1], uz - 5.5, 242));
        cutS(context, T, cyl(1.7, 50, [ux, SHK_Y - 25, uz], [0, 1, 0]));
        for (var xx in [152, 192])
            cutS(context, T, cyl(2.75, 20, [xx, RAIL_Y, Z0], [0, 0, 1]));
        cutS(context, T, cyl(2.75, 20, [210, SHK_Y - 14, 230], [0, 0, 1]));
        cutS(context, T, cyl(5, 12, [ux, SHK_Y - 24, uz], [0, 1, 0]));

        // ---- coil-over in two pieces: body (upper eye) and shaft (lower eye), so it can stroke
        const Lb = SHK_LEN - SHK_STROKE - 22;              // body length below the upper eye boss
        const Ls = SHK_LEN - 8 - Lb;                       // shaft stays 10 mm inside the body at full extension
        const dn = [-dU[0], 0, -dU[2]];                    // unit vector, upper eye -> lower eye
        const SB = newB(id + "shb");
        addS(context, SB, cyl(5, 7.6, [ux, SHK_Y - 3.8, uz], [0, 1, 0]));
        addS(context, SB, cyl(3.4, 11, [ux, SHK_Y, uz], dn));                                       // neck: eye into the body
        addS(context, SB, cyl(13, Lb, [ux + 9 * dn[0], SHK_Y, uz + 9 * dn[2]], dn));
        cutS(context, SB, cyl(2.1, Lb - 5, [ux + (15 + 0.01) * dn[0], SHK_Y, uz + (15 + 0.01) * dn[2]], dn));
        cutS(context, SB, cyl(1.55, 10, [ux, SHK_Y - 5, uz], [0, 1, 0]));                            // 3 mm eye hole
        const SS = newB(id + "shs");
        const lx = SHK_L[0];
        const lz = SHK_L[2];
        addS(context, SS, cyl(5, 7.6, [lx, SHK_Y - 3.8, lz], [0, 1, 0]));
        addS(context, SS, cyl(3, 11, [lx, SHK_Y, lz], dU));                                         // neck: eye up into the shaft
        addS(context, SS, cyl(1.75, Ls, [lx + 9 * dU[0], SHK_Y, lz + 9 * dU[2]], dU));
        addS(context, SS, cyl(13, 2, [lx + 9 * dU[0], SHK_Y, lz + 9 * dU[2]], dU));
        cutS(context, SS, cyl(1.55, 10, [lx, SHK_Y - 5, lz], [0, 1, 0]));                            // 3 mm eye hole

        // ---- place: rear-left = mirror front to back, rear-right = turned 180 deg; front towers stay as deck-beam seats
        const masters = [["swing_arm_rear", bodyOf(A), CHAR, "PETG", 1.27 * 0.55 * 1.25],
                ["clamp_cap_rear", bodyOf(C), CHAR, "PETG", 1.27 * 0.55],
                ["pivot_bracket_rear", bodyOf(PB), CHAR, "PLA", PLA],
                ["shock_tower_rear", bodyOf(T), GREEN, "PLA", PLA],
                ["shock_body_rear", bodyOf(SB), SHOCKRED, "Aluminum 6061", 1.2],
                ["shock_shaft_rear", bodyOf(SS), STEEL, "Steel", 2.0]];
        var P = {};
        var k = 0;
        for (var m in masters)
        {
            k += 1;
            const qL = copyT(context, id + ("L" ~ k), m[1], mirYZ());
            const qR = copyT(context, id + ("R" ~ k), m[1], rotZ180());
            finish(context, qL, m[0] ~ "_left", m[2], m[3], m[4]);
            finish(context, qR, m[0] ~ "_right", m[2], m[3], m[4]);
            P[m[0] ~ "_left"] = qL;
            P[m[0] ~ "_right"] = qR;
        }
        const tfl = copyT(context, id + "TFL", bodyOf(T), identityTransform());
        const tfr = copyT(context, id + "TFR", bodyOf(T), mirXZ());
        finish(context, tfl, "shock_tower_front_left", GREEN, "PLA", PLA);
        finish(context, tfr, "shock_tower_front_right", GREEN, "PLA", PLA);
        opDeleteBodies(context, id + "delMasters", { "entities" : qUnion([bodyOf(A), bodyOf(C), bodyOf(PB), bodyOf(T), bodyOf(SB), bodyOf(SS)]) });

        // ---- mate connectors (rear corners: x is negated)
        for (var s in [["left", 1], ["right", -1]])
        {
            const sd = s[0];
            const sg = s[1];
            const arm = P["swing_arm_rear_" ~ sd];
            const pivY = sg * (PIV_Y[1] + PIV_Y[2]) / 2;
            mc(context, id + ("mP1" ~ sd), arm, "pivot", [-PIV_X, pivY, PIV_Z], [1, 0, 0], [0, 1, 0]);
            mc(context, id + ("mP2" ~ sd), P["pivot_bracket_rear_" ~ sd], "pivot", [-PIV_X, pivY, PIV_Z], [1, 0, 0], [0, 1, 0]);
            mc(context, id + ("mAx" ~ sd), arm, "hub_axle", [-DRIVE_X, sg * TIRE_Y, AXLE_Z], [1, 0, 0], [0, 1, 0]);
            mc(context, id + ("mLo1" ~ sd), arm, "shock_lower_eye", [-SHK_L[0], sg * SHK_Y, SHK_L[2]], [1, 0, 0], [0, 1, 0]);
            mc(context, id + ("mLo2" ~ sd), P["shock_shaft_rear_" ~ sd], "lower_eye", [-SHK_L[0], sg * SHK_Y, SHK_L[2]], [1, 0, 0], [0, 1, 0]);
            mc(context, id + ("mUp1" ~ sd), P["shock_tower_rear_" ~ sd], "shock_upper_eye", [-ux, sg * SHK_Y, uz], [1, 0, 0], [0, 1, 0]);
            mc(context, id + ("mUp2" ~ sd), P["shock_body_rear_" ~ sd], "upper_eye", [-ux, sg * SHK_Y, uz], [1, 0, 0], [0, 1, 0]);
            // stroke axis: at the upper eye, z pointing down the shock toward the lower eye (rear frame: x negated)
            const za = [-dn[0], 0, dn[2]];
            mc(context, id + ("mSl1" ~ sd), P["shock_body_rear_" ~ sd], "stroke", [-ux, sg * SHK_Y, uz], [0, 1, 0], za);
            mc(context, id + ("mSl2" ~ sd), P["shock_shaft_rear_" ~ sd], "stroke", [-ux, sg * SHK_Y, uz], [0, 1, 0], za);
        }
    });

// ================================================================ CONNECTORS ON THE IMPORTED (STEP) PARTS
// part (for reference), connector label, origin, x axis, z axis, a point inside that part (parts are found by
// that point: imported part names are applied after regeneration, so a feature cannot look them up)
const IMPORTED_JOINTS = [
        ["hub_motor_rear_left_big", "axle", [-220, 278, 79.35], [1, 0, 0], [0, 1, 0], [-220.0, 278.0, 79.35]],
        ["hub_motor_rear_left_small", "axle", [-220, 278, 79.35], [1, 0, 0], [0, 1, 0], [-215.615, 216.746, 81.766]],
        ["hub_motor_rear_right_big", "axle", [-220, -278, 79.35], [1, 0, 0], [0, 1, 0], [-220.0, -278.0, 79.35]],
        ["hub_motor_rear_right_small", "axle", [-220, -278, 79.35], [1, 0, 0], [0, 1, 0], [-215.234, -248.329, 73.278]],
        ["front_wheel_left", "axle", [220, 316, 76.2], [1, 0, 0], [0, 1, 0], [230.836, 315.774, 52.771]],
        ["front_wheel_right", "axle", [220, -316, 76.2], [1, 0, 0], [0, 1, 0], [240.463, -302.3, 93.934]],
        ["hinge_tub_left", "hinge", [-357, 90, 355], [1, 0, 0], [0, 1, 0], [-361.11, 94.776, 357.295]],
        ["hood_hinge_left", "hinge", [-357, 90, 355], [1, 0, 0], [0, 1, 0], [-348.906, 79.561, 378.169]],
        ["bumper_block_left", "guide", [352, 150, 100], [0, 1, 0], [1, 0, 0], [319.0, 150.0, 107.031]],
        ["bumper_bar_left", "guide", [352, 150, 100], [0, 1, 0], [1, 0, 0], [362.0, 105.0, 100.0]],
        ["inlet_rain_hood", "flap_pin", [-380, 75, 245], [1, 0, 0], [0, 1, 0], [-383.507, 90.143, 251.825]],
        ["inlet_flap", "flap_pin", [-380, 75, 245], [1, 0, 0], [0, 1, 0], [-383.074, 45.742, 230.122]],
        ["deck_beam_2", "bin_lift", [-130, 0, 262], [1, 0, 0], [0, 0, 1], [-138.054, 53.0, 242.419]],
        ["bin_deck", "bin_lift", [-130, 0, 262], [1, 0, 0], [0, 0, 1], [0.0, 0.0, 264.0]]];

annotation { "Feature Type Name" : "Rover joint connectors",
        "Feature Type Description" : "Mate connectors on the imported (STEP) parts at the rover's joint axes: hub motors, front wheels, hood hinge, bumper, inlet flap, cargo bin." }
export const roverConnectors = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Name the connectors", "Default" : true }
        definition.nameThem is boolean;
    }
    {
        try
        {
            connectorsBody(context, id, definition);
        }
        catch (e)
        {
            throw regenError("Connectors: " ~ toString(e));
        }
    });

function connectorsBody(context is Context, id is Id, definition is map)
{
    const solids = qBodyType(qEverything(EntityType.BODY), BodyType.SOLID);
    var k = 0;
    for (var j in IMPORTED_JOINTS)
    {
        k += 1;
        const found = evaluateQuery(context, qContainsPoint(solids, V(j[5][0], j[5][1], j[5][2])));
        if (size(found) != 1)
            reportFeatureWarning(context, id, "Connector skipped, part not found: " ~ j[0]);
        else
            mc(context, id + ("j" ~ k), found[0], definition.nameThem ? j[1] : "", j[2], j[3], j[4]);
    }
}

// ================================================================ BALL BEARING (one part, inserted where needed)
annotation { "Feature Type Name" : "Ball bearing",
        "Feature Type Description" : "Deep groove ball bearing with shields, centred on the origin, axis along Z. Default 608ZZ (8 x 22 x 7)." }
export const roverBearing = defineFeature(function(context is Context, id is Id, definition is map)
    precondition
    {
        annotation { "Name" : "Designation" }
        definition.designation is string;
        annotation { "Name" : "Bore (d)" }
        isLength(definition.d, { (millimeter) : [1, 8, 100] } as LengthBoundSpec);
        annotation { "Name" : "Outside diameter (D)" }
        isLength(definition.od, { (millimeter) : [3, 22, 200] } as LengthBoundSpec);
        annotation { "Name" : "Width (B)" }
        isLength(definition.w, { (millimeter) : [1, 7, 60] } as LengthBoundSpec);
    }
    {
        const d = definition.d / millimeter;
        const D = definition.od / millimeter;
        const B = definition.w / millimeter;
        const ri = d / 2 + (D - d) * 0.14;          // inner race shoulder
        const ro = D / 2 - (D - d) * 0.14;          // outer race shoulder
        const Bb = newB(id + "brg");
        addS(context, Bb, cyl(D / 2, B, [0, 0, -B / 2], [0, 0, 1]));
        cutS(context, Bb, cyl(d / 2, B + 2, [0, 0, -B / 2 - 1], [0, 0, 1]));
        cutS(context, Bb, cyl(ro, 0.3, [0, 0, B / 2 - 0.3], [0, 0, 1]));             // shield recess, both faces
        cutS(context, Bb, cyl(ro, 0.3, [0, 0, -B / 2], [0, 0, 1]));
        addS(context, Bb, sub(function(context is Context, S is map)                       // the shields themselves, slightly proud of the recess floor
                {
                    addS(context, S, cyl(ro - 0.2, 0.2, [0, 0, B / 2 - 0.3], [0, 0, 1]));
                    cutS(context, S, cyl(ri, 1, [0, 0, B / 2 - 0.5], [0, 0, 1]));
                }));
        addS(context, Bb, sub(function(context is Context, S is map)
                {
                    addS(context, S, cyl(ro - 0.2, 0.2, [0, 0, -B / 2 + 0.1], [0, 0, 1]));
                    cutS(context, S, cyl(ri, 1, [0, 0, -B / 2 - 0.3], [0, 0, 1]));
                }));
        finish(context, bodyOf(Bb), definition.designation ~ " bearing", [0.62, 0.64, 0.67], "Steel", 7.85 * 0.75);
    });
