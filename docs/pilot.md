# Pilot study

The measurement was developed on four cubes before it was applied to the catalog: three observed objects of different types, cut by hand, and one simulated disk. The pilot study fixed the model reader, the scores and the controls ([method.md](method.md)), which the catalog run uses unchanged ([pipeline.md](pipeline.md)). It needs no download and takes about five minutes on two CPU cores.

## Cubes

| Key | Object | Line | Source | Channels&nbsp;&times;&nbsp;pixels | Beam&nbsp;(px) |
| --- | --- | --- | --- | --- | --- |
| `l1448` | L1448, molecular cloud | <sup>13</sup>CO&nbsp;1&ndash;0 | COMPLETE (FCRAO 14&nbsp;m) | 53 &times; 105 &times; 105 | 2.0 |
| `disk` | Simulated Keplerian disk, inclination 45&deg; | | `cinecube/synth.py` | 64 &times; 128 &times; 128 | 2.5 |
| `j1615` | J1615, planet-forming disk | CO&nbsp;3&ndash;2 | exoALMA (ALMA) | 128 &times; 256 &times; 256 | 6.0 |
| `ngc2403` | NGC 2403, spiral galaxy | H I | THINGS (VLA) | 61 &times; 384 &times; 384 | 2.2 |

The observed cubes are stored in `data/` with a JSON record of their source. L1448 is used at its original size. J1615 and NGC 2403 were cropped around the object, NGC 2403 was block-averaged by a factor of four, and both were converted from Jy/beam to kelvin (`cinecube/prep.py`).

The simulated disk is a flared Keplerian disk with a known three-dimensional density, convolved with a beam of 2.5 pixels and with Gaussian noise added. `make disk` writes it at inclinations of 30&deg;, 45&deg; and 60&deg;, each with a file that holds the true density (`*_truth.npz`). The random seed is fixed, so the cubes are identical on every machine.

## Commands

```bash
make smoke    # 18 frames on each of the three observed cubes, about 20 s
make all      # tests, simulated disks, full sweep, index, limits and figures
```

`make all` runs the following steps, which can also be called one at a time:

| Target | Step | Output in `results/v1/` |
| --- | --- | --- |
| `make sweep` | 98 frames per cube from the grids in `sweeps/v1.yaml`, scored | `<key>/scorecard.json`, `<key>/controls.json`, `<key>/frames/` |
| `make index` | velocity-as-depth index on the three simulated disks | `index_inc30.json`, `index_inc45.json`, `index_inc60.json`, `safe_path_inc45.json` |
| `make envelope` | limit of every operator setting | `envelope.json`, `envelope.md` |
| `make figures` | figures per cube and across the four cubes | `figures/` |

## Controls and verdicts

The same grids and the same reader are applied to the four cubes. The table lists the data recovered of the five controls and the number of frames in each band, with the reference frame included.

| Object | Reference | Blur | Noise | Shuffled | Wrong ramp | Preserving | Conditional | Distorting |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| L1448 | 0.998 | 0.990 | 0.001 | 0.011 | 0.998 | 10 | 18 | 70 |
| Simulated disk | 0.998 | 0.895 | 0.015 | 0.011 | 0.996 | 9 | 40 | 49 |
| J1615 | 0.970 | 0.926 | &minus;0.001 | 0.000 | 0.992 | 16 | 29 | 53 |
| NGC 2403 | 0.995 | 0.807 | 0.002 | 0.002 | 0.996 | 7 | 46 | 45 |

Three observations from this table carried over to the catalog run.

- The width of the conditional band depends on the data. It is 0.008 for L1448, a single-dish map in which nearly every pixel is signal, and 0.19 for NGC 2403, where the summed map includes many noise-dominated channels and a blur by two beams reorders its faint pixels. The same rule therefore accepts different amounts of distortion on different cubes, which is intended: the bands are relative to the object.
- The reference frame is not read back perfectly. On J1615 the linear gray ramp places most of the faint disk in its lowest levels, so that the reference control is 0.970, and a display with a gamma of 0.5 is read back better (0.992). The reference is the unaltered linear display of the data and not the most legible one.
- The noise and shuffled controls lie near zero on every cube, so a score well above zero reflects the data.

## Limits

For each ordered setting, the limit is the largest grid value up to which the frame stays out of the distorting band. "Top" marks a limit at the end of the grid, and "none" a setting whose smallest value is already distorting.

