"""What runs on the rover: perception, tracking, local planning and the safety link.

The split (docs/AUTONOMY.md): the Jetson Orin Nano runs the cameras, the detector, the
tracker, the route and local planners; the Pi 5 keeps the motors, the steering servos, the
e-stop and the bumpers, and stops the rover on its own when the Jetson goes quiet (`link`).

Modules:

- `cameras`: lens models, the camera profiles (`d435i` first), the rig, the view the models see
- `models`: the open-source weights the rover uses, with their licences and checksums
- `detect`: run a detector (ONNX Runtime; TensorRT on the Jetson), keep the classes that matter
- `track`: follow detections from frame to frame and on the ground, with velocities
- `local_plan`: pick a steering arc and speed for a car-steered rover
- `safety`: the limits no plan may break (stopping distance, people, stale data)
- `link`: the Jetson-to-Pi command packets and the Pi's watchdog
- `localize`: wheel odometry and gyro, GNSS, and the filter holding them to the map
- `route`: progress along the planned route and the point to steer for
- `perception`: the four cameras' frames to a `Percept` (detect, track, depth points)
- `autopilot`: one cycle, from a percept to the command for the Pi
- `drive`: the main loop, the hardware it talks to, and the whole stack built from a site
- `sim`: a small closed-loop world to drive the autopilot in
"""
