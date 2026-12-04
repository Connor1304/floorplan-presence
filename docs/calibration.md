# How calibration finds a sensor

Measuring exactly where a sensor is, and the angle it points, is fiddly. Calibration
does it for you: tap a few spots on the floorplan, stand on each one, and the app
works the rest out.

## What you have

For each spot you have two positions for the same place:

- **on the plan**: where you tapped, in metres
- **from the sensor**: what it reported, `x` (sideways) and `y` (forward) in mm, measured from itself

## The idea: tracing paper

Draw the sensor's readings on tracing paper, with the sensor at the bottom pointing up.
Lay it over the floorplan, then slide and turn it until the dots land on the spots
you tapped. Wherever the sensor on the tracing paper ends up is where the real one is.

In code (`calibration.py`):

1. **Find the middles.** Average all the plan spots, and all the readings.
2. **Find the turn.** For each spot, compare the direction from the middle on the plan
   with the direction from the middle on the tracing. `atan2` of the summed cross and
   dot products gives the best average turn.
3. **Slide.** Move the tracing so the middles sit on top of each other. The tracing's
   `(0, 0)` is now the sensor's position, and its "up" is the direction it faces.
4. **Check.** The gap left at each spot is the radar's wobble. Their average (root mean
   square) is the accuracy you show the user.

Two spots are enough in theory, but 3 or 4 spread-out spots average out the wobble.
With 3 or more it also tries the tracing flipped over: if that fits better, the sensor's
left and right are mirrored (for example it's mounted upside down).

This is a standard technique called a 2D rigid transform fit (Procrustes, or the Kabsch
algorithm), worth searching for if you want the full maths.

## Tips for the calibration screen

- The LD2450 tracks moving people best: sway gently on each spot for a few seconds and
  average the readings.
- Spread the spots out, not in a line.
- Reject a spot the sensor can't see (outside its 120° view or 6 m range).
