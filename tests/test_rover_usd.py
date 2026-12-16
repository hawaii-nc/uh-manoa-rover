"""The rover as a USD articulation: the numbers it carries must be the measured ones."""

import math

import pytest

from campus_rover.rover_usd import MASS_SHARE, RoverSpec, build_rover


def test_derived_figures_match_the_build_guide():
    """Top speed and push come from the motor and wheel, not from a number typed in."""
    spec = RoverSpec()
    # BUILD_GUIDE: "about 2.0 m/s loaded (260 rpm)" on a 6 in wheel, direct drive.
    assert spec.top_speed_m_s == pytest.approx(math.pi * 0.1524 * 260 / 60, rel=1e-9)
    assert spec.top_speed_m_s == pytest.approx(2.0, abs=0.15)
    # Two motors at 5 N.m each on a 76.2 mm radius.
    assert spec.max_wheel_force_n == pytest.approx(2 * 5.0 / 0.0762, rel=1e-9)
    # It can push its own weight up a steep slope: force / (mass x g) is well over 15%.
    assert spec.max_wheel_force_n / (spec.total_mass_kg * 9.80665) > 0.9


def test_mass_shares_account_for_every_part():
    """Two of everything but the chassis, and the parts add up to the whole rover."""
    pairs = {k: (1 if k == "chassis" else 2) for k in MASS_SHARE}
    assert sum(v * pairs[k] for k, v in MASS_SHARE.items()) == pytest.approx(1.0)


def test_articulation_is_complete_and_the_wheels_touch_the_ground(tmp_path):
    pytest.importorskip("pxr")
    from pxr import Usd, UsdGeom, UsdPhysics

    spec = RoverSpec()
    out = tmp_path / "rover.usda"
    report = build_rover(out, spec)
    stage = Usd.Stage.Open(str(out))

    assert UsdGeom.GetStageUpAxis(stage) == "Z"
    assert UsdGeom.GetStageMetersPerUnit(stage) == 1.0
    assert stage.GetPrimAtPath("/Rover").HasAPI(UsdPhysics.ArticulationRootAPI)

    bodies = [p for p in stage.Traverse() if p.HasAPI(UsdPhysics.RigidBodyAPI)]
    total = sum(UsdPhysics.MassAPI(p).GetMassAttr().Get() for p in bodies)
    assert total == pytest.approx(spec.total_mass_kg, rel=1e-6)
    assert len(bodies) == 9                      # chassis + 2 arms + 2 knuckles + 4 wheels

    joints = [p for p in stage.Traverse() if p.IsA(UsdPhysics.RevoluteJoint)]
    assert len(joints) == len(report["joints"]) == 8
    for j in joints:                             # every joint joins two bodies that exist
        for rel in ("physics:body0", "physics:body1"):
            targets = j.GetRelationship(rel).GetTargets()
            assert targets and stage.GetPrimAtPath(targets[0]).IsValid(), j.GetName()

    # Steering turns about the upright axis and stops where the horn stops are.
    steer = UsdPhysics.RevoluteJoint(stage.GetPrimAtPath("/Rover/joints/steer_left"))
    assert steer.GetAxisAttr().Get() == "Z"
    assert steer.GetUpperLimitAttr().Get() == pytest.approx(spec.steer_inner_max_deg)
    # The wheels turn about the rover's side-to-side axis, not the steering one.
    assert UsdPhysics.RevoluteJoint(
        stage.GetPrimAtPath("/Rover/joints/drive_left")).GetAxisAttr().Get() == "Y"

    # Only the rear wheels are driven, with the RobStride's real torque limit.
    driven = [w for w in report["wheels"] if w["driven"]]
    assert len(driven) == 2 and all("rear" in w["name"] for w in driven)
    motor = UsdPhysics.DriveAPI(
        stage.GetPrimAtPath("/Rover/joints/drive_left"), "angular")
    assert motor.GetMaxForceAttr().Get() == pytest.approx(spec.motor_continuous_torque_nm)

    # Each wheel sits exactly its own radius above the ground, or the rover would ride at the
    # wrong height and climb curbs it cannot climb.
    for w in report["wheels"]:
        prim = stage.GetPrimAtPath(w["name"])
        z = UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(0).ExtractTranslation()[2]
        assert z == pytest.approx(w["radius_m"], abs=1e-6)
        assert UsdGeom.Cylinder(prim).GetRadiusAttr().Get() == pytest.approx(w["radius_m"])


