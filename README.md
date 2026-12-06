<h1 align="center">How Much Science Survives the Shot?</h1>

<p align="center"><b>Measuring Cinematic Rendering Choices against Astronomical Data Cubes</b></p>

<p align="center">
  Omar Khattab &nbsp;&middot;&nbsp; Arash Baghipour<br>
  Texas A&amp;M University
</p>

<p align="center">
  <a href="paper/main.pdf">Report (PDF)</a> &nbsp;&middot;&nbsp;
  <a href="docs/method.md">Method</a> &nbsp;&middot;&nbsp;
  <a href="docs/pipeline.md">Pipeline</a> &nbsp;&middot;&nbsp;
  <a href="results/frozen/v2/REPORT.md">Result tables</a>
</p>

<p align="center">
  <img src="docs/figures/teaser.png" width="100%" alt="CO emission of NGC 628 and HD 163296 under seven cinematic operators, with the score and the verdict under each frame">
</p>

<p align="center"><sub>
CO emission of the galaxy NGC 628 (top) and of the disk around HD 163296 (bottom), rendered without alteration and with seven cinematic operators at their default settings. Under each frame: the data recovered &rho; and the verdict relative to two controls of the same object (P preserving, C conditional, D distorting).
</sub></p>

## Summary

Cinematic renderings of astronomical data reach large audiences, yet how much of the data survives a choice of camera, color, lighting or post-processing is rarely measured. This project measures it for spectral-line cubes.

The zero point is the emission-only render along the velocity axis, which equals the moment 0 map that astronomers derive from every cube. Seventeen rendering operators in eight families are applied to it one at a time. A model reader decodes each rendered frame through its legend, and the rank correlation between the decoded values and the moment 0 map is the score. Two controls per object, the reference frame and a blur by two beams, turn each score into a verdict (preserving, conditional or distorting) and each operator setting into a limit.

The procedure runs unchanged on 418 public cubes from ten data releases. 260 objects form the sample, and 27,146 frames are scored.

This repository holds the measurement code, the catalog, the result tables behind every number of the report, and the sources of the report. The work was carried out as the research project of VIZA 701, Introduction to Research in Visual Computing and Interactive Media (Fall 2026, Dr. Suryansh Kumar).

## Findings

| Rendering choice | Result on the 232 objects with bands |
| --- | --- |
| Colormap | Preserving on 96% of the objects with inferno (viridis 99%, jet 94%) |
| Depth of field, bloom | Conditional on 98% and 94% of the objects |
| Noise threshold, Lambert shading | Distorting on 47% and 43%; the verdict depends on the object |
| Maximum intensity projection | Distorting on 89% of the objects |
| Camera orbit of 30&deg; | Distorting on every object; the median limit is 4&deg; |

A verdict belongs to a data set more than to an astronomical object. Two cubes of the same object from the same telescope and line receive the same verdict on 13 to 17 of the 17 default settings; cubes from different telescopes or lines agree on 4 to 6.

<p align="center">
  <img src="docs/figures/orbit.gif" width="86%" alt="Orbit of NGC 628 from 0 to 30 degrees with the score of every frame">
</p>

<p align="center"><sub>
Orbit of NGC 628 from 0&deg; to 30&deg; at a velocity stretch of 1, scored frame by frame. The frame leaves the conditional band after 6&deg;, the limit of this object. At 30&deg; the galaxy is still recognizable, but its emission no longer matches the map position by position (&rho; = 0.17).
</sub></p>

<p align="center">
  <img src="docs/figures/verdicts.png" width="100%" alt="Share of objects in each band for the 17 operators, and share distorting by object type">
</p>

<p align="center"><sub>
Verdicts at the default settings. Left: share of the 232 objects for which each operator is preserving, conditional or distorting. Right: share distorting within each object type.
</sub></p>

<p align="center">
  <img src="docs/figures/limits.png" width="100%" alt="Share of objects within the limit against the setting, for the orbit, absorption, the noise threshold, Lambert shading and film grain">
</p>

<p align="center"><sub>
Limits. Share of objects whose limit is at least the value on the horizontal axis, so that every setting up to that value stays out of the distorting band. Black: all 232 objects with bands; colors: object types; dashed lines: default settings.
</sub></p>

<p align="center">
  <img src="docs/figures/explain.png" width="100%" alt="Rank agreement between object types, reference control against signal-to-noise ratio, variance explained by type and by data properties, and repeated objects">
