# Catalog pipeline

The pipeline takes a list of public cubes to scores, limits and volumes without any parameter chosen per object. The reader, the scores, the controls and the sweep of 98 frames are the code of the pilot study ([pilot.md](pilot.md)); the pipeline adds the catalog, the automatic cut, the quality criteria and the aggregation.

<p align="center">
  <img src="figures/workflow.png" width="100%" alt="Data flow of the pipeline">
</p>

## Commands

```bash
make catalog       # rebuild catalog/objects.csv from the survey listings (a copy is in the repository)
make v2-acquire    # download and cut the cubes; archive files are deleted after each cut
make v2-sweep      # score every accepted cube; write limits and OpenVDB volumes
make v2-gate       # path tracer check in Blender Cycles (requires: pip install bpy==5.3.0)
make v2-report     # tables, figures and REPORT.md
make v2-status     # progress of a run
make v2            # v2-acquire, v2-sweep and v2-report
```

`python -m cinecube.runall --root results/v2` runs all steps in one command, with the downloads in parallel streams. Every step skips work that is already finished, so a run can be interrupted and repeated.

Options shared by the steps of `python -m cinecube.pipeline`:

| Option | Effect |
| --- | --- |
| `--group disk cloud`, `--survey THINGS`, `--ids things_ngc2403` | restrict the run to object types, data releases or single objects |
| `--limit 20` | process at most this many objects |
| `--minutes 110` | stop starting new objects after this time |
| `--shard 0 3` | split the list over several processes |
| `--mirror DIR` | copy every finished file to a second folder |
| `--raw DIR` | keep the archive downloads on another disk |

`python -m cinecube.pipeline qa --root results/v2` applies the quality criteria again to cubes that are already cut, for example after a criterion has changed.

A single cube that is not in the catalog can be processed directly:

```bash
python -m cinecube.autoprep --in archive_cube.fits --out results/v2/work/my_cube.fits --line 12CO21
python -m cinecube.pipeline sweep --root results/v2 --ids my_cube --all-ok
```

### Machines without persistent storage

`python -m cinecube.runall --keep DIR` copies the small result files to `DIR` every ten minutes, and the volumes and working cubes as well if space allows. A new machine reads everything back from `DIR` and continues. The path tracer check runs when a GPU is present (`--device auto`), so a run can use a CPU machine first and a GPU machine afterwards with the same `--keep` folder. The notebook `notebooks/cinecube_colab.ipynb` runs the catalog in this way on Google Colab.

## Catalog

`catalog/objects.csv` has one row per cube with the columns `id`, `name`, `group`, `object_type`, `tracer`, `line`, `survey`, `telescope`, `role`, `url`, `size_mb`, `beam_arcsec`, `unit`, `center_ra`, `center_dec`, `fov_arcmin`, `license`, `citation`, `source` and `notes`.

- `group` is the object type used in the analysis: `spiral_hi`, `dwarf_hi`, `spiral_co`, `disk`, `protostar`, `cloud` or `synthetic`.
- `role` is `primary` (one cube per object), `repeat` (the same object from a second release or line, excluded from the statistics) or `control` (the simulated disks).
- `center_ra`, `center_dec` and `fov_arcmin` are set only for fields cut out of a large map (the COMPLETE clouds).
- `beam_arcsec` and `unit` are set only when the file header does not state them.

