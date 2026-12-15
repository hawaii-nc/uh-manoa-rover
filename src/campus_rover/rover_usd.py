"""The rover itself as a USD articulation, for driving in Isaac Sim.

Built from the measurements the v5 design records (hardware/rover_v5), not from its CAD
meshes. That is on purpose: a physics engine wants a handful of exact convex shapes with the
right masses and joint axes, and the heavy scanned geometry would only slow it down. The rover
also carries the camera, so almost none of it is in frame.

What is modelled, and where each number comes from:

- **Car steering at the front, two driven wheels at the back**, which is how v4.4 drives
  (`hardware/rover_v5/BUILD_GUIDE.md`). Each front wheel steers on its own kingpin, so the
  two steering joints take the Ackermann angles the controller works out, exactly as the two
  servos do on the real rover.
- **Rear suspension**: each rear wheel hangs on a swing arm that pivots on the frame, sprung,
  with the travel the CAD sweep confirmed (-4 to +20 mm at the wheel).
- **Wheels**: 6 in x 1.5 in at the back on the RobStride output; 6 in x 2 in at the front,
  which only roll.
- **Limits**: the steering stops, the RobStride's torque and speed, and the mass.

Anything not measured is marked `assumed` in the returned report and in the stage, so a figure
that came from a guess is never mistaken for one that came from the drawings or the scale.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from pathlib import Path

# Everything here is in metres; the CAD is in millimetres.
MM = 0.001


@dataclass
class RoverSpec:
    """The v5 rover. `measured` fields come from the CAD or the parts; the rest say so."""

    # --- frame and wheels (hardware/rover_v5/cad/design_v5.py, measured off the v4.4 STEP)
    wheelbase_m: float = 0.440                 # front axle to rear axle
    rear_track_m: float = 0.551                # rear wheel centre planes, 2 x WHEEL_C_Y
    front_track_m: float = 0.632               # front wheel centres
    kingpin_track_m: float = 0.532             # the two steering axes
    rear_wheel_diameter_m: float = 0.1524      # 6 in Colson
    rear_wheel_width_m: float = 0.0381         # 1.5 in
    front_wheel_diameter_m: float = 0.1524     # 6 in
    front_wheel_width_m: float = 0.0508        # 2 in
    rear_axle_x_m: float = -0.220              # CAD x of the rear axle
    swing_pivot_x_m: float = -0.290            # swing-arm pivot
    swing_pivot_z_m: float = 0.102
    floor_top_z_m: float = 0.1531              # top of the printed floor
    deck_z_m: float = 0.242                    # underside of the deck beams
    body_length_m: float = 0.690               # tub outside, from the v4.4 body
    body_width_m: float = 0.490
    body_height_m: float = 0.333               # floor to the top of the hood

    # --- steering (BUILD_GUIDE: horn stops, firmware limited 1 degree inside)
    steer_inner_max_deg: float = 43.0
    steer_outer_max_deg: float = 26.5

    # --- drive (RobStride 00 datasheet, one per rear wheel, direct drive)
    motor_continuous_torque_nm: float = 5.0
    motor_peak_torque_nm: float = 14.0
    motor_max_rpm: float = 260.0               # at rated torque

    # --- suspension (CAD sweep in hardware/rover_v5/checks.json)
    rear_travel_up_m: float = 0.020
    rear_travel_down_m: float = 0.004
    spring_rate_n_per_mm: float = 1.75

    # --- mass: an estimate until the rover is weighed (BUILD_GUIDE says 12-13 kg empty)
    total_mass_kg: float = 12.5
    mass_is_measured: bool = False

    # --- what the tyres are made of: placeholders until measured (physics.py says so)
    wheel_static_friction: float = 0.9
    wheel_dynamic_friction: float = 0.77
    friction_is_measured: bool = False

    assumptions: list[str] = field(default_factory=lambda: [
        "Mass is an estimate (about 12-13 kg empty); weigh the rover and set total_mass_kg.",
        "Mass is split over the parts by where the CAD puts the heavy things, not by weighing "
        "each one.",
        "Tyre friction is a placeholder, as physics.py records for every surface.",
        "The rear spring is modelled as a linear joint drive; the real coil-over has a "
        "progressive bump stop.",
    ])

    @property
    def top_speed_m_s(self) -> float:
        """From the motor's rated speed and the wheel it turns."""
        return math.pi * self.rear_wheel_diameter_m * self.motor_max_rpm / 60.0

    @property
    def max_wheel_force_n(self) -> float:
        """Push at the ground from both rear wheels at continuous torque."""
        return 2.0 * self.motor_continuous_torque_nm / (self.rear_wheel_diameter_m / 2.0)