</p>

<p align="center"><sub>
What the verdicts depend on. (a) Mean rank correlation between the operator rankings of two objects, by pair of object types. (b) The reference line, the score of the reference control, falls with the peak signal-to-noise ratio of the moment 0 map. (c) Variance explained by the object type, by six data properties and by both. (d) Number of default settings, out of 17, with the same verdict for the two cubes of a repeated object.
</sub></p>

## Method

<p align="center">
  <img src="docs/figures/pipeline.png" width="100%" alt="The measurement on the H I cube of NGC 2403: cube, reference render, operator frame, map read back, score between two controls">
</p>

1. **Reference.** The cube is summed along the velocity axis without absorption. The result equals the moment 0 map to floating-point precision, so a render that changes nothing reproduces a map that is already in scientific use.
2. **Operators.** Each of the 17 operators is applied alone to the reference at every setting of a fixed grid, which gives 97 frames per cube and 98 with the reference.
3. **Model reader.** The colormap of the legend is divided into bins of 2.9 &Delta;E<sub>00</sub>, about one just-noticeable difference. Every pixel of the 8-bit frame is assigned to the nearest bin, which yields 26 readable levels for a linear gray ramp.
4. **Scores.** Data recovered &rho; is the Spearman rank correlation between the map read back and the moment 0 map over the pixels with significant emission. Structure kept (SSIM) and flux visible are reported as secondary scores.
5. **Controls, bands and limits.** The reference frame and the reference blurred by two beams pass through the same reader. A frame is preserving if it scores at least as high as the reference, conditional if it scores at least as high as the blur, and distorting otherwise. The limit of a setting is the largest value up to which the frame stays out of the distorting band.

The full specification, with all constants and their sources, is in [docs/method.md](docs/method.md).

## Validation

| Check | Result |
| --- | --- |
| Zero point | Reference render equals the moment 0 map to within 1.4 &times; 10<sup>&minus;14</sup> of its peak on all 277 scored cubes |
| Path tracer | Emission-only render in Blender Cycles within 1% of the summed cube for 275 of 277 volumes (median 0.22%); the two exceptions fall to 0.24% and 0.31% at 4096 samples |
| Second machine | The same band on all 27,146 frames; scores differ by at most 1.4 &times; 10<sup>&minus;15</sup> |
| Sensitivity | 92% and 93% of the default verdicts unchanged at blur widths of 1.5 and 3 beams; 94% and 89% at half and double the reader bin |
| Second renderer | A GPU ray marcher in TouchDesigner ranks the frames of the four pilot cubes as the Python renderer does (Spearman 0.87 to 0.98) |

## Repository

<p align="center">
  <img src="docs/figures/workflow.png" width="100%" alt="Data flow of the pipeline: catalog, working cubes, scorecards, result tables, paper, and the validation steps">
</p>

| Path | Content |
| --- | --- |
| `cinecube/` | Python package: renderer, operators, model reader, scores, catalog pipeline, tables and figures |
| `cinecube/blender/`, `cinecube/houdini/` | Volume export and the path tracer check |
| `cinecube/td/` | GPU ray marcher for TouchDesigner and its scoring |
| `catalog/objects.csv` | The 418 cubes: object, type, line, data release, telescope, source URL, license and reference |
| `data/` | Three observed cubes of the pilot study, cut by hand, with provenance records |
| `sweeps/` | Operator grids of the pilot study (`v1.yaml`), the catalog run (`v2.yaml`) and TouchDesigner (`td_v1.yaml`) |
| `results/frozen/v2/` | Result tables, figures and report of the catalog run |
| `paper/` | LaTeX sources of the report; tables and figures are generated by the package |
| `docs/` | Method specification, pipeline description, pilot study and TouchDesigner renderer |
| `notebooks/` | Notebook that runs the catalog on Google Colab |
| `tests/` | Test suite |

## Installation

Python 3.12 or later is required.

```bash
git clone https://github.com/omarkhattab-dr/cinecube.git
cd cinecube
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
make disk
make test
```

`make disk` writes the three simulated disks that serve as a control with known geometry. Two parts of the validation need additional software: the path tracer check uses the Blender Python module (`pip install bpy==5.3.0`, Python 3.13), and the second renderer runs in TouchDesigner 2025.

## Usage

`make help` lists all targets.