The rows are built by `cinecube/catalog.py`, with one function per data release. The releases, telescopes and references are listed in the [README](../README.md#data). For VANDAM Orion, 120 of the 330 fields are drawn at random. MASSES cubes are the subcompact release without primary beam correction, and the COMPLETE fields are cut from the Perseus and Ophiuchus maps.

The split of THINGS into dwarf and spiral galaxies follows the morphological type (irregular types are dwarfs). An object that appears in two releases keeps one primary cube: LITTLE THINGS for the eight dwarfs it shares with THINGS, THINGS for the four spirals it shares with HALOGAS, and exoALMA for HD 143006, which is also in DSHARP.

## Automatic cut

`cinecube/autoprep.py` reduces an archive cube to a working cube with the same rules for every object.

1. The header is read for the beam (`BMAJ`, a beams table, the AIPS history or the catalog), the pixel size and the spectral axis, which is converted to radio velocity in km/s with the rest frequency of the line.
2. The sky plane is block-averaged until the beam spans about 2.5 pixels and never fewer than two. Every operator with a size in pixels and the blur control are then expressed in resolution elements.
3. A noise map is estimated from the negative values only, so that a bright source is not counted as noise.
4. Emission is detected in the signal-to-noise cube, smoothed by one beam and three channels, at 4&sigma;; small islands are removed.
5. Pixels whose noise exceeds 1.5 times the median are blanked, which removes the edges of primary beams and mosaics. Pixels inside the source are never blanked.
6. The frame is the square that encloses the central 99% of the detected flux, sized so that the object fills 80% of its side, and limited to 320 pixels. A larger object is cropped around its flux center and the retained fraction is recorded.
7. The channel range is the detected range plus at least five line-free channels on each side, binned to at most 128 channels.
8. Intensities in Jy/beam are converted to kelvin with the beam and the frequency of each channel. The result is written as a 32-bit FITS file with a JSON record of every decision (`<id>_prep.json`).

### Quality criteria

The criteria use the definitions of the sweep: the mask of the summed map at 3&sigma;, with &sigma; from the three edge channels on each side.

| Flag | Meaning | Effect |
| --- | --- | --- |
| `small_mask` | fewer than 300 pixels above 3&sigma; | not accepted |
| `no_core` | largest connected component of the mask below 150 pixels or five beam areas | not accepted |
| `under_5_beams` | the mask spans fewer than five beams | not accepted |
| `low_snr` | peak of the summed map below 10&sigma; | not accepted |
| `edge_dominated` | the share of the mask in the outer 15% of the field exceeds 1.4 times the share of the area there, which indicates edge noise of a primary beam and not an object | not accepted |
| `edges_not_line_free` | noise of the edge channels above 1.6 times the robust noise | scored, excluded from the sample |
| `cropped` | more than 10% of the flux lies outside the 320-pixel frame | note |
| `partly_blank`, `beam_under_2px`, `no_line_free_edges` | | note |

A cube without detectable emission has the status `rejected`, and a cube that cannot be read has the status `error`. Both remain in the tables.

## Sweep

`sweeps/v2.yaml` holds the operator grids. With `frames: key`, seven of the 98 frames of each object are saved as PNG files. The sweep writes, for each object:

- `objects/<id>/scorecard.json`: the controls, the band lines and the records of all 98 frames;
- `objects/<id>/envelope.json`: the limits;
- `objects/<id>/frames/`: the saved frames;
- `vdb/<id>.vdb`, `<id>.json` and `<id>_target.npy`: the volume and the target of the path tracer check.

## Path tracer check

`python -m cinecube.pipeline gate` renders every volume in Blender Cycles as a purely emissive medium (orthographic camera along the velocity axis, one pixel per voxel, 256 samples per pixel) and compares the image with the summed cube after a fit of one global scale factor. A volume passes if the largest difference is below 1% of the peak. One file `gate/gate_<id>.json` is written per volume. A render takes about a second per volume on a GPU and up to six minutes on two CPU cores.

Only cubes that meet the quality criteria are rendered, unless `--all-ok` is given. A repeated run with other settings writes to its own folder (`--samples 1024 --out gate_1024`), and the report lists such runs next to the main one.

## Tables and report

`cinecube/aggregate.py` and `cinecube/report.py` compute the tables and the report from the files of a run.

The sample consists of the objects that are scored, meet the quality criteria, have line-free edge channels and are not repeats. Statistics that involve a band use the sample objects whose reference control lies at least 0.005 above the blur control; the others are counted and listed. Frame counts and the zero point refer to the cubes that meet the quality criteria, so that the report does not depend on which other cubes were scored in a run.

| File | Content |
| --- | --- |
| `tables/objects.csv` | one row per catalog cube: type, release, cut, quality metrics, controls, the 17 default scores and verdicts, limits |
| `tables/frames.csv` | one row per frame of the cubes that meet the quality criteria |
| `tables/limits.csv` | one row per object and setting |
| `tables/summary.json` | counts, controls by type, verdict shares, limits by type, rank agreement within and between types with a permutation test, and the variance explained by the object type and by the data properties |
| `REPORT.md`, `figures/` | the report, written from `summary.json` |

## Sensitivity and reproducibility

`make sensitivity` scores the 17 default frames of the 260 sample objects again with the blur control at 1 to 4 beams, the reader bin at half and double its value, and the Pearson correlation and SSIM in place of the Spearman correlation. It writes `sensitivity_blur.csv` and `sensitivity_scores.csv` to the frozen tables and takes about nine minutes on two cores. The baseline rows equal the frozen values (`tests/test_sensitivity.py`).

`python -m cinecube.compare ROOT_A ROOT_B --machines A B` compares the scorecards of two runs and writes `reproducibility.json`. For the two runs of the report it covers 81,438 scores of 277 cubes, with a largest difference of 1.4 &times; 10<sup>&minus;15</sup> and no differing verdict among 27,146.

## Tables and figures of the report

`make tables` writes `paper/tables/data.tex`, `operators.tex`, `sensitivity.tex` and `validation.tex` from the frozen tables and the sweep grids. The section files of the report contain only the tabular environment, the caption and the label. The default column of the operator table is the grid setting at which the default verdict was scored.

`make paper-figures` draws the five figures of the report as vector PDF files in `paper/figures/`:

| File | Content | Input |
| --- | --- | --- |
| `fig_teaser.pdf` | two objects, the reference and seven operators at their default settings, with score and verdict | working cubes of NGC 628 and HD 163296 |
| `fig_pipeline.pdf` | the measurement on NGC 2403: channel maps, reference, one operator frame, map read back, score between the two controls | working cube of NGC 2403 |
| `fig_verdicts.pdf` | share of objects in each band per operator, and share distorting per object type | frozen tables |
| `fig_limits.pdf` | share of objects within the limit against the setting, per object type | frozen tables |
| `fig_explain.pdf` | rank agreement by type, reference control against signal-to-noise ratio, variance explained, repeated objects | frozen tables |

The working cubes are written by a run to `results/v2/work/`. A single figure is drawn with, for example, `python -m cinecube.paperfig verdicts`. The three band colors remain distinguishable under the common color vision deficiencies, and the distorting band is also hatched. `make docs-figures` draws the figures of this documentation with the same code.

Figures are saved without creation dates or software tags, so that repeated runs give identical files.
