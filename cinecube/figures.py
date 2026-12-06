import argparse
import glob
import json
import os

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from PIL import Image

from .plotting import BAND_COLOR, INK, MUTED, OP_NAME, RULE, save_figure

GOOD, WARN, BAD = BAND_COLOR["preserving"], BAND_COLOR["conditional"], BAND_COLOR["distorting"]
plt.rcParams.update(
    {"font.family": "DejaVu Sans", "font.size": 9, "axes.spines.top": False, "axes.spines.right": False}
)


PILOT_NAME = {"l1448": "L1448", "disk": "Simulated disk", "j1615": "J1615", "ngc2403": "NGC 2403"}


def band_color(b):
    return {"preserving": GOOD, "conditional": WARN, "distorting": BAD}.get(b, MUTED)


def _defaults_rows(card):
    from .operators import OPERATORS

    groups = {}
    for r in card["rows"]:
        if r["name"] != "reference":
            groups.setdefault(r["name"], []).append(r)
    rows = []
    for name, grp in groups.items():
        defaults = OPERATORS.get(name, {}).get("params", {})

        def dist(r):
            d = 0.0
            for k, v in defaults.items():
                x = r["params"].get(k)
                if isinstance(v, (int, float)) and isinstance(x, (int, float)):
                    d += abs(x - v) / (abs(v) + 1e-9)
                elif x != v:
                    d += 1.0
            return d

        rows.append(min(grp, key=dist))
    return rows


def ladder(card, out):
    rows = sorted(_defaults_rows(card), key=lambda r: -r["data_recovered"])
    n = len(rows)
    fig, ax = plt.subplots(figsize=(7.2, 0.28 * n + 1.0))
    ax.set_xlim(0, 10.2)
    ax.set_ylim(-1.3, n)
    ax.axis("off")
    cols = [("Data recovered", 3.2), ("Structure kept", 5.7), ("Flux visible", 8.2)]
    for lab, x in cols:
        ax.text(x + 0.9, n - 0.2, lab, ha="center", va="bottom", color=MUTED, fontsize=8)
    for k, r in enumerate(rows):
        y = n - 1 - k
        c = band_color(r["band"])
        ax.text(3.05, y, r["label"], ha="right", va="center", fontsize=8, color=INK)
        for (lab, x), val in zip(cols, [r["data_recovered"], r["structure_kept"], r["flux_visible"]]):
            ax.add_patch(Rectangle((x, y - 0.3), 1.8, 0.6, color="#e5e7eb"))
            ax.add_patch(Rectangle((x, y - 0.3), 1.8 * max(min(val, 1), 0), 0.6, color=c))
            ax.text(
                x + 1.85,
                y,
                "%.3f" % val if lab == "Data recovered" else "%.2f" % val,
                va="center",
                fontsize=7.5,
                color=INK,
            )
    b = card["bands"]
    ax.text(
        0.1,
        -1.0,
        "Bands from the controls: preserving >= %.3f (reference control), conditional >= %.3f (blur control), on data recovered"
        % (b["preserving_min"], b["conditional_min"]),
        fontsize=7,
        color=MUTED,
    )
    save_figure(fig, out, dpi=300, bbox_inches="tight")
    plt.close(fig)


