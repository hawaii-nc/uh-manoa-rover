"""The parts of the USD export that only matter in a renderer like Isaac Sim's.

`world.export_usd` already writes the structure: Z up, metres, a semantic label on every mesh,
collision shapes with friction, and shared prototypes placed as instances. What it does not
write is what makes a frame look like a photograph rather than a diagram, and what a physics
engine needs before a robot can be dropped into it. That is what lives here:

- **Material sets** (`bind_pbr`): colour albedo, a normal map for surface relief, and the
  packed AO/roughness/metal map, bound as a UsdPreviewSurface. Fetched by `campus-rover
  fetch-pbr`; without them the export keeps its flat tinted tiles.
- **Sky and sun** (`add_sky`): a dome light carrying a real sky image, and a distant light at
  the sun's true angle over Mānoa for a given date and time. A stage with no lights renders
  black, so this is the difference between a usable scene and an empty one.
- **Smooth shading** (`vertex_normals`): without authored normals every curved surface is
  faceted, which reads as "model" at any distance. Edges sharper than `angle` stay sharp.
- **A physics scene** (`add_physics_scene`): gravity and solver settings. Collision shapes
  alone do nothing without one.

Everything here is optional and degrades quietly: a world built with no network, no fetched
materials and no sky still exports exactly as it did before.
"""
from __future__ import annotations

import datetime as _dt
import math
from pathlib import Path

import numpy as np

# Mānoa. Honolulu keeps one offset all year: Hawaii does not use daylight saving.
SITE_LAT, SITE_LON, SITE_UTC_OFFSET = 21.2985, -157.8182, -10.0
GRAVITY = 9.80665

# Sky images (CC0, Poly Haven). Hawaii's usual skies: trade-wind cumulus, clear, and overcast.
SKIES = {
    "partly_cloudy": "kloofendal_48d_partly_cloudy_puresky",
    "clear": "qwantani_noon_puresky",
    "overcast": "kloppenheim_05_puresky",
}


# ---- sun ---------------------------------------------------------------------------------


def solar_position(when: _dt.datetime, lat: float = SITE_LAT, lon: float = SITE_LON,
                   utc_offset: float = SITE_UTC_OFFSET) -> tuple[float, float]:
    """(elevation, azimuth) of the sun in degrees for a local time; azimuth clockwise from
    north. NOAA's approximation, good to a fraction of a degree, which is far finer than the
    shadows care about."""
    day = when.timetuple().tm_yday
    hour = when.hour + when.minute / 60.0 + when.second / 3600.0
    g = 2.0 * math.pi / 365.0 * (day - 1 + (hour - 12.0) / 24.0)
    eq_time = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                        - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g)
            - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    true_solar = hour * 60.0 + eq_time + 4.0 * lon - 60.0 * utc_offset
    hour_angle = math.radians(true_solar / 4.0 - 180.0)
    rlat = math.radians(lat)
    cos_zenith = (math.sin(rlat) * math.sin(decl)
                  + math.cos(rlat) * math.cos(decl) * math.cos(hour_angle))
    zenith = math.acos(max(-1.0, min(1.0, cos_zenith)))
    az = math.atan2(math.sin(hour_angle),
                    math.cos(hour_angle) * math.sin(rlat) - math.tan(decl) * math.cos(rlat))
    return 90.0 - math.degrees(zenith), (math.degrees(az) + 180.0) % 360.0


def sun_rotation(elevation_deg: float, azimuth_deg: float) -> tuple[float, float, float]:
    """XYZ Euler degrees for a USD distant light in a Z-up, Y-north scene. A distant light
    shines down its own -Z, so the rotation turns that onto the direction away from the sun."""
    return (elevation_deg - 90.0, 0.0, -azimuth_deg)


# ---- normals -----------------------------------------------------------------------------


def smooth_normals(points: np.ndarray, faces: np.ndarray):
    """(one normal per point, one per face). A point's normal is the average of the faces
    that use it, each weighted by the angle it actually occupies there.

    Weighting by triangle count or by area instead lets the way a quad happens to be split
    decide the shading, which rounds off box corners that should stay sharp (a curb, a stair
    nosing). Where the geometry already repeats a point per face — which is how a box, a
    stair tread and a leaf card are built — this leaves that edge sharp on its own."""
    tri = points[faces]
    raw = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    lens = np.linalg.norm(raw, axis=1, keepdims=True)
    face_n = np.divide(raw, np.where(lens == 0, 1.0, lens))
    summed = np.zeros_like(points, dtype=float)
    for k in range(3):
        a = tri[:, (k + 1) % 3] - tri[:, k]
        b = tri[:, (k + 2) % 3] - tri[:, k]
        a = a / np.where((la := np.linalg.norm(a, axis=1, keepdims=True)) == 0, 1.0, la)
        b = b / np.where((lb := np.linalg.norm(b, axis=1, keepdims=True)) == 0, 1.0, lb)
        angle = np.arccos(np.clip((a * b).sum(axis=1), -1.0, 1.0))
        np.add.at(summed, faces[:, k], face_n * angle[:, None])
    lens = np.linalg.norm(summed, axis=1, keepdims=True)
    return np.divide(summed, np.where(lens == 0, 1.0, lens)), face_n


