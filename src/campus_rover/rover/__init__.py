"""What runs on the rover: perception, tracking, local planning and the safety link.

The split (docs/AUTONOMY.md): the Jetson Orin Nano runs the cameras, the detector, the
tracker, the route and local planners; the Pi 5 keeps the motors, the steering servos, the
e-stop and the bumpers, and stops the rover on its own when the Jetson goes quiet (`link`).

Modules:

- `cameras`: lens models, the camera profiles (`t265` first), the virtual view the models see
- `models`: the open-source weights the rover uses, with their licences and checksums
- `detect`: run a detector (ONNX Runtime; TensorRT on the Jetson), keep the classes that matter
- `track`: follow detections from frame to frame and on the ground, with velocities
- `local_plan`: pick a steering arc and speed for a car-steered rover
- `safety`: the limits no plan may break (stopping distance, people, stale data)
- `link`: the Jetson-to-Pi command packets and the Pi's watchdog
"""
