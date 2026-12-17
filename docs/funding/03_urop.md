# UROP (Undergraduate Research Opportunities Program)

Draft, not sent. Needs a UHM faculty mentor first (`02_sponsor_asks.md`).

Sources (read 2026-12-17):
- https://manoa.hawaii.edu/undergrad/urop/student-funding/compare-funding-opportunities/
- https://manoa.hawaii.edu/undergrad/urop/student-funding/project/about/
- https://manoa.hawaii.edu/undergrad/urop/student-funding/budget/

## Which one

- **ERC (Entering Research and Creative Work):** up to $1,500 a semester. Meant for students with little or no mentored research. You've done an REU, so check with UROP whether you still count.
- **Project Funding:** up to $5,000 individual. Fits better if UROP sees your REU as prior research, and it's the only UH source big enough to touch the compute stretch goal.

Both: Spring cycle 2/2 to 3/3, Fall 9/9 to 10/10 (UROP's page shows no year, so confirm the 2027 dates). Decisions come about two months after the deadline, so spring money lands around May at the earliest. That's not "ASAP", which is why 1517 comes first.

UROP's own budget rules say every line needs a justification, and the pages read didn't say whether equipment or computers are allowed or who keeps them after. Ask urop@hawaii.edu before you submit.

## What only you (or your mentor) fill in

- Personal details and student info in the application system
- STAR combination transcript
- Project Applicant Information Form and Pre-Survey
- Project Mentor Form: your mentor uploads it from an emailed link
- Biographical sketch: TODO, your own words
- Responsible Conduct of Research training and safety checklist come after funding decisions

## Proposal draft

**Title:** A camera-only campus rover for testing sidewalk navigation against a UH Mānoa digital twin

**Project description.** I'm building a rover that drives on UH Mānoa's walkways using only cameras, and a digital twin of the campus in NVIDIA Isaac Sim to train and test it. The software side is working: a crowd-aware route planner on UH's walkway network, and a 3D world of the Holmes Hall to Architecture corridor built from open lidar and GIS data. This project builds the physical rover (v6.1, already designed in CAD) and records the first real camera data on the route, so the simulation can be checked against the real thing.

**Significance.** Sidewalk robots mostly rely on lidar. Camera-only navigation is cheaper but harder to trust, and the open benchmarks for it (like UCLA's SidewalkBench) are built in simulation. A twin of a real campus paired with a real rover on the same route lets me measure how far the sim is from reality instead of guessing.

**Methods.** Build v6.1 in four stages, each with a pass/fail test (bench, drive with the hood off, cameras on, scan). Calibrate all four RealSense cameras and measure where they sit on the rover, then put those numbers into the sim's camera rig. Drive the route by hand while recording, then compare the recorded views to what the sim renders from the same positions.

**Timetable.** See `project_summary.md`, Timeline. TODO: fit to the semester UROP funds.

**My role.** I designed the rover and wrote the planner and world-building code. I'll build, test and drive the rover, record the data and write it up. TODO: name the mentor's role once you have one.

**Training and compliance.** Recording happens only after UH confirms whether permission is needed. Faces and plates get blurred in anything stored. Driving is by hand and supervised (`project_summary.md`, Safety plan).

**References.** TODO: SidewalkBench citation, NVIDIA Isaac Sim docs, the data sources in `docs/WORLD.md`.

## Budget

Use the table in `docs/FUNDING.md` (Budget). UROP's template has to fit a portrait Word page with 1 inch margins, so keep the columns to item, qty, cost, justification. One-line justifications:

- Regulator, motor controller, voltage clamp, converter, fuse: power and drive for the motors I already own
- Hubs and encoder cables: connect the motors to the wheels and the controller
- 1 TB SSD: the Jetson ships with no storage, and recording runs about 190 GB an hour (estimate from stream sizes)
- Gamepad: hand driving while recording
- USB 3 cables: the cameras' own cables are too short to reach over the hood hinge
- Calibration board: measuring camera positions on the real rover
- Shipping to Hawaiʻi: estimate