def vertex_normals(points: np.ndarray, faces: np.ndarray, angle_deg: float = 45.0):
    """Per-face-corner normals: smooth across edges gentler than `angle_deg`, sharp across the
    rest. Returns (n_faces * 3, 3), matching USD's faceVarying order.

    Flat shading makes a tree trunk or a lamp post look like a cut gem. Smoothing everything
    instead rounds off the curbs and stair nosings the rover has to see, so the angle decides
    per edge: a cylinder's facets are gentle and get smoothed, a curb's 90 degrees does not."""
    smooth, face_n = smooth_normals(points, faces)
    corner_smooth = smooth[faces]                                  # (n, 3, 3)
    corner_face = np.repeat(face_n[:, None, :], 3, axis=1)
    agree = (corner_smooth * corner_face).sum(axis=2)
    keep_face = agree < math.cos(math.radians(angle_deg))
    out = np.where(keep_face[:, :, None], corner_face, corner_smooth)
    lens = np.linalg.norm(out, axis=2, keepdims=True)
    return np.divide(out, np.where(lens == 0, 1.0, lens)).reshape(-1, 3)


# ---- stage pieces ------------------------------------------------------------------------


def add_physics_scene(stage, UsdPhysics, Gf, path: str = "/World/PhysicsScene") -> None:
    """Gravity and a solver. Collision shapes do nothing without a physics scene."""
    scene = UsdPhysics.Scene.Define(stage, path)
    scene.CreateGravityDirectionAttr().Set(Gf.Vec3f(0.0, 0.0, -1.0))
    scene.CreateGravityMagnitudeAttr().Set(GRAVITY)


def add_sky(stage, UsdLux, UsdGeom, Gf, Sdf, when: _dt.datetime, sky: str = "partly_cloudy",
            hdri: Path | None = None, parent: str = "/World/Lighting") -> dict:
    """A dome light for the sky and a distant light for the sun, at Mānoa's real angle for
    `when`. Returns what was set, for the build report."""
    UsdGeom.Xform.Define(stage, parent)
    elevation, azimuth = solar_position(when)
    daylight = max(0.0, math.sin(math.radians(max(elevation, 0.0))))
    overcast = sky == "overcast"

    dome = UsdLux.DomeLight.Define(stage, f"{parent}/Sky")
    dome.CreateIntensityAttr(float(600.0 if overcast else 900.0) * (0.35 + 0.65 * daylight))
    # Poly Haven HDRIs are stored with their horizon on the equator; USD domes face +Y up, so
    # the dome is turned to stand the image up in a Z-up scene.
    UsdGeom.Xformable(dome.GetPrim()).AddRotateXOp().Set(90.0)
    if hdri is not None:
        dome.CreateTextureFileAttr().Set(f"./{hdri.parent.name}/{hdri.name}")
        dome.CreateTextureFormatAttr().Set(UsdLux.Tokens.latlong)
    dome.GetPrim().CreateAttribute("campus:sky", Sdf.ValueTypeNames.String).Set(sky)

    sun = UsdLux.DistantLight.Define(stage, f"{parent}/Sun")
    sun.CreateAngleAttr(0.53)                           # the sun's real width in the sky
    sun.CreateIntensityAttr(float(0.0 if elevation <= 0 else (300.0 if overcast else 2800.0)))
    sun.CreateColorTemperatureAttr(float(np.interp(daylight, [0.0, 0.25, 1.0],
                                                   [2600.0, 4200.0, 5800.0])))
    sun.CreateEnableColorTemperatureAttr(True)
    rx, ry, rz = sun_rotation(elevation, azimuth)
    UsdGeom.Xformable(sun.GetPrim()).AddRotateXYZOp().Set(Gf.Vec3f(rx, ry, rz))
    for key, value in (("campus:sunElevationDeg", round(elevation, 2)),
                       ("campus:sunAzimuthDeg", round(azimuth, 2))):
        sun.GetPrim().CreateAttribute(key, Sdf.ValueTypeNames.Float).Set(value)
    return {"when": when.isoformat(timespec="minutes"), "sky": sky,
            "sun_elevation_deg": round(elevation, 2), "sun_azimuth_deg": round(azimuth, 2),
            "hdri": hdri.name if hdri else None,
            "latitude": SITE_LAT, "longitude": SITE_LON, "utc_offset_h": SITE_UTC_OFFSET}


