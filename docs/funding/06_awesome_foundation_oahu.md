# Awesome Foundation, Oahu chapter

Draft, not submitted. Sources: https://www.awesomefoundation.org/en/chapters/oahu (cached 2026-12-17) and the application form https://www.awesomefoundation.org/en/submissions/new?chapter=oahu (read 2026-12-17).

**What it is:** $1,000 a month from the trustees' own money, for projects that make Oahu more awesome. No faculty sponsor. They review at the end of each month and pick one project. The newest project on the chapter page is from December 2026, so the chapter is active.

**Rules on the form:** Oahu only funds projects in Hawaii. No for-profit businesses, marketing, startup or operating costs. They usually don't fund salaries or travel, or budgets that aren't clear. No terms box and no login on the form. The form also says "Regarding AI: we prefer to read your own words," so read this through and change anything that doesn't sound like you before it goes in.

**What only you fill in:** your name, your email, a phone number if you want (optional), and photos (optional, up to 5; CAD renders or the sim would work).

**Before it goes in:** share the Google Sheet "Campus rover parts list" (view only) and put its link where the money answer says [parts sheet link]. The form's only website field is "Project website"; this uses your personal site, which doesn't mention the rover yet.

Rewritten 2026-12-18 from Nathan's notes: the rover drives the walkways and records infrastructure (curb ramps, stairs, crossings, blocked paths) onto a map; the money answer is the $1,000 build from `docs/FUNDING.md` (Budget); the about-you answer leads with NASA.

## Project title

Self-driving rover that maps UH Mānoa's walkways

## Project website

https://hawaii-nc.github.io

## Tell us about your awesome project! (2,000 characters max, this is 1734)

I'm building a rover that will drive around UH Mānoa on its own and check the walkways as it goes. It has four depth cameras, so while it drives it records the stuff you can't easily look up right now: where the curb ramps are, where there are stairs with no ramp, which crossings have a painted crosswalk, and where a path is blocked. Each of those gets tagged with where it is, so you can open the map, click a spot, and see what it looks like in real life.

Right now that information is scattered or missing. The public map data I'm using shows the walkways, but for a lot of crossings it can't tell you if there's a ramp or a crosswalk, so somebody has to go look. The rover is what goes and looks.

What's done: I wrote a route planner and a 3D model of campus built from the city's and UH's public map data and lidar. When the data can't confirm a crossing, the planner marks it unverified instead of guessing. The rover is designed, and I already own the expensive parts: the Jetson computer, the four RealSense cameras, the drive motors and the base from my last version. What I don't have yet is the motor controller, the power parts, storage and the printed body.

The plan: first I drive it by hand with a controller while all four cameras record, and do one full pass of the campus walkways (about 25 hours of driving). That builds the first map, and the same recordings are what I'll use to train it to drive itself. After that it can go back out on its own and keep the map up to date.

Safety: it tops out a little slower than walking speed, has an emergency stop and bumpers, and stops if I let go of the controller or the link drops. Before I record anything on campus walkways I'll ask UH whether I need permission.

## How will you use the money? (500 characters max, 494 with the sheet link)

$1,000 covers the rest of the build. I already own the expensive parts (the Jetson, four cameras and motors). About $390 is the motor controller, power parts, cables and hardware, about $375 is storage (a 1 TB drive on the rover and a 5 TB drive for the scans), about $120 is filament and the controller I drive it with, and about $100 is Hawaii tax and shipping. That's about $990. Full list with links: [parts sheet link]

## Tell us a little about yourself (500 characters max, this is 494)

This fall I was an embedded systems intern at NASA Armstrong, working on relative navigation (how one drone figures out where another one is) for a midair drone docking experiment. Before that I did a research program at UNLV on small self-driving race cars, and I was project manager for PETAL, a NASA RASC-AL 2026 finalist team. Now I'm leading Team RoSE's RASC-AL 2027 entry and working on comms and autonomy for our Mars rover. I'm a Computer Engineering student at UH Mānoa, class of 2029.
