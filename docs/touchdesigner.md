# TouchDesigner renderer

`cinecube/td/` contains a GPU ray marcher for TouchDesigner. It is a second, independent implementation of the operators and serves to test whether the scores of the Python reference renderer carry over to a real-time production tool. The comparison covers the four cubes of the pilot study ([pilot.md](pilot.md)).

The renderer was developed with TouchDesigner 2025.33230 under a non-commercial license, whose limit of 1280 pixels is sufficient for cubes of 105 to 384 pixels. The scripts in `cinecube/houdini/` prepare the same comparison for Houdini and Karma; they require a commercial license, because the Apprentice edition marks every render and the comparison with the summed cube cannot succeed.

## Running the sweep

```bash
make td-specs    # volumes of the pilot cubes, results/td/specs.json (376 frames) and the colormap tables
```

In the TouchDesigner textport:

```python
CINECUBE_REPO = "/path/to/cinecube"
exec(open(CINECUBE_REPO + "/cinecube/td/td_scene.py").read())
build()
run_specs()      # renders the 376 frames in about two seconds
```

Then, in a shell:

```bash
make td-score    # results/td/<cube>/scorecard.json and frames, in the format of the reference renderer
make td-twins    # results/td/figures/fig_twins_<cube>.png and results/td/twins.json
python -m cinecube.houdini.gate --render results/td/<cube>/raw/000_reference.npy --cube <cube> --out results/td
```

`build()` creates the network `/project1/cinecube`; `run_specs()` renders every frame listed in `specs.json`. The sweep is defined in `sweeps/td_v1.yaml`: 94 frames for each of the four cubes, with ten operators shared with the reference renderer and four that exist only here (directional light, ray step, nearest-neighbor sampling and exposure).

## Renderer

**Volume pass** (`raymarch.glsl`). The cube is loaded as a 32-bit floating-point 3D texture. The camera is orthographic at one pixel per voxel, and the channels are traversed front to back in the same order as in the reference renderer. The output is in K km/s. The pass implements the orbit with velocity stretch, the ray step, trilinear or nearest-neighbor sampling, absorption with the same coefficient &kappa; = &tau; / (T<sub>max</sub> &Delta;v), maximum intensity projection, the log, asinh and threshold transfer functions, depth of field, and a directional light with self-shadowing.

- Depth of field is a thin lens with a Gaussian aperture sampled by 64 rays. The blur has a standard deviation of w pixels at the front and back faces, and the focal plane is at the center of the volume.
- The light is single scattering with a shadow optical depth of 1 per voxel at the peak brightness, from above and toward the camera.

**Post chain.** The display image passes through TouchDesigner operators: a Lookup TOP for the colormap, the Bloom TOP, a Level TOP for gamma, and a Noise TOP for grain, whose uniform noise is scaled so that the standard deviation per pixel equals the setting. The teal-orange grade and the vignette are GLSL passes with the formulas of the reference renderer.

Frames are read back as floating-point arrays without an intermediate 8-bit step. The model reader quantizes them as it does for the reference renderer.

## Zero point

The reference pass (angle 0, step 1, trilinear sampling at voxel centers) equals the sum over channels of the clipped cube times the channel width. The largest deviation is 0.000% of the peak on all four cubes, with a scale factor of 1.

A renderer cannot emit negative light, so the zero point of TouchDesigner corresponds to the operator "clip at zero" of the reference renderer and not to its reference frame. Data recovered for that frame is 0.997 (L1448), 0.963 (simulated disk), 0.955 (J1615) and 0.898 (NGC 2403), and every TouchDesigner frame carries this cost.

## Comparison with the reference renderer

The comparison uses the 55 settings per cube that both renderers share.

| Cube | Spearman correlation of the scores |
| --- | --- |
| L1448 | 0.98 |
| Simulated disk | 0.92 |
| J1615 | 0.96 |
| NGC 2403 | 0.87 |

Both renderers assign the same band to 69% to 89% of the frames.

- **Identical images.** On the same clipped input, the log stretch, the asinh stretch, the threshold, maximum intensity projection and absorption give the same image in both renderers (absorption to 10<sup>&minus;6</sup>).
- **Absorption scores.** The reference renderer lets negative noise emit, which TouchDesigner cannot do, so the absorption scores differ although the images agree on clipped input. TouchDesigner tolerates more absorption on the simulated disk and on NGC 2403 (limits of &tau; = 0.5 and 1.5, against 0.35 and 0.5).
- **Orbit.** The rotation has the same sense in both, and the images differ by about 1.5% rms at small angles because of the interpolation. At 60&deg; and 90&deg; the framing differs: the reference renderer reshapes and crops the rotated frame, whereas TouchDesigner keeps a fixed orthographic frame. The orbit limit at a velocity stretch of 1 is 2&deg; to 4&deg; in TouchDesigner and 0&deg; to 4&deg; in the reference renderer.
- **Production effects.** The Bloom TOP costs more than the reference bloom (limits of gain 0.5 to 1, against 1 to 4, on three of the four objects), as does the grain on the simulated disk and on NGC 2403. The directional light with self-shadowing costs less than the gradient-based Lambert shading.

The vignette and the teal-orange grade use the same formulas in both renderers, so their agreement is not an independent test. The independent comparisons are bloom, grain, the colormap lookup, depth of field, the light and the sampling.