**Pilot study.** The four pilot cubes are in the repository or generated locally, so the complete measurement can be run in about five minutes without any download ([docs/pilot.md](docs/pilot.md)).

```bash
make smoke    # 18 frames on each of the three observed cubes
make all      # tests, full sweep on four cubes, velocity-as-depth index, limits, figures
```

**Catalog run.** One command downloads the 407 archive files (209 GB in total), cuts the cubes, renders and scores the frames and writes the tables and the report. Each archive file is deleted once its working cube has been written, so about 7 GB remain on disk. The run takes 3 h 15 min on two CPU cores and can be interrupted and repeated; finished work is skipped.

```bash
make v2                      # or: python -m cinecube.runall --root results/v2
make v2-gate DEVICE=GPU      # path tracer check
make sensitivity             # blur width, reader bin and score varied
```

The tables of the run reported in the paper are frozen in [`results/frozen/v2/`](results/frozen/v2/). A second run on another machine assigned the same verdict to every frame, with scores that agree to 1.4 &times; 10<sup>&minus;15</sup>.

**Report.** The tables and figures of the report are generated from the frozen tables.

```bash
make tables paper-figures    # paper/tables/*.tex, paper/figures/*.pdf
make pdf                     # paper/main.pdf
```

[docs/pipeline.md](docs/pipeline.md) describes every step, the catalog, the automatic cut and the output files.

## Data

The catalog draws on ten public data releases. `catalog/objects.csv` lists the source URL, the license note and the reference of every cube.

| Data release | Telescope | Line | Objects | Reference |
| --- | --- | --- | --- | --- |
| THINGS | VLA | H I | Spiral and dwarf galaxies | Walter et al. 2008, AJ 136, 2563 |
| LITTLE THINGS | VLA | H I | Dwarf galaxies | Hunter et al. 2012, AJ 144, 134 |
| HALOGAS | WSRT | H I | Spiral galaxies | Heald et al. 2011, A&amp;A 526, A118 |
| PHANGS-ALMA | ALMA | CO 2&ndash;1 | Spiral galaxies | Leroy et al. 2021, ApJS 257, 43 |
| DSHARP | ALMA | CO 2&ndash;1 | Planet-forming disks | Andrews et al. 2018, ApJL 869, L41 |
| exoALMA | ALMA | CO 3&ndash;2 | Planet-forming disks | Teague et al. 2025, ApJL 984, L6 |
| VANDAM Orion | ALMA | CO 3&ndash;2 | Protostars | Tobin et al. 2020, ApJ 890, 130 |
| MASSES | SMA | CO 2&ndash;1 | Protostars | Stephens et al. 2018, ApJS 237, 22 |
| COMPLETE | FCRAO 14 m | <sup>13</sup>CO 1&ndash;0 | Molecular clouds | Ridge et al. 2006, AJ 131, 2921 |
| GAS | GBT 100 m | NH<sub>3</sub> (1,1) | Molecular clouds | Friesen et al. 2017, ApJ 843, 63 |

The three cubes in `data/` are cut from these releases (L1448 from COMPLETE, J1615 from exoALMA, NGC 2403 from THINGS); their provenance is recorded in the JSON file next to each cube. Publications that use the data should cite the corresponding release.

## Citation

```bibtex
@techreport{khattab2026science,
  author      = {Khattab, Omar and Baghipour, Arash},
  title       = {How Much Science Survives the Shot? Measuring Cinematic Rendering Choices against Astronomical Data Cubes},
  institution = {Texas A\&M University},
  type        = {Course project report, VIZA 701},
  year        = {2026}
}
```

## License

The code is released under the [MIT License](LICENSE). The report in `paper/` (text and figures) is copyright of the authors and is not covered by this license; `cvpr.sty` and `ieeenat_fullname.bst` belong to the CVPR author kit. The cubes in `data/` and the cubes referenced by the catalog remain subject to the terms of their data releases.

## Acknowledgments

This work uses public data obtained with the Very Large Array, the Westerbork Synthesis Radio Telescope, the Atacama Large Millimeter/submillimeter Array, the Submillimeter Array, the FCRAO 14 m telescope and the Green Bank Telescope, and we thank the teams of the ten data releases for making their cubes available. The measurement relies on NumPy, SciPy, Astropy, spectral-cube, scikit-image and Matplotlib; the validation uses OpenVDB, Blender and TouchDesigner.