def families(card, out):
    groups = {}
    for r in card["rows"]:
        if r["name"] == "reference":
            continue
        numeric = [k for k, v in r["params"].items() if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if not numeric:
            continue
        key = r["name"]
        groups.setdefault(key, []).append(r)
    groups = {k: v for k, v in groups.items() if len(v) >= 3}
    if not groups:
        return False
    n = len(groups)
    ncol = min(4, n)
    nrow = int(np.ceil(n / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(3.0 * ncol, 2.4 * nrow), squeeze=False)
    b = card["bands"]
    for ax, (name, rows) in zip(axes.ravel(), groups.items()):
        keys = [
            k
            for k in rows[0]["params"]
            if isinstance(rows[0]["params"][k], (int, float)) and not isinstance(rows[0]["params"][k], bool)
        ]
        var = max(keys, key=lambda k: len(set(r["params"][k] for r in rows)))
        others = sorted(set(tuple((k, r["params"][k]) for k in rows[0]["params"] if k != var) for r in rows))
        for o in others:
            sub = sorted(
                [r for r in rows if tuple((k, r["params"][k]) for k in rows[0]["params"] if k != var) == o],
                key=lambda r: r["params"][var],
            )
            xs = [r["params"][var] for r in sub]
            tag = ", ".join("%s %s" % kv for kv in o) if o else ""
            ax.plot(xs, [r["data_recovered"] for r in sub], "-o", ms=3, color=INK, label=("data " + tag).strip())
            ax.plot(
                xs, [r["structure_kept"] for r in sub], "--s", ms=3, color=MUTED, label=("structure " + tag).strip()
            )
            ax.plot(xs, [r["flux_visible"] for r in sub], ":^", ms=3, color="#4b6cb7", label=("flux " + tag).strip())
        ax.axhspan(b["preserving_min"], 1.02, color=GOOD, alpha=0.08)
        ax.axhspan(b["conditional_min"], b["preserving_min"], color=WARN, alpha=0.08)
        ax.axhspan(0, b["conditional_min"], color=BAD, alpha=0.06)
        ax.set_ylim(0, 1.02)
        ax.set_title(name, fontsize=9)
        ax.set_xlabel(var, fontsize=8)
        ax.tick_params(labelsize=7)
        if len(others) <= 3:
            ax.legend(fontsize=5.5, frameon=False)
    for ax in axes.ravel()[n:]:
        ax.axis("off")
    fig.tight_layout()
    save_figure(fig, out, dpi=300)
    plt.close(fig)
    return True


def gallery(card, frames_dir, out, max_n=20):
    rows = card["rows"][:max_n]
    ncol = 5
    nrow = int(np.ceil(len(rows) / ncol))
    fig, axes = plt.subplots(nrow, ncol, figsize=(2.0 * ncol, 2.35 * nrow), squeeze=False)
    for ax in axes.ravel():
        ax.axis("off")
    pngs = sorted(glob.glob(os.path.join(frames_dir, "*.png")))
    for ax, r in zip(axes.ravel(), rows):
        png = [p for p in pngs if os.path.basename(p).startswith("%03d_" % r["index"])]
        if png:
            ax.imshow(np.asarray(Image.open(png[0])))
        ax.set_title(r["label"], fontsize=7, pad=2)
        ax.text(
            0.5,
            -0.04,
            "%.2f | %.2f | %d%%" % (r["data_recovered"], r["structure_kept"], round(100 * r["flux_visible"])),
            transform=ax.transAxes,
            ha="center",
            va="top",
            fontsize=7,
            color=band_color(r["band"]),
            fontweight="bold",
        )
    fig.suptitle("Under each frame: data recovered | structure kept | flux visible", fontsize=8, color=MUTED, y=0.995)
    fig.tight_layout()
    save_figure(fig, out, dpi=300)
    plt.close(fig)


def index_figure(paths, out):
    fig, axes = plt.subplots(1, len(paths), figsize=(3.5 * len(paths), 3.1), squeeze=False, sharey=True)
    cols = [INK, "#4b6cb7", "#e9a23b"]
    for n, (ax, p) in enumerate(zip(axes.ravel(), paths)):
        d = json.load(open(p))
        thr = d.get("thresholds", {}).get("beam")
        safe = d.get("safe_angle", {}).get("beam", {})
        stretches = sorted(set(r["stretch"] for r in d["rows"]))
        for k, s in enumerate(stretches):
            sub = sorted([r for r in d["rows"] if r["stretch"] == s], key=lambda r: r["theta"])
            sa = safe.get(str(int(s)))
            limit = ", limit %.1f\N{DEGREE SIGN}" % sa["theta"] if sa and sa.get("status") == "value" else ""
            ax.plot(
                [r["theta"] for r in sub],
                [r["one_minus_ssim"] for r in sub],
                "-o",
                ms=2.5,
                lw=1,
                color=cols[k % 3],
                label="velocity stretch %g%s" % (s, limit),
            )
        if thr is not None:
            ax.axhline(thr, color=GOOD, lw=0.8, ls="--", label="threshold: blur by two beams")
        ax.set_xlabel("Orbit angle (deg)", fontsize=8)
        if n == 0:
            ax.set_ylabel("Index (1 \N{MINUS SIGN} SSIM)", fontsize=8)
        ax.set_ylim(0, 0.64)
        ax.set_xlim(0, 92)
        ax.set_xticks([0, 30, 60, 90])
        ax.tick_params(labelsize=7)
        ax.set_title("Inclination %g\N{DEGREE SIGN}" % d.get("inc_deg"), fontsize=9)
        ax.legend(fontsize=6.2, frameon=False, loc="upper right", handlelength=1.6, borderaxespad=0.2)
        ins = ax.inset_axes([0.12, 0.52, 0.3, 0.42])
        for k, s in enumerate(stretches):
            sub = sorted([r for r in d["rows"] if r["stretch"] == s and r["theta"] <= 6], key=lambda r: r["theta"])
            ins.plot(
                [r["theta"] for r in sub], [r["one_minus_ssim"] for r in sub], "-o", ms=2.5, lw=1, color=cols[k % 3]
            )
            sa = safe.get(str(int(s)))
            if sa and sa.get("status") == "value":
                ins.plot([sa["theta"], sa["theta"]], [0, thr], color=cols[k % 3], lw=0.8, ls=":")
        if thr is not None:
            ins.axhspan(0, thr, color=GOOD, alpha=0.18, lw=0)
            ins.axhline(thr, color=GOOD, lw=0.8, ls="--")
        ins.set_xlim(0, 6.2)
        ins.set_ylim(0, 0.036)
        ins.set_xticks([0, 2, 4, 6])
        ins.set_yticks([0, 0.01, 0.02, 0.03])
        ins.tick_params(labelsize=5.5, length=2)
        ins.set_title("First 6\N{DEGREE SIGN}", fontsize=6, pad=2)
        for side in ("top", "right"):
            ins.spines[side].set_visible(True)
        for side in ins.spines.values():
            side.set_color(RULE)
    fig.tight_layout()
    save_figure(fig, out, dpi=300)
    plt.close(fig)


def equivalence(cube_path, out):
    from .io import load_cube, moment0
    from .render import render

    cube = load_cube(cube_path)
    m0 = moment0(cube)
    ref = render(cube.T, cube.dv)
    ny, nx = m0.shape
    py, px = int(ny * 0.62), int(nx * 0.40)
    spec = cube.T[:, py, px]
    fig, axes = plt.subplots(1, 3, figsize=(8.5, 2.6), gridspec_kw=dict(width_ratios=[1.5, 1, 1]))
    axes[0].fill_between(cube.v, 0, spec, step="mid", alpha=0.3, color="#e9a23b")
    axes[0].step(cube.v, spec, where="mid", color="#e9a23b")
    axes[0].set_xlabel("Velocity (km/s)")
    axes[0].set_ylabel("T (K)")
    axes[0].set_title("Spectrum at one pixel: area %.1f K km/s" % (spec.sum() * cube.dv), fontsize=8)
    for ax, img, t in ((axes[1], m0, "Moment 0 map (spectral-cube)"), (axes[2], ref, "Reference render (cinecube)")):
        ax.imshow(img, origin="lower", cmap="gray")
        ax.plot(px, py, "o", mfc="none", mec="#e9a23b", ms=9)
        ax.set_title(t, fontsize=8)
        ax.axis("off")
    fig.suptitle(
        "Maximum |render - moment 0| = %.1e on a map with a peak of %.1f K km/s" % (np.abs(ref - m0).max(), m0.max()),
        fontsize=8,
        y=1.02,
    )
    fig.tight_layout()
    save_figure(fig, out, dpi=300, bbox_inches="tight")
    plt.close(fig)


def envelope_figure(path, out):
    results = json.load(open(path))
    objs = [r["cube"] for r in results]
    marks = ["o", "s", "D", "^", "v", "P"]
    keys = []
    for r in results:
        for e in r["entries"]:
            if e.get("param") and not e.get("categorical"):
                k = (e["operator"], tuple(sorted((e.get("fixed") or {}).items())))
                if k not in keys:
                    keys.append(k)
    n = len(keys)
    fig, ax = plt.subplots(figsize=(7.2, 0.3 * n + 1.4))
    for i, (op, fixed) in enumerate(keys):
        y = n - 1 - i
        ax.axhline(y, color="#e5e7eb", lw=0.8, zorder=0)
        for j, r in enumerate(results):
            e = next(
                (
                    e
                    for e in r["entries"]
                    if e["operator"] == op and tuple(sorted((e.get("fixed") or {}).items())) == fixed
                ),
                None,
            )
            if e is None:
                continue
            grid = e["grid"]
            for band_key, filled in (("conditional", True), ("preserving", False)):
                b = e[band_key]
                if b["status"] == "none":
                    x, m = -0.04, "x"
                elif b["status"] == "top":
                    x, m = 1.04, ">"
                else:
                    x, m = grid.index(b["value"]) / max(len(grid) - 1, 1), marks[j % len(marks)]
                off = (j - (len(results) - 1) / 2) * 0.16
                ax.plot(
                    x,
                    y + off,
                    marker=m,
                    ms=5 if m in "x>" else 5.5,
                    ls="none",
                    color=plt.cm.tab10(j),
                    mfc=plt.cm.tab10(j) if filled else "white",
                    mew=1.2,
                    zorder=3,
                )
        lab = op + (" (" + ", ".join("%s %s" % kv for kv in fixed) + ")" if fixed else "") + "  [%s]" % e["param"]
        ax.text(-0.08, y, lab, ha="right", va="center", fontsize=7.5, color=INK)
    for j, o in enumerate(objs):
        ax.plot([], [], marker=marks[j % len(marks)], ls="none", color=plt.cm.tab10(j), label=o)
    ax.plot([], [], marker="o", ls="none", color=MUTED, mfc="white", label="Open symbols: limit of the preserving band")
    ax.plot([], [], marker="x", ls="none", color=MUTED, label="x: none, >: top of the grid")
    ax.legend(fontsize=6.5, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.02), ncol=3)
    ax.set_xlim(-0.1, 1.1)
    ax.set_ylim(-0.8, n - 0.2)
    ax.set_yticks([])
    ax.set_xticks([0, 0.5, 1])
    ax.set_xticklabels(["Smallest grid value", "", "Largest"], fontsize=7)
    ax.spines["left"].set_visible(False)
    ax.set_title("Limit of each setting relative to its grid", fontsize=9)
    save_figure(fig, out, dpi=300, bbox_inches="tight")
    plt.close(fig)


ATLAS_OPS = ["reference", "log", "absorb", "colormap", "orbit", "shading"]


def _frame_png(card_path, row):
    pngs = glob.glob(os.path.join(os.path.dirname(card_path), "frames", "%03d_*.png" % row["index"]))
    return pngs[0] if pngs else None


def gallery_atlas(cards, out):
    fig, axes = plt.subplots(
        len(cards), len(ATLAS_OPS), figsize=(2.0 * len(ATLAS_OPS), 2.25 * len(cards)), squeeze=False
    )
    for i, (card_path, card) in enumerate(cards):
        rows = {r["name"]: r for r in _defaults_rows(card)}
        rows["reference"] = card["rows"][0]
        for j, op in enumerate(ATLAS_OPS):
            ax = axes[i, j]
            ax.axis("off")
            r = rows.get(op)
            if r is None:
                continue
            png = _frame_png(card_path, r)
            if png:
                ax.imshow(np.asarray(Image.open(png)))
            if i == 0:
                ax.set_title(r["label"] if op != "reference" else "Reference render", fontsize=7.5, pad=3)
            ax.text(
                0.5,
                -0.05,
                "%.3f | %.2f | %d%%" % (r["data_recovered"], r["structure_kept"], round(100 * r["flux_visible"])),
                transform=ax.transAxes,
                ha="center",
                va="top",
                fontsize=7,
                color=band_color(r["band"]),
                fontweight="bold",
            )
            if j == 0:
                ax.text(
                    -0.06,
                    0.5,
                    card["cube"],
                    transform=ax.transAxes,
                    rotation=90,
                    ha="right",
                    va="center",
                    fontsize=9,
                    color=INK,
                )
    fig.suptitle(
        "Under each frame: data recovered | structure kept | flux visible, colored by band",
        fontsize=8,
        color=MUTED,
        y=0.995,
    )
    fig.tight_layout()
    save_figure(fig, out, dpi=300)
    plt.close(fig)


def atlas(cards, out, json_out):
    from scipy.stats import spearmanr

    objs = [c["cube"] for _, c in cards]
    rows = {c["cube"]: {r["name"]: r for r in _defaults_rows(c)} for _, c in cards}
    ops = [n for n in rows[objs[0]] if all(n in rows[o] for o in objs)]
    vec = {o: [rows[o][n]["data_recovered"] for n in ops] for o in objs}
    n = len(objs)
    mat = np.ones((n, n))
    pairs = []
    for i in range(n):
        for j in range(n):
            if i != j:
                mat[i, j] = spearmanr(vec[objs[i]], vec[objs[j]]).correlation
            if i < j:
                pairs.append(mat[i, j])
    mean_rho = float(np.mean(pairs))
    bands = {nme: [rows[o][nme]["band"] for o in objs] for nme in ops}
    flips = {nme: b for nme, b in bands.items() if len(set(b)) > 1}
    stable = [nme for nme, b in bands.items() if len(set(b)) == 1]

    names = [PILOT_NAME.get(o, o) for o in objs]
    fig = plt.figure(figsize=(2.3 * n + 3.9, 0.27 * len(ops) + 1.5))
    gs = fig.add_gridspec(1, n + 2, width_ratios=[1] * n + [0.42, 1.3], wspace=0.08)
    for k, o in enumerate(objs):
        ax = fig.add_subplot(gs[0, k])
        order = sorted(ops, key=lambda nme: -rows[o][nme]["data_recovered"])
        ax.set_xlim(0, 1.25)
        ax.set_ylim(-0.8, len(ops))
        ax.axis("off")
        b = [c for _, c in cards if c["cube"] == o][0]["bands"]
        ax.set_title(
            "%s\nreference %.3f, blur %.3f" % (names[k], b["preserving_min"], b["conditional_min"]), fontsize=7.5
        )
        for i, nme in enumerate(order):
            r = rows[o][nme]
            y = len(ops) - 1 - i
            ax.add_patch(Rectangle((0, y - 0.32), 1.0, 0.64, color="#e5e7eb"))
            ax.add_patch(
                Rectangle((0, y - 0.32), max(min(r["data_recovered"], 1), 0), 0.64, color=band_color(r["band"]))
            )
            inside = r["data_recovered"] > 0.62
            ax.text(
                0.03,
                y,
                OP_NAME.get(nme, nme),
                va="center",
                fontsize=6.3,
                color="white" if inside and r["band"] != "conditional" else INK,
            )
            ax.text(1.03, y, "%.3f" % r["data_recovered"], va="center", fontsize=6.3, color=INK)
    ax = fig.add_subplot(gs[0, n + 1])
    ax.imshow(mat, vmin=0, vmax=1, cmap="Blues")
    ax.set_xticks(range(n))
    ax.set_yticks(range(n))
    ax.set_xticklabels(names, fontsize=7, rotation=45, ha="right")
    ax.set_yticklabels(names, fontsize=7)
    for i in range(n):
        for j in range(n):
            ax.text(
                j,
                i,
                "%.2f" % mat[i, j],
                ha="center",
                va="center",
                fontsize=7,
                color="white" if mat[i, j] > 0.6 else INK,
            )
    ax.set_title(
        "Rank correlation between the rankings\n(mean of the %d pairs: %.2f)" % (len(pairs), mean_rho), fontsize=7.5
    )
    ax.tick_params(length=0)
    fig.suptitle(
        "%d operators at their default settings, ordered by data recovered on each object" % len(ops),
        fontsize=9,
        y=1.0,
    )
    save_figure(fig, out, dpi=300, bbox_inches="tight")
    plt.close(fig)

    json.dump(
        dict(
            objects=objs,
            operators=ops,
            data_recovered=vec,
            spearman_matrix=mat.tolist(),
            mean_pairwise_spearman=mean_rho,
            pairwise=[(objs[i], objs[j], float(mat[i, j])) for i in range(n) for j in range(i + 1, n)],
            bands=bands,
            band_flips=flips,
            band_stable=stable,
        ),
        open(json_out, "w"),
        indent=1,
    )
    return mean_rho, flips


def main(argv=None):
    ap = argparse.ArgumentParser(description="Draw the figures of the pilot study from the sweep results.")
    ap.add_argument("results", nargs="?", default="results/v1")
    ap.add_argument("out", nargs="?", default="results/v1/figures")
    ap.add_argument("--cube", default="data/l1448_13co.fits", help="Cube for the equivalence figure")
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    made = []
    for card_path in sorted(glob.glob(os.path.join(a.results, "*", "scorecard.json"))):
        card = json.load(open(card_path))
        key = card["cube"]
        ladder(card, os.path.join(a.out, "fig_ladder_%s.png" % key))
        made.append("fig_ladder_%s.png" % key)
        if families(card, os.path.join(a.out, "fig_families_%s.png" % key)):
            made.append("fig_families_%s.png" % key)
        gallery(
            card, os.path.join(os.path.dirname(card_path), "frames"), os.path.join(a.out, "fig_gallery_%s.png" % key)
        )
        made.append("fig_gallery_%s.png" % key)
    cards = [(p, json.load(open(p))) for p in sorted(glob.glob(os.path.join(a.results, "*", "scorecard.json")))]
    if len(cards) >= 2:
        gallery_atlas(cards, os.path.join(a.out, "fig_gallery_atlas.png"))
        made.append("fig_gallery_atlas.png")
        rho, flips = atlas(cards, os.path.join(a.out, "fig_atlas.png"), os.path.join(a.results, "atlas.json"))
        made.append("fig_atlas.png")
        print(
            "agreement: mean pairwise Spearman correlation %.3f, verdict differs between objects for %s"
            % (rho, ", ".join(flips) or "no operator")
        )
    env = os.path.join(a.results, "envelope.json")
    if os.path.exists(env):
        envelope_figure(env, os.path.join(a.out, "fig_envelope.png"))
        made.append("fig_envelope.png")
    idx = sorted(glob.glob(os.path.join(a.results, "index*.json")))
    if idx:
        index_figure(idx, os.path.join(a.out, "fig_index.png"))
        made.append("fig_index.png")
    if os.path.exists(a.cube):
        equivalence(a.cube, os.path.join(a.out, "fig_equivalence.png"))
        made.append("fig_equivalence.png")
    print("made:", ", ".join(made))


if __name__ == "__main__":
    main()