def bind_pbr(stage, material_path: str, pbr: dict, tint, out_dir: Path, UsdShade, Sdf, Gf,
             copied: set, paint: bool = False, as_tint: bool = False,
             shade=(1.0, 1.0, 1.0)) -> bool:
    """Replace a flat tinted tile with the fetched photographic set. Returns True when bound.

    The albedo already carries the material's own colour, so the tint that stood in for it is
    dropped; anything the set is missing keeps the old behaviour. With `paint` the tint is
    paint over that surface (a red kerb is painted concrete): paint covers the colour but
    not the relief, so the tint stays flat and only the normal and roughness maps are
    bound. With `as_tint` the colour was measured and has to survive -- a wall read off
    UH's photograph, a leaf, a roof -- so the set's tint map (its luminance over its own
    mean) is bound instead of its albedo, scaled by that colour. `shade` multiplies whichever
    colour it ends up with: this patch of the surface is that much lighter or greener."""
    import shutil

    files = pbr.get("files") or {}
    if "albedo" not in files:
        return False
    tex_dir = out_dir / "textures"
    tex_dir.mkdir(parents=True, exist_ok=True)
    for src in files.values():
        if src.name not in copied:
            shutil.copy(src, tex_dir / src.name)
            copied.add(src.name)

    shader = UsdShade.Shader.Define(stage, f"{material_path}/Shader")
    shader.CreateIdAttr("UsdPreviewSurface")
    reader = UsdShade.Shader.Define(stage, f"{material_path}/st")
    reader.CreateIdAttr("UsdPrimvarReader_float2")
    reader.CreateInput("varname", Sdf.ValueTypeNames.Token).Set("st")

    def texture(name: str, out: str, kind, scale=None):
        tex = UsdShade.Shader.Define(stage, f"{material_path}/{name}")
        tex.CreateIdAttr("UsdUVTexture")
        tex.CreateInput("file", Sdf.ValueTypeNames.Asset).Set(f"./textures/{files[name].name}")
        tex.CreateInput("wrapS", Sdf.ValueTypeNames.Token).Set("repeat")
        tex.CreateInput("wrapT", Sdf.ValueTypeNames.Token).Set("repeat")
        if scale is not None:
            tex.CreateInput("scale", Sdf.ValueTypeNames.Float4).Set(scale)
        tex.CreateInput("st", Sdf.ValueTypeNames.Float2).ConnectToSource(
            reader.ConnectableAPI(), "result")
        tex.CreateOutput(out, kind)
        return tex

    if paint:
        shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(
            Gf.Vec3f(*(float(c * s) for c, s in zip(tint, shade, strict=True))))
    elif as_tint and "tint" in files:
        gain = float((pbr.get("tint") or {}).get("headroom") or 1.0)
        tinted = texture("tint", "rgb", Sdf.ValueTypeNames.Float3,
                         scale=Gf.Vec4f(*(float(c * gain * s)
                                          for c, s in zip(tint, shade, strict=True)), 1.0))
        shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(
            tinted.ConnectableAPI(), "rgb")
    else:
        plain = all(abs(s - 1.0) < 1e-6 for s in shade)
        albedo = texture("albedo", "rgb", Sdf.ValueTypeNames.Float3,
                         scale=None if plain else Gf.Vec4f(*map(float, shade), 1.0))
        shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).ConnectToSource(
            albedo.ConnectableAPI(), "rgb")
    if "normal" in files:
        nor = texture("normal", "rgb", Sdf.ValueTypeNames.Float3)
        nor.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("raw")
        nor.CreateInput("scale", Sdf.ValueTypeNames.Float4).Set(Gf.Vec4f(2, 2, 2, 1))
        nor.CreateInput("bias", Sdf.ValueTypeNames.Float4).Set(Gf.Vec4f(-1, -1, -1, 0))
        shader.CreateInput("normal", Sdf.ValueTypeNames.Normal3f).ConnectToSource(
            nor.ConnectableAPI(), "rgb")
    if "arm" in files:                       # r = occlusion, g = roughness, b = metallic
        arm = texture("arm", "r", Sdf.ValueTypeNames.Float)
        arm.CreateInput("sourceColorSpace", Sdf.ValueTypeNames.Token).Set("raw")
        arm.CreateOutput("g", Sdf.ValueTypeNames.Float)
        shader.CreateInput("occlusion", Sdf.ValueTypeNames.Float).ConnectToSource(
            arm.ConnectableAPI(), "r")
        shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).ConnectToSource(
            arm.ConnectableAPI(), "g")
        shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(0.0)
    else:
        shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(0.85)
        shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(0.0)
    material = UsdShade.Material(stage.GetPrimAtPath(material_path))
    material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    return True