# Where the weight sits. The battery and the frame dominate; the proportions follow the CAD's
# weight-and-balance. There are two of every part but the chassis, and the shares are
# normalised so the parts always add up to the rover's actual mass.
_RAW_MASS_SHARE = {"chassis": 0.62, "rear_wheel": 0.05, "front_wheel": 0.04,
                   "swing_arm": 0.05, "steering_knuckle": 0.025}
_PAIRS = {k: (1 if k == "chassis" else 2) for k in _RAW_MASS_SHARE}
_TOTAL_SHARE = sum(v * _PAIRS[k] for k, v in _RAW_MASS_SHARE.items())
MASS_SHARE = {k: v / _TOTAL_SHARE for k, v in _RAW_MASS_SHARE.items()}


def build_rover(path: Path, spec: RoverSpec | None = None, camera=None) -> dict:
    """Write the rover as a USD articulation. Returns a report of what was written."""
    from pxr import Gf, Sdf, Usd, UsdGeom, UsdPhysics

    spec = spec or RoverSpec()
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = Usd.Stage.CreateNew(str(path))
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    root = UsdGeom.Xform.Define(stage, "/Rover")
    stage.SetDefaultPrim(root.GetPrim())
    UsdPhysics.ArticulationRootAPI.Apply(root.GetPrim())

    rear_r = spec.rear_wheel_diameter_m / 2.0
    front_r = spec.front_wheel_diameter_m / 2.0
    front_x = spec.rear_axle_x_m + spec.wheelbase_m

    def rigid(prim_path: str, mass_kg: float):
        prim = stage.GetPrimAtPath(prim_path)
        UsdPhysics.RigidBodyAPI.Apply(prim)
        UsdPhysics.CollisionAPI.Apply(prim)
        api = UsdPhysics.MassAPI.Apply(prim)
        api.CreateMassAttr(float(mass_kg))
        return prim

    def wheel(name: str, x: float, y: float, radius: float, width: float, mass: float):
        """A wheel as a capsule-free cylinder: the contact patch has to be the real radius or
        the rover would ride at the wrong height and climb curbs it cannot climb."""
        cyl = UsdGeom.Cylinder.Define(stage, name)
        cyl.CreateAxisAttr(UsdGeom.Tokens.y)        # spins about the rover's y
        cyl.CreateRadiusAttr(float(radius))
        cyl.CreateHeightAttr(float(width))
        cyl.CreateExtentAttr([Gf.Vec3f(-radius, -width / 2, -radius),
                              Gf.Vec3f(radius, width / 2, radius)])
        UsdGeom.Xformable(cyl.GetPrim()).AddTranslateOp().Set(Gf.Vec3d(x, y, radius))
        prim = rigid(name, mass)
        UsdPhysics.MeshCollisionAPI.Apply(prim).CreateApproximationAttr().Set("convexHull")
        return prim

    mass = spec.total_mass_kg
    # Chassis: one box for the tub, placed where the CAD puts the body.
    chassis = UsdGeom.Cube.Define(stage, "/Rover/chassis")
    chassis.CreateSizeAttr(1.0)
    UsdGeom.Xformable(chassis.GetPrim()).AddTransformOp().Set(
        Gf.Matrix4d().SetScale(Gf.Vec3d(spec.body_length_m, spec.body_width_m,
                                        spec.body_height_m))
        * Gf.Matrix4d().SetTranslate(Gf.Vec3d(
            spec.rear_axle_x_m + spec.wheelbase_m / 2.0, 0.0,
            spec.floor_top_z_m + spec.body_height_m / 2.0)))
    rigid("/Rover/chassis", mass * MASS_SHARE["chassis"])

    joints = []

    def joint(kind, name, body0, body1, axis, pos0, pos1, lower=None, upper=None):
        j = getattr(UsdPhysics, kind).Define(stage, name)
        j.CreateBody0Rel().AddTarget(body0)
        j.CreateBody1Rel().AddTarget(body1)
        j.CreateLocalPos0Attr(Gf.Vec3f(*pos0))
        j.CreateLocalPos1Attr(Gf.Vec3f(*pos1))
        if hasattr(j, "CreateAxisAttr"):
            j.CreateAxisAttr(axis)
        if lower is not None:
            j.CreateLowerLimitAttr(float(lower))
            j.CreateUpperLimitAttr(float(upper))
        joints.append(name)
        return j

    report_wheels = []
    for side, sign in (("left", 1.0), ("right", -1.0)):
        # ---- rear: swing arm on the frame, wheel driven by the RobStride on the arm
        arm_path = f"/Rover/swing_arm_{side}"
        arm = UsdGeom.Cube.Define(stage, arm_path)
        arm.CreateSizeAttr(1.0)
        arm_len = abs(spec.rear_axle_x_m - spec.swing_pivot_x_m)
        UsdGeom.Xformable(arm.GetPrim()).AddTransformOp().Set(
            Gf.Matrix4d().SetScale(Gf.Vec3d(arm_len, 0.046, 0.044))
            * Gf.Matrix4d().SetTranslate(Gf.Vec3d(
                (spec.rear_axle_x_m + spec.swing_pivot_x_m) / 2.0,
                sign * spec.rear_track_m / 2.0, (spec.swing_pivot_z_m + rear_r) / 2.0)))
        rigid(arm_path, mass * MASS_SHARE["swing_arm"])

        # The arm pivots about the rover's y axis; the travel is the CAD sweep, turned into an
        # angle about the pivot by the arm's length.
        up_deg = math.degrees(math.asin(min(1.0, spec.rear_travel_up_m / arm_len)))
        down_deg = math.degrees(math.asin(min(1.0, spec.rear_travel_down_m / arm_len)))
        swing = joint("RevoluteJoint", f"/Rover/joints/swing_{side}", "/Rover/chassis", arm_path,
                      UsdGeom.Tokens.y,
                      (spec.swing_pivot_x_m - (spec.rear_axle_x_m + spec.wheelbase_m / 2.0),
                       sign * spec.rear_track_m / 2.0,
                       spec.swing_pivot_z_m - (spec.floor_top_z_m + spec.body_height_m / 2.0)),
                      (-arm_len / 2.0, 0.0, 0.0), -down_deg, up_deg)
        drive = UsdPhysics.DriveAPI.Apply(swing.GetPrim(), "angular")
        # The coil-over as a torsional spring: rate x the arm's length squared.
        stiffness = spec.spring_rate_n_per_mm * 1000.0 * arm_len * arm_len
        drive.CreateTypeAttr("force")
        drive.CreateStiffnessAttr(float(stiffness))
        drive.CreateDampingAttr(float(stiffness * 0.08))
        drive.CreateTargetPositionAttr(0.0)

        wheel_path = f"/Rover/wheel_rear_{side}"
        wheel(wheel_path, spec.rear_axle_x_m, sign * spec.rear_track_m / 2.0, rear_r,
              spec.rear_wheel_width_m, mass * MASS_SHARE["rear_wheel"])
        axle = joint("RevoluteJoint", f"/Rover/joints/drive_{side}", arm_path, wheel_path,
                     UsdGeom.Tokens.y, (arm_len / 2.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        motor = UsdPhysics.DriveAPI.Apply(axle.GetPrim(), "angular")
        motor.CreateTypeAttr("force")
        motor.CreateMaxForceAttr(float(spec.motor_continuous_torque_nm))
        motor.CreateDampingAttr(float(spec.motor_continuous_torque_nm
                                      / max(spec.motor_max_rpm * 2 * math.pi / 60.0, 1e-6)))
        motor.CreateTargetVelocityAttr(0.0)
        report_wheels.append({"name": wheel_path, "driven": True, "radius_m": rear_r})

        # ---- front: a steering knuckle on the frame, a wheel that only rolls
        knuckle_path = f"/Rover/knuckle_{side}"
        knuckle = UsdGeom.Cube.Define(stage, knuckle_path)
        knuckle.CreateSizeAttr(1.0)
        UsdGeom.Xformable(knuckle.GetPrim()).AddTransformOp().Set(
            Gf.Matrix4d().SetScale(Gf.Vec3d(0.05, 0.032, 0.041))
            * Gf.Matrix4d().SetTranslate(Gf.Vec3d(
                front_x, sign * spec.kingpin_track_m / 2.0, front_r)))
        rigid(knuckle_path, mass * MASS_SHARE["steering_knuckle"])
        steer = joint("RevoluteJoint", f"/Rover/joints/steer_{side}", "/Rover/chassis",
                      knuckle_path, UsdGeom.Tokens.z,
                      (front_x - (spec.rear_axle_x_m + spec.wheelbase_m / 2.0),
                       sign * spec.kingpin_track_m / 2.0,
                       front_r - (spec.floor_top_z_m + spec.body_height_m / 2.0)),
                      (0.0, 0.0, 0.0), -spec.steer_inner_max_deg, spec.steer_inner_max_deg)
        servo = UsdPhysics.DriveAPI.Apply(steer.GetPrim(), "angular")
        servo.CreateTypeAttr("force")
        servo.CreateMaxForceAttr(3.8)            # the HBL380's stall torque, from the BUILD_GUIDE
        servo.CreateStiffnessAttr(200.0)
        servo.CreateDampingAttr(20.0)
        servo.CreateTargetPositionAttr(0.0)

        fw_path = f"/Rover/wheel_front_{side}"
        wheel(fw_path, front_x, sign * spec.front_track_m / 2.0, front_r,
              spec.front_wheel_width_m, mass * MASS_SHARE["front_wheel"])
        joint("RevoluteJoint", f"/Rover/joints/roll_{side}", knuckle_path, fw_path,
              UsdGeom.Tokens.y,
              (0.0, sign * (spec.front_track_m - spec.kingpin_track_m) / 2.0, 0.0),
              (0.0, 0.0, 0.0))
        report_wheels.append({"name": fw_path, "driven": False, "radius_m": front_r})

    # One physics material for every tyre.
    from pxr import UsdShade

    tyre = UsdShade.Material.Define(stage, "/Rover/PhysicsMaterials/tyre")
    tyre_api = UsdPhysics.MaterialAPI.Apply(tyre.GetPrim())
    tyre_api.CreateStaticFrictionAttr(spec.wheel_static_friction)
    tyre_api.CreateDynamicFrictionAttr(spec.wheel_dynamic_friction)
    tyre_api.CreateRestitutionAttr(0.0)
    for w in report_wheels:
        UsdShade.MaterialBindingAPI.Apply(stage.GetPrimAtPath(w["name"])).Bind(
            tyre, UsdShade.Tokens.weakerThanDescendants, "physics")

    cam_info = None
    if camera is not None:
        from . import isaac
        from .rig import mounts

        if camera.rig:
            # Each camera of the rig where the CAD puts it: forward and left of the middle
            # between the axles (x = rear_axle_x + wheelbase / 2), facing its own yaw.
            mid_x = spec.rear_axle_x_m + spec.wheelbase_m / 2.0
            cam_info = [isaac.add_camera(stage, UsdGeom, Gf, Sdf, camera,
                                         start=(mid_x + m.forward_m, m.left_m, 0.0),
                                         parent=f"/Rover/Cameras/{m.name}", look_deg=m.yaw_deg,
                                         height_m=m.height_m, tilt_deg=m.tilt_deg)
                        | {"name": m.name} for m in mounts(camera)]
        else:
            cam_info = isaac.add_camera(stage, UsdGeom, Gf, Sdf, camera, look_deg=0.0,
                                        start=(front_x, 0.0, 0.0), parent="/Rover/Camera")

    prim = root.GetPrim()
    for key, value in (("campus:massKg", spec.total_mass_kg),
                       ("campus:topSpeedMs", spec.top_speed_m_s),
                       ("campus:maxWheelForceN", spec.max_wheel_force_n)):
        prim.CreateAttribute(key, Sdf.ValueTypeNames.Float).Set(float(value))
    prim.CreateAttribute("campus:massMeasured", Sdf.ValueTypeNames.Bool).Set(
        spec.mass_is_measured)
    prim.CreateAttribute("campus:frictionMeasured", Sdf.ValueTypeNames.Bool).Set(
        spec.friction_is_measured)
    prim.CreateAttribute("campus:assumptions", Sdf.ValueTypeNames.StringArray).Set(
        spec.assumptions)
    stage.GetRootLayer().Save()

    return {"path": str(path), "spec": asdict(spec), "joints": joints, "wheels": report_wheels,
            "top_speed_m_s": round(spec.top_speed_m_s, 3),
            "max_wheel_force_n": round(spec.max_wheel_force_n, 1),
            "camera": cam_info, "assumptions": spec.assumptions}
