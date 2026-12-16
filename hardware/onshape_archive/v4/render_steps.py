"""Render one image per build step: new parts in color, earlier parts light gray (run under xvfb-run)."""
import json, os
import vtk
HERE = os.path.dirname(os.path.abspath(__file__))
META = json.load(open(os.path.join(HERE, "out", "parts.json")))
BS = json.load(open(os.path.join(HERE, "out", "build_steps.json")))
OUT = os.path.join(HERE, "out", "renders", "steps"); os.makedirs(OUT, exist_ok=True)
HOOD_STEPS = {8, 9}
LAST = 10
HOODISH = ("hood_", "cam_", "estop", "gps_", "keeper_")

def hood_open(deg=-60, hx=-357.0, hz=355.0):
    t = vtk.vtkTransform(); t.PostMultiply(); t.Translate(-hx, 0, -hz); t.RotateY(deg); t.Translate(hx, 0, hz); return t
step_of = {n: i for i, s in enumerate(BS["steps"]) for n in s["parts"]}
by_name = {p["name"]: p for p in META["parts"]}

# hood sub-assembly is built upside down on a table: flip about the hood's waist
def flipped():
    t = vtk.vtkTransform()
    t.Translate(0, 0, 552); t.RotateX(180)
    return t

CAMS = {
    0: ((1250, 950, 800), (0, 0, 90)),
    1: ((1300, 1100, 380), (0, 0, 80)),
    2: ((1250, 950, 900), (0, 0, 120)),
    3: ((1100, 900, 900), (60, 0, 150)),
    4: ((1150, 850, 1100), (0, 0, 180)),
    5: ((1400, 1050, 1000), (0, 0, 220)),
    6: ((1000, 750, 1500), (0, 0, 200)),
    7: ((1300, 1000, 1200), (0, 0, 300)),
    8: ((1300, 1000, 1100), (0, 0, 100)),
    9: ((1200, -900, 1300), (0, 0, 100)),
    10: ((1300, 1250, 1000), (0, 0, 280)),
}

def actor(p, color, op=1.0, xf=None):
    r = vtk.vtkSTLReader(); r.SetFileName(os.path.join(HERE, "out", "stl", p["name"] + ".stl"))
    n = vtk.vtkPolyDataNormals(); n.SetInputConnection(r.GetOutputPort()); n.SetFeatureAngle(35)
    m = vtk.vtkPolyDataMapper(); m.SetInputConnection(n.GetOutputPort())
    a = vtk.vtkActor(); a.SetMapper(m); pr = a.GetProperty()
    pr.SetColor(*color); pr.SetSpecular(0.2); pr.SetSpecularPower(25); pr.SetOpacity(op)
    if xf is not None: a.SetUserTransform(xf)
    return a

for i, s in enumerate(BS["steps"]):
    ren = vtk.vtkRenderer(); ren.SetBackground(1, 1, 1)
    for p in META["parts"]:
        k = step_of.get(p["name"])
        if k is None or k > i:
            continue
        if i in HOOD_STEPS and k not in HOOD_STEPS:
            continue                                        # hood steps show the hood on its own
        if i not in HOOD_STEPS and k in HOOD_STEPS and i < LAST:
            continue
        xf = flipped() if (i in HOOD_STEPS and k in HOOD_STEPS) else None
        if i == LAST and p["name"].startswith(HOODISH):
            xf = hood_open()
        if k == i:
            ren.AddActor(actor(p, p["rgba"][:3], 1.0, xf))
        else:
            ren.AddActor(actor(p, (0.80, 0.81, 0.83), 1.0, xf))
    b = ren.ComputeVisiblePropBounds()
    if True:
        g = vtk.vtkCubeSource(); g.SetBounds(-2000, 2000, -2000, 2000, -2, 0)
        gm = vtk.vtkPolyDataMapper(); gm.SetInputConnection(g.GetOutputPort())
        ga = vtk.vtkActor(); ga.SetMapper(gm); ga.GetProperty().SetColor(0.94, 0.94, 0.93); ren.AddActor(ga)
    kit = vtk.vtkLightKit(); kit.SetKeyLightIntensity(0.95); kit.AddLightsToRenderer(ren)
    ren.UseFXAAOn()
    pos, foc = CAMS[i]
    cam = ren.GetActiveCamera(); cam.SetPosition(*pos); cam.SetFocalPoint(*foc); cam.SetViewUp(0, 0, 1); cam.SetViewAngle(30)
    ren.ResetCamera(b); cam.Zoom(1.3)
    ren.ResetCameraClippingRange()
    rw = vtk.vtkRenderWindow(); rw.SetSize(1200, 860); rw.SetMultiSamples(0); rw.AddRenderer(ren); rw.SetOffScreenRendering(1)
    rw.Render()
    w = vtk.vtkWindowToImageFilter(); w.SetInput(rw); w.Update()
    wr = vtk.vtkPNGWriter(); wr.SetFileName(os.path.join(OUT, f"step{i + 1:02d}.png")); wr.SetInputConnection(w.GetOutputPort()); wr.Write()
    print("wrote step", i + 1, s["title"])
