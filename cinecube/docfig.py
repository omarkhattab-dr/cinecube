import argparse
import glob
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch
from PIL import Image

from . import paperfig
from .decode import decode_frame, zero_color_lab
from .io import load_cube, moment0, sky_mask
from .metrics import bands_from_controls, controls, score_frame
from .operators import apply_operator
from .plotting import BAND_COLOR, INK, MUTED, RULE, save_figure, style
from .render import norm_disp, render

ACCENT = BAND_COLOR["preserving"]
TINT = {"preserving": "#dbe8f1", "conditional": "#fcefd3", "distorting": "#f4dde1"}
STAGES = [
    ("Catalog", "catalog/objects.csv", "418 cubes from\n10 public data releases", "make catalog"),
    ("Working cubes", "work/<id>.fits", "one automatic cut,\nintensities in kelvin", "make v2-acquire"),
    ("Scorecards", "objects/<id>/", "98 frames per cube:\nscores, bands, limits", "make v2-sweep"),
    ("Result tables", "tables/  REPORT.md", "one row per object,\nframe and setting", "make v2-report"),
    ("Paper", "paper/", "LaTeX tables\nand figures", "make tables paper-figures"),
]
CHECKS = [
    ("Reproducibility", "reproducibility.json", "every score of two\nmachines compared", "python -m cinecube.compare"),
    ("Sensitivity", "sensitivity_*.csv", "blur width, bin size\nand score varied", "make sensitivity"),
    ("Volumes", "vdb/<id>.vdb", "OpenVDB export\nof every cube", "make v2-sweep"),
    ("Path tracer check", "gate/gate_<id>.json", "reference render in\nBlender Cycles", "make v2-gate"),
    ("Second renderer", "cinecube/td/", "GPU ray marcher in\nTouchDesigner", "make td-specs td-score"),
]


def paper_figures(tables_dir, work, out, cube="things_ngc2403", dpi=300):
    os.makedirs(out, exist_ok=True)
    paperfig.teaser(tables_dir, work, os.path.join(out, "teaser.png"), dpi=dpi)
    paperfig.pipeline(os.path.join(work, cube + ".fits"), os.path.join(out, "pipeline.png"), dpi=dpi)
    paperfig.verdicts(tables_dir, os.path.join(out, "verdicts.png"))
    paperfig.limits(tables_dir, os.path.join(out, "limits.png"))
    paperfig.explain(tables_dir, os.path.join(out, "explain.png"))
    return ["teaser.png", "pipeline.png", "verdicts.png", "limits.png", "explain.png"]


def _box(ax, x, y, w, h, title, path, note, command):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.06", fc="white", ec=RULE, lw=0.9))
    ax.add_patch(
        FancyBboxPatch((x, y + h - 0.07), w, 0.07, boxstyle="round,pad=0,rounding_size=0.03", fc=ACCENT, ec="none")
    )
    ax.text(x + 0.12, y + h - 0.28, title, fontsize=9.2, fontweight="bold", color=INK, ha="left", va="center")
    ax.text(x + 0.12, y + h - 0.52, path, fontsize=7.4, color=ACCENT, ha="left", va="center", family="monospace")
    ax.text(x + 0.12, y + h - 0.88, note, fontsize=7.6, color=MUTED, ha="left", va="center", linespacing=1.25)
    ax.plot([x + 0.12, x + w - 0.12], [y + 0.33, y + 0.33], color=RULE, lw=0.6)
    ax.text(x + 0.12, y + 0.17, command, fontsize=6.9, color=INK, ha="left", va="center", family="monospace")


def _arrow(ax, a, b):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=9, lw=0.9, color=INK, shrinkA=0, shrinkB=0))


