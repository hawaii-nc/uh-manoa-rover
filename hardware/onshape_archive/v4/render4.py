"""Render rover v4 STLs with VTK (run under xvfb-run)."""
import json, os, sys
import vtk
HERE = os.path.dirname(os.path.abspath(__file__))
META = json.load(open(os.path.join(HERE, "out", "parts.json")))
OUT = os.path.join(HERE, "out", "renders"); os.makedirs(OUT, exist_ok=True)

def scene(xray=(), hide=(), ground=True, xf=None, keep=None):
    ren = vtk.vtkRenderer(); ren.SetBackground(1, 1, 1)
    for p in META["parts"]:
        if any(h in p["name"] for h in hide): continue
        if keep is not None and not keep(p): continue
        r = vtk.vtkSTLReader(); r.SetFileName(os.path.join(HERE, "out", "stl", p["name"] + ".stl"))
        n = vtk.vtkPolyDataNormals(); n.SetInputConnection(r.GetOutputPort()); n.SetFeatureAngle(35)
        m = vtk.vtkPolyDataMapper(); m.SetInputConnection(n.GetOutputPort())
        a = vtk.vtkActor(); a.SetMapper(m); pr = a.GetProperty()
        if xf:
            t = xf(p)
            if t is not None: a.SetUserTransform(t)
        pr.SetColor(*p["rgba"][:3]); pr.SetSpecular(0.2); pr.SetSpecularPower(25)
        if any(x in p["name"] for x in xray): pr.SetOpacity(0.15)
        ren.AddActor(a)
    if ground:
        g = vtk.vtkCubeSource(); g.SetBounds(-2000, 2000, -2000, 2000, -2, 0)
        gm = vtk.vtkPolyDataMapper(); gm.SetInputConnection(g.GetOutputPort())
        ga = vtk.vtkActor(); ga.SetMapper(gm); ga.GetProperty().SetColor(0.92, 0.92, 0.91); ren.AddActor(ga)
    kit = vtk.vtkLightKit(); kit.SetKeyLightIntensity(0.95); kit.AddLightsToRenderer(ren)
    ren.UseFXAAOn()
    if xray: ren.SetUseDepthPeeling(1); ren.SetMaximumNumberOfPeels(8)
    return ren

def shoot(fname, pos, focal, up=(0, 0, 1), xray=(), hide=(), parallel=None, angle=28, size=(1400, 1000), ground=True, xf=None, keep=None):
    ren = scene(xray, hide, ground, xf, keep)
    cam = ren.GetActiveCamera(); cam.SetPosition(*pos); cam.SetFocalPoint(*focal); cam.SetViewUp(*up); cam.SetViewAngle(angle)
    if parallel: cam.ParallelProjectionOn(); cam.SetParallelScale(parallel)
    ren.ResetCameraClippingRange()
    rw = vtk.vtkRenderWindow(); rw.SetSize(*size); rw.SetMultiSamples(0); rw.AddRenderer(ren)
    if xray: rw.SetAlphaBitPlanes(1)
    rw.Render()
    w = vtk.vtkWindowToImageFilter(); w.SetInput(rw); w.Update()
    wr = vtk.vtkPNGWriter(); wr.SetFileName(os.path.join(OUT, fname)); wr.SetInputConnection(w.GetOutputPort()); wr.Write()
    print("wrote", fname)

V = sys.argv[1:] or ["hero", "rear", "side", "front", "top", "open", "hoodopen", "exploded", "cams", "corner", "frame"]
HOODISH = ("hood_", "cam_", "estop", "gps_", "keeper_")
ELEC = ("plate", "battery", "motor_driver", "raspberry", "regulator", "imu", "rf_", "level", "fuse", "gland", "esp32", "tracker", "usb_hub",
        "phone", "charger", "bay_fan", "fan_plate", "ac_inlet")
CARGO = ("bin_", "deck_beam", "deck_post", "rear_bridge")
if "hero" in V: shoot("hero.png", (2000, 1450, 1150), (0, 0, 280))
if "rear" in V: shoot("rear.png", (-1900, -1400, 1250), (0, 0, 280))
if "side" in V: shoot("side.png", (0, 3500, 300), (0, 0, 290), parallel=330)
if "front" in V: shoot("front.png", (3500, 0, 300), (0, 0, 290), parallel=330)
if "top" in V: shoot("top.png", (0, 0, 3500), (0, 0, 0), up=(1, 0, 0), parallel=420)
if "open" in V: shoot("open.png", (1100, 900, 1500), (-30, 0, 220), hide=HOODISH + ("latch", "keeper"), angle=32)
if "frame" in V: shoot("frame.png", (1300, 1000, 900), (0, 0, 120), hide=("tub_", "hood_", "cam_", "estop", "gps_", "hinge", "latch", "keeper", "fender", "former", "wall_clip", "floor") + ELEC, angle=30)
if "cams" in V: shoot("cams.png", (950, 520, 560), (300, 60, 450), angle=30)
if "corner" in V: shoot("corner.png", (700, 640, 760), (250, 150, 400), xray=("tub_band", "hood_band", "hood_lid", "floor_sheet", "hood_seam", "tub_splice"), angle=36)

