# Frozen results of the catalog run

These files hold the results reported in the paper. They were produced on 25 November 2026 with version 0.2.0 of the package. No file is edited by hand: `python -m cinecube.report --root <run folder>` writes the report, the figures and the tables.

| File | Content |
| --- | --- |
| `REPORT.md` | the complete report of the run, with figures |
| `tables/summary.json` | every value quoted in the report and in the paper |
| `tables/objects.csv` | one row per catalog cube (418) |
| `tables/frames.csv` | one row per frame of the 277 cubes that meet the quality criteria |
| `tables/limits.csv` | one row per object and setting for the same cubes |
| `tables/sensitivity_blur.csv`, `tables/sensitivity_scores.csv` | the default frames of the 260 sample objects scored again with other blur widths, reader bins and scores (`make sensitivity`); the baseline rows equal `objects.csv` |
| `tables/reproducibility.json` | comparison of two runs on different machines (`python -m cinecube.compare`) |
| `figures/` | the eight figures of the report |

A second run of the catalog on another machine gave the same report and the same tables. All 27,146 verdicts agree, and the 81,438 scores (three per frame, 98 frames, 277 cubes) differ by at most 1.4 &times; 10<sup>&minus;15</sup>.

The larger products of a run, namely the working cubes, the OpenVDB volumes and the files of each object, are not part of the repository. A run recreates them:

```bash
make v2    # or: python -m cinecube.runall --root results/v2
```

The run downloads 209 GB in total and takes about three hours on two CPU cores.