def fetch_hdri(folder: Path, sky: str = "partly_cloudy", res: str = "2k",
               progress=print) -> Path | None:  # pragma: no cover - network
    """Download one CC0 sky image from Poly Haven into `folder/skies`."""
    import json
    import urllib.request

    pid = SKIES.get(sky, SKIES["partly_cloudy"])
    out_dir = folder / "skies"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{pid}_{res}.hdr"
    meta = out_dir / f"{pid}_{res}.json"
    if out.exists():
        return out

    def get(url: str) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": "campus-rover/0.1"})
        with urllib.request.urlopen(req, timeout=300) as resp:
            return resp.read()

    files = json.loads(get(f"https://api.polyhaven.com/files/{pid}"))["hdri"]
    entry = files.get(res) or files[sorted(files)[0]]
    fmt = "hdr" if "hdr" in entry else sorted(entry)[0]
    out = out_dir / f"{pid}_{res}.{fmt}"
    out.write_bytes(get(entry[fmt]["url"]))
    meta.write_text(json.dumps({"id": pid, "sky": sky, "licence": "CC0",
                                "source": f"https://polyhaven.com/a/{pid}"}, indent=1))
    progress(f"sky {sky:<15}{out.stat().st_size // 1024:>6} kB  <- {pid} (CC0)")
    return out


def hdri_for(folder: Path | None, sky: str) -> Path | None:
    """The fetched sky image for this condition, or None when it was never downloaded."""
    if folder is None:
        return None
    pid = SKIES.get(sky)
    hits = sorted((folder / "skies").glob(f"{pid}_*.*")) if pid else []
    return next((p for p in hits if p.suffix in (".hdr", ".exr")), None)


# ---- camera ------------------------------------------------------------------------------


def add_camera(stage, UsdGeom, Gf, Sdf, camera, start=None, parent: str = "/World/RoverCamera",
               sensor_width_mm: float = 6.4, look_deg: float = 90.0, height_m: float | None = None,
               tilt_deg: float | None = None) -> dict:
    """A camera prim at the rover's own eye height and field of view.

    Isaac describes a lens in millimetres, so the horizontal field of view is converted into a
    focal length against an assumed sensor width: the pair gives the same picture as the field
    of view on its own, which is what the dataset and the real camera agree on. A camera marked
    `placeholder` is still written, so the scene opens, but it says so in the stage.

    `look_deg` is the direction it faces in the stage's x-y plane, counter-clockwise from +x: 90
    (north, +y) for the world's camera, 0 for one facing a rover's front. `height_m` and
    `tilt_deg` replace the camera file's own, for one camera of a rig."""
    height_m = camera.height_m if height_m is None else height_m
    tilt_deg = camera.tilt_deg if tilt_deg is None else tilt_deg
    cam = UsdGeom.Camera.Define(stage, parent)
    focal = (sensor_width_mm / 2.0) / math.tan(math.radians(camera.hfov_deg) / 2.0)
    aperture_v = sensor_width_mm * camera.height / camera.width
    cam.CreateFocalLengthAttr(float(focal))
    cam.CreateHorizontalApertureAttr(float(sensor_width_mm))
    cam.CreateVerticalApertureAttr(float(aperture_v))
    cam.CreateClippingRangeAttr(Gf.Vec2f(0.05, 2000.0))
    x, y, z = start or (0.0, 0.0, 0.0)
    xf = UsdGeom.Xformable(cam.GetPrim())
    xf.AddTranslateOp().Set(Gf.Vec3d(float(x), float(y), float(z) + height_m))
    # A USD camera looks down its own -Z. Stand it up to look along +Y (north) and level, tilt
    # it, then turn it about Z to face `look_deg`.
    xf.AddRotateXYZOp().Set(Gf.Vec3f(90.0 + tilt_deg, 0.0, look_deg - 90.0))
    prim = cam.GetPrim()
    for key, value in (("campus:cameraHeightM", height_m),
                       ("campus:hfovDeg", camera.hfov_deg),
                       ("campus:tiltDeg", tilt_deg)):
        prim.CreateAttribute(key, Sdf.ValueTypeNames.Float).Set(float(value))
    prim.CreateAttribute("campus:resolution", Sdf.ValueTypeNames.Int2).Set(
        Gf.Vec2i(int(camera.width), int(camera.height)))
    prim.CreateAttribute("campus:placeholder", Sdf.ValueTypeNames.Bool).Set(
        bool(getattr(camera, "placeholder", True)))
    return {"path": parent, "height_m": height_m, "tilt_deg": tilt_deg, "look_deg": look_deg,
            "hfov_deg": camera.hfov_deg,
            "resolution": [camera.width, camera.height],
            "focal_length_mm": round(focal, 2), "sensor_width_mm": sensor_width_mm,
            "placeholder": bool(getattr(camera, "placeholder", True))}