def hood_open(p, deg=-72, hx=-357.0, hz=355.0):
    if not p["name"].startswith(HOODISH): return None
    t = vtk.vtkTransform(); t.PostMultiply(); t.Translate(-hx, 0, -hz); t.RotateY(deg); t.Translate(hx, 0, hz); return t
LIFT = {"tub_band": 0, "former_tub_bottom": 40, "former_tub_top": 120, "wall_clip": 20, "floor_sheet": -40, "tub_splice": 0,
        "hood_former": 260, "hood_seam": 230, "hood_band": 330, "hood_lid": 520, "hood_cap": 470, "hood_splice": 330}
def explode(p):
    n = p["name"]
    k = next((k for k in LIFT if n.startswith(k)), None)
    if k is None: return None
    cx, cy, cz = p["cg_mm"]; t = vtk.vtkTransform()
    spread = 0.0 if k in ("hood_lid", "floor_sheet") else 0.35
    t.Translate(cx * spread, cy * spread * 1.3, LIFT[k]); return t
if "hoodopen" in V: shoot("hoodopen.png", (1500, 1150, 900), (-60, 0, 330), xf=hood_open, angle=34)
if "exploded" in V: shoot("exploded.png", (1900, 1500, 1500), (0, 0, 520), xf=explode, hide=("cam_", "estop", "gps_", "latch", "keeper", "hinge", "fender", "hood_pod", "hood_stereo") + ELEC + CARGO + ("shock", "inlet"), angle=36)
if "bay" in V: shoot("bay.png", (1000, -800, 1250), (-20, 0, 200), hide=HOODISH + ("bin_", "latch", "keeper"), angle=34)
if "cargo" in V: shoot("cargo.png", (1300, -950, 1300), (-40, 0, 330), xf=hood_open, angle=34)
SUSP_KEEP = ("rail_", "bracket_", "swing_arm", "clamp_cap", "pivot_bracket", "shock", "hub_motor", "fender", "floor_sheet",
             "bumper", "gland", "phone", "tub_band")
if "susp" in V: shoot("susp.png", (380, -330, 170), (225, 215, 125), xray=("floor_sheet", "fender", "tub_band", "phone"),
                      keep=lambda p: p["cg_mm"][1] > 40 and p["name"].startswith(SUSP_KEEP), angle=36, ground=True)
if "inlet" in V: shoot("inlet.png", (-1100, 450, 520), (-340, 40, 230), angle=28)
if "hub" in V: shoot("hub.png", (-150, -300, 700), (-150, 200, 220), hide=HOODISH + ("tub_band_right", "former_tub_top"), angle=40, ground=False)
STEER_KEEP = ("rail_", "knuckle", "c_hub", "servo", "pushrod", "front_wheel", "stub_axle", "kingpin", "front_axle_beam", "pivot_",
              "rod_", "roll_stop", "floor_sheet", "tub_band", "bumper", "shock_tower_front", "gland_servo", "plate_servo", "fuse")
if "steer" in V: shoot("steer.png", (760, 640, 260), (230, 200, 95), xray=("floor_sheet", "tub_band"),
                       keep=lambda p: p["cg_mm"][0] > 20 and p["name"].startswith(STEER_KEEP), angle=34)
if "under" in V: shoot("under.png", (650, 450, -900), (60, 0, 110), up=(1, 0, 0), angle=40, ground=False)
if "steerfront" in V: shoot("steerfront.png", (2500, 0, 120), (0, 0, 120), parallel=230,
                            keep=lambda p: p["cg_mm"][0] > 20 and p["name"].startswith(STEER_KEEP), xray=("floor_sheet", "tub_band"))
import math as _m
_ST = META.get("steering", {})
def steer_xf(dl_deg, dr_deg):
    """VTK transforms that put the front wheels at the given angles (+ = steer left), linkage following."""
    kx, ky = _ST["kingpin"]; arm = _ST["arm_mm"]
    def f(p):
        n = p["name"]
        if n.endswith("_left"):
            s, dd = 1, dl_deg
        elif n.endswith("_right"):
            s, dd = -1, dr_deg
        else:
            return None
        t = vtk.vtkTransform(); t.PostMultiply()
        if n.startswith(("knuckle", "front_wheel", "stub_axle", "kingpin")):
            t.Translate(-kx, -s * ky, 0); t.RotateZ(dd); t.Translate(kx, s * ky, 0); return t
        if n.startswith("servo_horn"):
            t.Translate(-kx, -s * 204.0, 0); t.RotateZ(dd); t.Translate(kx, s * 204.0, 0); return t
        if n.startswith("pushrod"):
            a = _m.radians(dd); t.Translate(arm * (_m.cos(a) - 1), arm * _m.sin(a), 0); return t
        return None
    return f
if "lock" in V:
    xf = steer_xf(44.0, 24.0)
    shoot("lock_front.png", (1500, 1250, 700), (120, 0, 150), xf=xf, angle=30)
    shoot("lock_under.png", (520, 380, -620), (200, 120, 80), up=(1, 0, 0), xf=xf, angle=40, ground=False,
          keep=lambda p: p["cg_mm"][0] > 0)
    shoot("lock_top.png", (0, 0, 3500), (60, 0, 0), up=(1, 0, 0), parallel=470, xf=xf)