def workflow(out):
    style(8.0)
    w, h, gap, x0, y0, row = 1.9, 1.42, 0.3, 0.1, 0.1, 0.42
    width = 2 * x0 + len(STAGES) * w + (len(STAGES) - 1) * gap
    y1 = y0 + h + row + 0.22
    height = y1 + h + 0.34
    fig = plt.figure(figsize=(width, height))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    ax.axis("off")
    xs = [x0 + i * (w + gap) for i in range(len(STAGES))]
    for label, y in (("MEASUREMENT", y1 + h + 0.1), ("VALIDATION", y0 + h + 0.1)):
        ax.text(x0, y, label, fontsize=7.2, color=MUTED, ha="left", va="bottom", fontweight="bold")
    for x, stage in zip(xs, STAGES):
        _box(ax, x, y1, w, h, *stage)
    for i in range(len(STAGES) - 1):
        _arrow(ax, (xs[i] + w + 0.03, y1 + h / 2), (xs[i + 1] - 0.03, y1 + h / 2))
    for x, check in zip(xs, CHECKS):
        _box(ax, x, y0, w, h, *check)
    _arrow(ax, (xs[2] + w / 2, y1 - 0.03), (xs[2] + w / 2, y0 + h + 0.11))
    _arrow(ax, (xs[2] + w + 0.03, y0 + h / 2), (xs[3] - 0.03, y0 + h / 2))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    save_figure(fig, out, dpi=300)
    plt.close(fig)


def orbit_scores(cube, angles):
    m0 = moment0(cube)
    ref = render(cube.T, cube.dv)
    ref01 = norm_disp(ref)
    mask = sky_mask(m0, cube.sigma_m0, 3.0, cube.valid)
    decoder = dict(recipe="jnd", jnd=2.9)
    bands = bands_from_controls(controls(m0, ref, mask, beam_fwhm_px=float(cube.beam_fwhm_px or 2.0), decoder=decoder))
    rows = []
    for angle in angles:
        frame = apply_operator(cube, "orbit", {"theta": float(angle), "aspect": 1})
        recovered, _ = decode_frame(frame, mode="blind", **decoder)
        score = score_frame(m0, ref01, recovered, mask, frame["rgb"], zero_color_lab(frame["cmap"]))
        rows.append((float(angle), float(score["headline"]["data_recovered"]), np.clip(frame["rgb"], 0, 1)))
    return rows, bands


def _band(score, bands):
    if score >= bands["preserving_min"]:
        return "preserving"
    return "conditional" if score >= bands["conditional_min"] else "distorting"