def test_what_is_still_a_guess_is_marked_as_one(tmp_path):
    """Mass and tyre friction have not been measured; the stage has to say so."""
    pytest.importorskip("pxr")
    from pxr import Usd

    report = build_rover(tmp_path / "rover.usda", RoverSpec())
    stage = Usd.Stage.Open(str(tmp_path / "rover.usda"))
    root = stage.GetPrimAtPath("/Rover")
    assert root.GetAttribute("campus:massMeasured").Get() is False
    assert root.GetAttribute("campus:frictionMeasured").Get() is False
    assert any("weigh" in a.lower() for a in root.GetAttribute("campus:assumptions").Get())
    assert any("friction" in a.lower() for a in report["assumptions"])

    weighed = RoverSpec(total_mass_kg=13.2, mass_is_measured=True)
    build_rover(tmp_path / "weighed.usda", weighed)
    stage2 = Usd.Stage.Open(str(tmp_path / "weighed.usda"))
    assert stage2.GetPrimAtPath("/Rover").GetAttribute("campus:massMeasured").Get() is True


def test_the_rig_cameras_sit_and_look_where_the_cad_puts_them(tmp_path):
    """Each camera of `camera.yaml`'s rig is a prim on the rover, at its place and aim."""
    pytest.importorskip("pxr")
    from pathlib import Path

    from pxr import Gf, Usd, UsdGeom

    from campus_rover.dataset import CameraSpec
    from campus_rover.rig import mounts

    root = Path(__file__).resolve().parents[1]
    camera = CameraSpec.load(root / "sites" / "uh_manoa" / "camera.yaml")
    spec = RoverSpec()
    report = build_rover(tmp_path / "rover.usda", spec, camera=camera)
    stage = Usd.Stage.Open(str(tmp_path / "rover.usda"))
    rig = mounts(camera)
    assert [c["name"] for c in report["camera"]] == [m.name for m in rig]
    mid_x = spec.rear_axle_x_m + spec.wheelbase_m / 2.0
    for m in rig:
        cam = stage.GetPrimAtPath(f"/Rover/Cameras/{m.name}")
        assert cam.IsA(UsdGeom.Camera)
        xf = UsdGeom.Xformable(cam).ComputeLocalToWorldTransform(0)
        pos = xf.ExtractTranslation()
        assert (pos[0], pos[1], pos[2]) == pytest.approx(
            (mid_x + m.forward_m, m.left_m, m.height_m), abs=1e-6)
        look = xf.TransformDir(Gf.Vec3d(0, 0, -1)).GetNormalized()     # a USD camera looks -Z
        up = xf.TransformDir(Gf.Vec3d(0, 1, 0)).GetNormalized()
        yaw = math.degrees(math.atan2(look[1], look[0]))
        assert (yaw - m.yaw_deg + 180) % 360 - 180 == pytest.approx(0, abs=1e-4), m.name
        assert math.degrees(math.asin(look[2])) == pytest.approx(m.tilt_deg, abs=1e-4)
        assert up[2] > 0.95                                            # level, not rolled


def test_a_single_camera_faces_the_rover_front(tmp_path):
    pytest.importorskip("pxr")
    from pxr import Gf, Usd, UsdGeom

    from campus_rover.dataset import CameraSpec

    camera = CameraSpec(height_m=0.7, tilt_deg=-5.0)
    build_rover(tmp_path / "rover.usda", RoverSpec(), camera=camera)
    stage = Usd.Stage.Open(str(tmp_path / "rover.usda"))
    xf = UsdGeom.Xformable(stage.GetPrimAtPath("/Rover/Camera")).ComputeLocalToWorldTransform(0)
    look = xf.TransformDir(Gf.Vec3d(0, 0, -1)).GetNormalized()
    assert look[0] > 0.99 and look[2] == pytest.approx(math.sin(math.radians(-5.0)), abs=1e-6)