| Setting | L1448 | Simulated disk | J1615 | NGC 2403 |
| --- | --- | --- | --- | --- |
| Noise threshold, k | 1 | 2 | 1 | 2 |
| Absorption, &tau; | 0.25 | 0.35 | 0.35 | 0.5 |
| Teal-orange grade, q | 0.6 | 1 (top) | 0.2 | 1 (top) |
| Non-monotone grade, q | 0.25 | 0.25 | 1 (top) | 0.75 |
| Orbit, velocity stretch 1 (deg) | 0 | 2 | 4 | 4 |
| Orbit, velocity stretch 2 (deg) | 0 | 0 | 2 | 2 |
| Orbit, velocity stretch 3 (deg) | 0 | 0 | 0 | 0 |
| Depth of field, w | 4 | 6 | 8 (top) | 4 |
| Lambert shading, q | 0.2 | 0.6 | 0.35 | 0.6 |
| Bloom, g | 1 | 2.5 | 4 (top) | 4 (top) |
| Vignette, q | none | 1 (top) | 0.5 | 1 (top) |
| Film grain, q | 0.01 | 0.1 (top) | 0.01 | 0.1 (top) |
| Spectral binning, n | 8 (top) | 8 (top) | 8 (top) | 8 (top) |
| Sky resampling, n | none | 2 | 4 | 2 |

The camera is the most restrictive choice on every cube: the orbit limit is between 0&deg; and 4&deg; at a velocity stretch of 1 and falls when the velocity axis is stretched. The limits of absorption and shading grow with the width of the conditional band, from L1448 to NGC 2403. Spectral binning never leaves the band: averaging adjacent channels before the projection leaves the sum unchanged, apart from the channels at the end of the cube that do not fill a bin. All four colormaps are preserving on all four cubes. `results/v1/envelope.md` lists the limits of both bands with the scores at each limit.

## Agreement between objects

<p align="center">
  <img src="figures/pilot_agreement.png" width="100%" alt="The 17 operators at their default settings, ordered by data recovered on each of the four pilot cubes, and the rank correlation between the four orders">
</p>

At the default settings, seven of the 17 operators receive the same verdict on the four cubes: the colormap (preserving), clipping at zero and depth of field (conditional), and the noise threshold, maximum intensity, the orbit and Lambert shading (distorting). The verdicts of the other ten differ between cubes. The rank correlation between the orders of two cubes is 0.79 to 0.90 among L1448, the simulated disk and NGC 2403, and 0.22 to 0.46 for the pairs that include J1615; the mean of the six pairs is 0.59. J1615 differs because most of its emission is faint relative to its peak: operators that stretch the faint end are read back better than the reference there, and a teal-orange grade, which is nearly free on the other cubes, is the least faithful operator.

Four cubes cannot show whether such differences follow the object type or the properties of the data. This question motivated the catalog run, which answers it on 260 objects.

## Velocity as depth

A cube has two sky axes and one velocity axis, and a camera orbit treats velocity as if it were depth. The simulated disk allows this assumption to be tested, since its true density is known. For an orbit angle &phi; and a velocity stretch a, the index compares the orbit render of the cube with the render of the true density from the same viewpoint:

```math
\mathrm{index}(\phi, a) = 1 - \mathrm{SSIM}\left(D(I^{\mathrm{cube}}_{\phi, a}),\; D(I^{\mathrm{density}}_{\phi})\right)
```

Both images are display-normalized, and neither the model reader nor the moment 0 map is involved. The threshold is the index between the face-on image of the true density and the same image blurred by two beams, which is 0.009 to 0.010. The limit angle is the largest angle at which the index stays below the threshold, interpolated linearly between the grid angles.

<p align="center">
  <img src="figures/pilot_index.png" width="100%" alt="Velocity-as-depth index against the orbit angle for three inclinations and three velocity stretches, with the first six degrees enlarged">
</p>

| Inclination | Velocity stretch 1 | Velocity stretch 2 | Velocity stretch 3 |
| --- | --- | --- | --- |
| 30&deg; | 3.3&deg; | 2.0&deg; | 1.4&deg; |
| 45&deg; | 2.5&deg; | 1.7&deg; | 1.2&deg; |
| 60&deg; | 2.4&deg; | 1.7&deg; | 1.2&deg; |

The index and the scored sweep are independent estimates and give the same order of magnitude: an orbit of a few degrees. The catalog run later found a median orbit limit of 4&deg; over 232 objects.

`python -m cinecube.index --path results/v1/index_inc45.json --frames 240` writes a camera path that stays below the threshold on the whole path.

## Scoring a frame from another renderer

A frame rendered elsewhere can be scored with the reader, the mask and the bands of a pilot cube, given its colormap:

```bash
python -m cinecube.sweep sweeps/v1.yaml --cube l1448 --png frame.png --cmap inferno
```

The option `--scale` gives the value in K km/s at full display brightness, for a frame that was not normalized like the reference render. The frames of the TouchDesigner renderer are scored with the same reader and the same bands ([touchdesigner.md](touchdesigner.md)).

## Manual and automatic cut

The catalog run processes the four pilot objects again with the automatic cut. Between the manual and the automatic cut of an object, at most 4 of the 17 default verdicts change; the comparison is the section "Manual versus automatic cut" of the [report of the run](../results/frozen/v2/REPORT.md).
