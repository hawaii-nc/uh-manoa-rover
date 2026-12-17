# Awesome Foundation, Oahu chapter

Draft, not submitted. Sources: https://www.awesomefoundation.org/en/chapters/oahu (cached 2026-12-17) and the application form https://www.awesomefoundation.org/en/submissions/new?chapter=oahu (read 2026-12-17).

**What it is:** $1,000 a month from the trustees' own money, for projects that make Oahu more awesome. No faculty sponsor. They review at the end of each month and pick one project. The newest project on the chapter page is from December 2026, so the chapter is active.

**Rules on the form:** Oahu only funds projects in Hawaii. No for-profit businesses, marketing, startup or operating costs. They usually don't fund salaries or travel, or budgets that aren't clear. No terms box and no login on the form. The form also says "Regarding AI: we prefer to read your own words," so read this through and change anything that doesn't sound like you before it goes in.

**What only you fill in:** your name, your email, a phone number if you want (optional), and photos (optional, up to 5; CAD renders or the sim would work).

**Check before sending:** the open map of which crossings have curb ramps is my suggestion for why this helps Oahu. Only keep it if you actually want to do it.

## Project title

Self-driving campus rover at UH Mānoa

## Project website

https://github.com/hawaii-nc/uh-manoa-rover

## Tell us about your awesome project! (2,000 characters max)

I'm building a small rover that drives itself on UH Mānoa's walkways using only cameras. It's a side project, not for a class.

So far I've built the software side. There's a route planner that knows which paths have stairs, which crossings have curb ramps, and how crowded walkways get at class change, and a 3D model of campus made from public map and lidar data that I use to test the rover in simulation. The rover itself is fully designed but not built yet. I already have the computer (a Jetson Orin Nano) and the cameras. What's missing is the motor controller, power parts, wheel hubs and the printed body.

Why I think it's useful for Oahu and not just me: to plan a route for something on wheels, the code has to know where you can actually roll. It marks every crossing by how sure it is that there's a curb ramp, and it flags the ones nobody has checked. That's the same thing someone in a wheelchair or pushing a stroller needs to know. Once the rover's running I want to go check those crossings in person and publish the results as an open map of UH walkways, along with the code, which is already public.

On safety: it's slow (under half a meter per second, slower than walking), it stops by itself if it loses its connection or bumps into something, and I'll be walking right behind it with a stop button. Before I drive it around campus I'm going to ask UH whether recording video on walkways needs permission, and I'll blur faces in anything I share.

## How will you use the money? (500 characters max)

About $600 buys the parts I don't have yet: a RoboClaw motor controller ($100), a 12 V regulator ($48), a 48 V to 12 V converter (~$69), wheel hubs, an SSD, a gamepad for driving it by hand, cables, fuses, fasteners, a camera calibration board and shipping to Hawaii. The full list with prices is in docs/FUNDING.md in the repo. Anything left goes to spare parts.

## Tell us a little about yourself (500 characters max)

I'm Nathan, a Computer Engineering student at UH Mānoa. I'm on Team RoSE, UH's rover team. Last summer I did a research program at UNLV on self-driving RC cars, and this fall I interned at NASA Armstrong. I want to work on self-driving vehicles after school, and this is the project I'm learning the most from.