def orbit_animation(work, out, object_id="phangs_ngc0628", name="NGC 628, CO emission", last=30, hold=10, dpi=120):
    style(8.0)
    cube = load_cube(os.path.join(work, object_id + ".fits"), name=object_id, n_edge=3)
    rows, bands = orbit_scores(cube, range(0, last + 1))
    reference, blur = bands["preserving_min"], bands["conditional_min"]
    low = min(score for _, score, _ in rows) - 0.06
    frames = []
    for k, (angle, score, rgb) in enumerate(rows):
        band = _band(score, bands)
        fig = plt.figure(figsize=(7.2, 3.0), dpi=dpi)
        ax = fig.add_axes([0.035, 0.07, 0.36, 0.864])
        ax.imshow(rgb, origin="lower", interpolation="nearest")
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)
        fig.text(0.035, 0.955, name, fontsize=8.5, color=INK, ha="left", va="bottom")
        ax = fig.add_axes([0.5, 0.2, 0.47, 0.6])
        ax.axhspan(reference, 1.02, color=TINT["preserving"], lw=0)
        ax.axhspan(blur, reference, color=TINT["conditional"], lw=0)
        ax.axhspan(low, blur, color=TINT["distorting"], lw=0)
        ax.text(last - 0.4, (blur + reference) / 2, "conditional", fontsize=7, color=MUTED, ha="right", va="center")
        ax.text(last - 0.4, (low + blur) / 2, "distorting", fontsize=7, color=MUTED, ha="right", va="center")
        ax.plot([r[0] for r in rows[: k + 1]], [r[1] for r in rows[: k + 1]], color=INK, lw=1.2)
        ax.plot([angle], [score], "o", ms=5.5, color=BAND_COLOR[band], mec="white", mew=0.8, zorder=5, clip_on=False)
        ax.set_xlim(0, last)
        ax.set_ylim(low, 1.02)
        ax.set_xlabel("Orbit angle (degrees)")
        ax.set_ylabel(r"Data recovered $\rho$")
        fig.text(0.5, 0.955, "Orbit %2d°" % angle, fontsize=8.5, color=INK, ha="left", va="bottom")
        fig.text(
            0.97,
            0.955,
            r"$\rho$ = %.2f   %s" % (score, band),
            fontsize=8.5,
            color=BAND_COLOR[band],
            ha="right",
            va="bottom",
            fontweight="bold",
        )
        fig.canvas.draw()
        image = np.asarray(fig.canvas.buffer_rgba())[..., :3].copy()
        plt.close(fig)
        frames.append(Image.fromarray(image))
    sequence = [frames[0]] * hold + frames[1:] + [frames[-1]] * (2 * hold)
    picks = [frames[0], frames[len(frames) // 5], frames[-1]]
    strip = Image.new("RGB", (sum(f.width for f in picks), picks[0].height))
    for i, pick in enumerate(picks):
        strip.paste(pick, (i * pick.width, 0))
    adaptive = strip.quantize(colors=112, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).getpalette()[
        : 3 * 112
    ]
    fixed = [INK, MUTED, RULE, "#ffffff", "#000000"] + list(BAND_COLOR.values()) + list(TINT.values())
    for color in fixed:
        adaptive += [int(color[i : i + 2], 16) for i in (1, 3, 5)]
    palette = Image.new("P", (1, 1))
    palette.putpalette(adaptive + [0] * (768 - len(adaptive)))
    indexed = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in sequence]
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    indexed[0].save(out, save_all=True, append_images=indexed[1:], duration=90, loop=0, optimize=True, disposal=1)
    return dict(reference=reference, blur=blur, scores={int(a): round(s, 3) for a, s, _ in rows})


def pilot_figures(results, out):
    from .figures import atlas, index_figure

    made = []
    cards = [(p, json.load(open(p))) for p in sorted(glob.glob(os.path.join(results, "*", "scorecard.json")))]
    if len(cards) >= 2:
        atlas(cards, os.path.join(out, "pilot_agreement.png"), os.path.join(results, "atlas.json"))
        made.append("pilot_agreement.png")
    paths = sorted(glob.glob(os.path.join(results, "index*.json")))
    if paths:
        index_figure(paths, os.path.join(out, "pilot_index.png"))
        made.append("pilot_index.png")
    return made


def main(argv=None):
    ap = argparse.ArgumentParser(description="Draw the figures of the README and the documentation.")
    ap.add_argument("which", nargs="?", default="all", choices=["all", "paper", "workflow", "orbit", "pilot"])
    ap.add_argument("--tables", default="results/frozen/v2/tables")
    ap.add_argument("--work", default="results/v2/work", help="Folder with the working cubes")
    ap.add_argument("--pilot", default="results/v1", help="Folder with the results of the pilot study")
    ap.add_argument("--out", default="docs/figures")
    a = ap.parse_args(argv)
    if a.which in ("all", "paper"):
        print("%s: %s" % (a.out, ", ".join(paper_figures(a.tables, a.work, a.out))))
    if a.which in ("all", "workflow"):
        workflow(os.path.join(a.out, "workflow.png"))
        print("%s: workflow.png" % a.out)
    if a.which in ("all", "orbit"):
        r = orbit_animation(a.work, os.path.join(a.out, "orbit.gif"))
        print(
            "%s: orbit.gif  reference %.3f, blur %.3f, score at 30 degrees %.3f"
            % (a.out, r["reference"], r["blur"], r["scores"][30])
        )
    if a.which in ("all", "pilot"):
        made = pilot_figures(a.pilot, a.out)
        print("%s: %s" % (a.out, ", ".join(made) if made else "no pilot results in %s, run make all first" % a.pilot))


if __name__ == "__main__":
    main()
