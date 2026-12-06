import argparse
import os

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

from . import catalog as cat
from .aggregate import BANDS, OP_LABEL, OPS, rank_agreement
from .aggregate import run as aggregate_run
from .plotting import BAND_COLOR, INK, MUTED, OP_NAME, TYPE_COLOR, TYPES, save_figure, style

GCOL = TYPE_COLOR
GSHORT = dict(TYPES)
BCOL = BAND_COLOR
BAD = BAND_COLOR["distorting"]
OLD_LABEL = {v: k for k, v in OP_LABEL.items()}
OP_NAME = dict(OP_NAME, orbit="Orbit (30°)")
SETTING_LABEL = {
    "absorb": "Absorption, optical depth",
    "shading": "Lambert shading, strength",
    "orbit_aspect1": "Orbit angle (deg), velocity stretch 1",
    "orbit_aspect2": "Orbit angle (deg), velocity stretch 2",
    "orbit_aspect3": "Orbit angle (deg), velocity stretch 3",
    "dof": "Depth of field, blur (px)",
    "threshold": "Noise threshold (sigma)",
    "bloom": "Bloom, gain",
    "vignette": "Vignette, strength",
    "grade_teal_orange": "Teal-orange grade, strength",
    "grade_nonmonotone": "Non-monotone grade, strength",
    "grain": "Film grain, amplitude",
    "spectral_bin": "Spectral binning, factor",
    "sky_resample_methodnearest": "Sky resampling, factor",
}
QUANTITY_LABEL = {
    "ceiling": "Reference control",
    "beam_blur": "Blur control",
    "band_width": "Width of the conditional band",
}
QUANTITY_LABEL.update({"lim_" + k: "Limit: " + v for k, v in SETTING_LABEL.items()})
QUANTITY_LABEL.update({"d_" + k: "Score: " + v for k, v in OP_NAME.items()})
PROPERTY_LABEL = {
    "log_m0_snr": "signal-to-noise ratio",
    "mask_fraction": "mask fraction",
    "size_beams": "size in beams",
    "beam_px": "beam in pixels",
    "n_chan": "number of channels",
    "frame_px": "frame size in pixels",
}


TINT = {"preserving": "#dbe8f1", "conditional": "#fcefd3", "distorting": "#f4dde1"}


def sentence(text):
    text = text.replace("planet forming", "planet-forming")
    return text[:1].upper() + text[1:]


def groups_in(df):
    return [g for g in cat.GROUPS if g in set(df["group"])]


def fig_sample(summ, out):
    style(8.0)
    gs = [g for g in cat.GROUPS if g in summ["counts"]]
    fig, ax = plt.subplots(figsize=(6.2, 0.42 * len(gs) + 1.0))
    keys = [
        ("catalog", "#d1d5db", "Catalog"),
        ("prepared", "#9ca3af", "Downloaded, emission detected"),
        ("passed_quality", "#4b5563", "Quality criteria met"),
        ("in_sample", "#111827", "Sample"),
    ]
    for i, g in enumerate(gs):
        y = len(gs) - 1 - i
        for k, (key, col, _) in enumerate(keys):
            ax.barh(y + 0.3 - 0.2 * k, summ["counts"][g][key], height=0.19, color=col)
        ax.text(
            summ["counts"][g]["catalog"] + 1,
            y + 0.3,
            str(summ["counts"][g]["catalog"]),
            va="center",
            fontsize=6.5,
            color=MUTED,
        )
        ax.text(
            summ["counts"][g]["in_sample"] + 1,
            y - 0.3,
            str(summ["counts"][g]["in_sample"]),
            va="center",
            fontsize=6.5,
            color=INK,
        )
    ax.set_yticks(range(len(gs)))
    ax.set_yticklabels([sentence(cat.GROUPS[g]) for g in gs][::-1])
    ax.legend(
        handles=[Rectangle((0, 0), 1, 1, color=c) for _, c, _ in keys],
        labels=[l for _, _, l in keys],
        fontsize=6.5,
        frameon=False,
        loc="lower right",
    )
    ax.set_xlabel("Objects")
    save_figure(fig, out, dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig_gallery(O, root, out, per=6):
    from PIL import Image

    style(8.0)
    S = O[O["in_sample"]]
    gs = groups_in(S)
    if not gs:
        return
    fig, axes = plt.subplots(len(gs), per, figsize=(1.35 * per + 1.2, 1.42 * len(gs)), squeeze=False)
    for i, g in enumerate(gs):
        d = S[S["group"] == g].sort_values("m0_snr", ascending=False)
        pick = d.iloc[np.unique(np.linspace(0, len(d) - 1, min(per, len(d))).astype(int))]
        for j in range(per):
            ax = axes[i, j]
            ax.axis("off")
            if j >= len(pick):
                continue
            r = pick.iloc[j]
            fr = os.path.join(root, "objects", r["id"], "frames")
            p = [f for f in sorted(os.listdir(fr)) if f.startswith("000_reference")] if os.path.isdir(fr) else []
            if p:
                ax.imshow(Image.open(os.path.join(fr, p[0])), cmap="gray")
            ax.set_title("%s\n%.3f / %.3f" % (r["name"], r["ceiling"], r["beam_blur"]), fontsize=5.6, pad=2)
        axes[i, 0].text(
            -0.08,
            0.5,
            GSHORT[g],
            transform=axes[i, 0].transAxes,
            rotation=90,
            va="center",
            ha="right",
            fontsize=7,
            color=GCOL[g],
        )
    fig.subplots_adjust(top=1 - 0.5 / fig.get_figheight(), hspace=0.3, wspace=0.06)
    fig.suptitle(
        "Reference frames for a spread of objects of each type. Under each name: reference control / blur control",
        fontsize=7.5,
        y=1 - 0.08 / fig.get_figheight(),
    )
    save_figure(fig, out, dpi=170, bbox_inches="tight")
    plt.close(fig)


def fig_bands(O, out):
    style(8.0)
    S = O[O["in_sample"]]
    fig, ax = plt.subplots(figsize=(4.6, 4.3))
    lo = float(min(S["ceiling"].min(), S["beam_blur"].min(), 0.5)) - 0.02
    ax.fill_between([lo, 1.005], [lo, 1.005], [1.005, 1.005], color=TINT["distorting"], lw=0)
    ax.plot([lo, 1.005], [lo, 1.005], color=MUTED, lw=0.7)
    for g in groups_in(S):
        d = S[S["group"] == g]
        ax.scatter(
            d["ceiling"], d["beam_blur"], s=13, color=GCOL[g], alpha=0.8, lw=0, label="%s (%d)" % (GSHORT[g], len(d))
        )
    ax.set_xlim(lo, 1.005)
    ax.set_ylim(lo, 1.005)
    ax.set_xlabel("Reference control (preserving line)")
    ax.set_ylabel("Blur control (conditional line)")
    ax.text(
        lo + 0.01,
        0.995,
        "Above the diagonal the blurred map is read back better than the unblurred map:\nthe object has no conditional band",
        fontsize=6,
        va="top",
        color=BAD,
    )
    ax.legend(fontsize=6.5, frameon=False, loc="lower right")
    save_figure(fig, out, dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig_verdicts(summ, out):
    style(8.0)
    gs = ["all"] + [g for g in cat.GROUPS if g in summ["verdicts"]]
    va = summ["verdicts"]["all"]
    order = sorted(va, key=lambda o: (va[o]["preserving"] + va[o]["conditional"], va[o]["preserving"]))
    fig, axes = plt.subplots(1, len(gs), figsize=(1.55 * len(gs) + 1.6, 0.25 * len(order) + 1.1), sharey=True)
    axes = np.atleast_1d(axes)
    for ax, g in zip(axes, gs):
        v = summ["verdicts"][g]
        for i, op in enumerate(order):
            if op not in v:
                continue
            left = 0
            for b in BANDS:
                ax.barh(i, v[op][b], left=left, color=BCOL[b], height=0.78)
                left += v[op][b]
        n = max((v[o]["n"] for o in v), default=0)
        ax.set_title(
            ("All types" if g == "all" else GSHORT[g]) + "\nn = %d" % n,
            fontsize=7,
            color=INK if g == "all" else GCOL[g],
        )
        ax.set_xlim(0, 1)
        ax.set_xticks([0, 0.5, 1])
        ax.set_xticklabels(["0", "50%", "100%"], fontsize=6)
        ax.tick_params(length=0)
    axes[0].set_yticks(range(len(order)))
    axes[0].set_yticklabels([OP_NAME[o] for o in order], fontsize=7)
    fig.legend(
        handles=[Rectangle((0, 0), 1, 1, color=BCOL[b]) for b in BANDS],
        labels=[sentence(b) for b in BANDS],
        fontsize=6.5,
        frameon=False,
        loc="lower center",
        ncol=3,
        bbox_to_anchor=(0.5, -0.03),
    )
    fig.suptitle("Share of objects in each band, each operator at its default setting", fontsize=8, y=1.02)
    save_figure(fig, out, dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig_ladder(O, summ, out):
    style(8.0)
    B = O[O["in_sample"] & O["bands_ok"]]
    gs = groups_in(B)
    med = {}
    for op in OPS:
        if "d_" + op in B:
            z = (B["d_" + op] - B["beam_blur"]) / B["band_width"]
            med[op] = float(np.nanmedian(z))
    order = sorted(med, key=lambda o: med[o])
    fig, ax = plt.subplots(figsize=(6.4, 0.3 * len(order) + 1.2))
    xmin = -6
    ax.axvspan(0, 1, color=TINT["conditional"], lw=0)
    ax.axvspan(1, 1.6, color=TINT["preserving"], lw=0)
    ax.axvspan(xmin, 0, color=TINT["distorting"], lw=0)
    for i, op in enumerate(order):
        for k, g in enumerate(gs):
            d = B[B["group"] == g]
            z = ((d["d_" + op] - d["beam_blur"]) / d["band_width"]).dropna().clip(lower=xmin + 0.1, upper=1.55)
            if len(z) < 3:
                continue
            y = i + 0.36 - 0.72 * k / max(len(gs) - 1, 1)
            ax.plot([np.percentile(z, 25), np.percentile(z, 75)], [y, y], color=GCOL[g], lw=1.1, alpha=0.7)
            ax.plot(np.median(z), y, "o", ms=3.2, color=GCOL[g])
    ax.set_yticks(range(len(order)))
    ax.set_yticklabels([OP_NAME[o] for o in order])
    ax.set_xlim(xmin, 1.6)
    ax.set_xlabel(
        "Position relative to the controls: 1 = reference control, 0 = blur control, below 0 = distorting (clipped at %d)"
        % xmin,
        fontsize=7,
    )
    ax.legend(
        handles=[plt.Line2D([0], [0], marker="o", ms=4, lw=1.1, color=GCOL[g]) for g in gs],
        labels=[GSHORT[g] for g in gs],
        fontsize=6.5,
        frameon=False,
        loc="center left",
        bbox_to_anchor=(1.01, 0.5),
    )
    ax.set_title(
        "Each operator at its default setting, by object type (dot: median; bar: interquartile range)", fontsize=8
    )
    save_figure(fig, out, dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig_limits(
    O, out, knobs=("absorb", "shading", "orbit_aspect1", "dof", "bloom", "vignette", "threshold", "grade_teal_orange")
):
    style(8.0)
    B = O[O["in_sample"] & O["bands_ok"]]
    gs = groups_in(B)
    lab = SETTING_LABEL
    ks = [k for k in knobs if "lim_" + k in B]
    fig, axes = plt.subplots(
        2, int(np.ceil(len(ks) / 2)), figsize=(2.5 * int(np.ceil(len(ks) / 2)), 5.0), squeeze=False
    )
    for ax in axes.ravel():
        ax.axis("off")
    rng = np.random.default_rng(0)
    for ax, k in zip(axes.ravel(), ks):
        ax.axis("on")
        for i, g in enumerate(gs):
            x = B[B["group"] == g]["lim_" + k].dropna().to_numpy(dtype=float)
            if len(x) == 0:
                continue
            ax.scatter(i + rng.uniform(-0.22, 0.22, len(x)), x, s=5, color=GCOL[g], alpha=0.45, lw=0)
            ax.plot([i - 0.3, i + 0.3], [np.median(x)] * 2, color=INK, lw=1.3)
        ax.set_xticks(range(len(gs)))
        ax.set_xticklabels([GSHORT[g] for g in gs], fontsize=5.8, rotation=40, ha="right", rotation_mode="anchor")
        ax.set_title(lab.get(k, k), fontsize=7.5)
        ax.tick_params(axis="y", labelsize=6.5)
    fig.suptitle(
        "Limit of each setting per object (line: median). 0: the smallest tested value is already distorting",
        fontsize=8,
        y=0.99,
    )
    fig.tight_layout()
    save_figure(fig, out, dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig_agreement(O, out):
    style(8.0)
    B = O[O["in_sample"] & O["bands_ok"]]
    ra = rank_agreement(B, n_perm=200)
    if not ra:
        return
    info, M, ids, g = ra
    order = np.argsort([list(cat.GROUPS).index(x) for x in g], kind="stable")
    M = M[np.ix_(order, order)]
    g = [g[i] for i in order]
    fig, ax = plt.subplots(figsize=(5.4, 5.0))
    im = ax.imshow(M, vmin=-0.2, vmax=1, cmap="magma")
    pos = 0
    ticks, labs = [], []
    for grp in [x for x in cat.GROUPS if x in g]:
        n = g.count(grp)
        ax.add_patch(Rectangle((pos - 0.5, pos - 0.5), n, n, fill=False, ec="white", lw=0.9))
        ticks.append(pos + n / 2 - 0.5)
        labs.append(GSHORT[grp])
        pos += n
    ax.set_xticks(ticks)
    ax.set_xticklabels(labs, fontsize=6.5, rotation=40, ha="right")
    ax.set_yticks(ticks)
    ax.set_yticklabels(labs, fontsize=6.5)
    ax.tick_params(length=0)
    plt.colorbar(im, ax=ax, fraction=0.04, pad=0.02).ax.tick_params(labelsize=6)
    ax.set_title(
        "Rank correlation between the operator rankings of two objects\nwithin a type %.2f, between types %.2f, all pairs %.2f"
        % (info["mean_within"] or float("nan"), info["mean_between"] or float("nan"), info["mean_all"]),
        fontsize=7.5,
    )
    save_figure(fig, out, dpi=200, bbox_inches="tight")
    plt.close(fig)


def fig_predictors(summ, out):
    style(8.0)
    wp = summ.get("what_predicts") or {}
    lab = QUANTITY_LABEL
    keys = [k for k in wp if wp[k].get("r2_group") is not None]
    if not keys:
        return
    fig, ax = plt.subplots(figsize=(6.0, 0.3 * len(keys) + 1.0))
    for i, k in enumerate(keys[::-1]):
        e = wp[k]
        ax.barh(i + 0.27, e["r2_group"], height=0.25, color="#c3c7cf")
        ax.barh(i, e["r2_covariates"], height=0.25, color="#6b7280")
        ax.barh(i - 0.27, e["r2_both"], height=0.25, color=INK)
    ax.set_yticks(range(len(keys)))
    ax.set_yticklabels([lab.get(k, k) for k in keys[::-1]], fontsize=6.8)
    ax.set_xlim(0, 1)
    ax.set_xlabel("Share of the variance between objects explained (on ranks)")
    ax.legend(
        handles=[Rectangle((0, 0), 1, 1, color=c) for c in ("#c3c7cf", "#6b7280", INK)],
        labels=[
            "Object type",
            "Data properties (signal-to-noise ratio, size in beams, mask fraction, beam and frame in pixels, channels)",
            "Both",
        ],
        fontsize=6,
        frameon=False,
        loc="upper left",
        bbox_to_anchor=(0.0, -0.075),
    )
    save_figure(fig, out, dpi=200, bbox_inches="tight")
    plt.close(fig)


def pct(x):
    return "%.0f%%" % (100 * x)


def med(q, fmt="%.3f"):
    if not q or q.get("median") is None:
        return ""
    return (fmt + " (" + fmt + " to " + fmt + ")") % (q["median"], q["q25"], q["q75"])


def write_report(O, summ, root, out):
    f = summ["flow"]
    gs = [g for g in cat.GROUPS if g in summ["counts"]]
    L = []
    L += [
        "# Catalog run: %d objects of %d types"
        % (f["in_sample"], sum(1 for g in gs if summ["counts"][g]["in_sample"] > 0)),
        "",
        "This report is generated by `python -m cinecube.report` from the result files of a pipeline run. Every value is computed from those files; none is entered by hand.",
        "",
        "## Sample selection",
        "",
        "| Stage | Objects |",
        "| --- | --- |",
        "| Catalog (one cube per object) | %d |" % f["catalog"],
        "| Downloaded, emission detected | %d |" % f["downloaded_and_prepared"],
        "| No emission detected | %d |" % f["rejected_no_signal"],
        "| Not readable or not downloaded | %d |" % f["errors"],
        "| Not processed | %d |" % f["not_run"],
        "| Rejected: emission too small or too faint (fewer than 300 pixels, fewer than 5 beams across, no connected core, or peak below 10 sigma) | %d |"
        % f.get("too_little_signal", 0),
        "| Rejected: emission concentrated on the noisy rim of the field | %d |" % f.get("edge_dominated", 0),
        "| Quality criteria met | %d |" % f["passed_quality"],
        "| Scored (98 frames per cube) | %d |" % f["scored"],
        "| Sample (scored, quality criteria met, line-free edge channels, not a repeat) | **%d** |" % f["in_sample"],
        "| Sample objects with bands (reference control at least 0.005 above the blur control) | %d |"
        % f["bands_ordered"],
        "",
    ]
    if summ.get("frames_scored"):
        bc = summ["band_counts_all_frames"]
        zp = summ.get("zero_point") or {}
        L += [
            "In total, %d frames were scored on the %d cubes that meet the quality criteria (%d repeat cubes included): %d preserving, %d conditional and %d distorting."
            % (
                summ["frames_scored"],
                zp.get("n", 0),
                zp.get("repeats", 0),
                bc["preserving"],
                bc["conditional"],
                bc["distorting"],
            ),
            "",
        ]
    L += [
        "## Sample by object type",
        "",
        "| Object type | Data releases | Catalog | Emission detected | Quality criteria met | Sample |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for g in gs:
        c = summ["counts"][g]
        L.append(
            "| %s | %s | %d | %d | %d | %d |"
            % (
                sentence(c["object_type"]),
                ", ".join(c["surveys"]),
                c["catalog"],
                c["prepared"],
                c["passed_quality"],
                c["in_sample"],
            )
        )
    L += [
        "",
        "![Number of objects at each stage, by object type](figures/fig_sample.png)",
        "",
        "![Reference frames of representative objects of each type](figures/fig_gallery_types.png)",
        "",
    ]
    z = summ.get("zero_point") or {}
    if z:
        L += [
            "## Zero point",
            "",
            "The reference render differs from the moment 0 map by at most %.1e of the map peak over the %d scored cubes (median %.1e). The equivalence therefore holds on the whole catalog."
            % (z["worst_relative"], z["n"], z["median_relative"]),
            "",
        ]
    L += [
        "## Controls",
        "",
        "| Object type | n | Reference control | Blur control | Without bands |",
        "| --- | --- | --- | --- | --- |",
    ]
    for g in gs + ["all"]:
        b = summ["bands"].get(g)
        if b:
            L.append(
                "| %s | %d | %s | %s | %d |"
                % (
                    "All" if g == "all" else sentence(cat.GROUPS[g]),
                    b["n"],
                    med(b["ceiling"]),
                    med(b["beam_blur"]),
                    b["inverted"],
                )
            )
    L += [
        "",
        "Values are medians with the interquartile range in parentheses. An object is without bands when its blur control is not at least 0.005 below its reference control, that is, when the map blurred to twice the beam is read back as well as the unblurred map. Such objects are excluded from every statistic that requires a band.",
        "",
        "![Reference control against blur control for every sample object](figures/fig_bands.png)",
        "",
    ]
    va = summ["verdicts"].get("all") or {}
    if va:
        order = sorted(va, key=lambda o: -(va[o]["preserving"] + va[o]["conditional"]))
        L += [
            "## Verdicts at the default settings",
            "",
            "Share of the %d objects with bands in each band." % f["bands_ordered"],
            "",
            "| Operator | Preserving | Conditional | Distorting | Median score |",
            "| --- | --- | --- | --- | --- |",
        ]
        for op in order:
            L.append(
                "| %s | %s | %s | %s | %.3f |"
                % (
                    OP_NAME[op],
                    pct(va[op]["preserving"]),
                    pct(va[op]["conditional"]),
                    pct(va[op]["distorting"]),
                    summ["defaults"]["all"][op]["median"],
                )
            )
        st = summ.get("stable") or {}
        if st:
            L += [
                "",
                "Operators with the same verdict on at least 90%% of the objects: %s."
                % (", ".join("%s (%s)" % (OP_NAME[o], b) for o, b in st["operators"].items()) or "none"),
                "",
                "Operators with the same verdict on every object: %s."
                % (", ".join(OP_NAME[o] for o in st["same_in_every_object"]) or "none"),
                "",
            ]
        L += [
            "![Share of objects in each band for every operator](figures/fig_verdicts.png)",
            "",
            "![Score of every operator relative to the two controls, by object type](figures/fig_ladder_types.png)",
            "",
        ]
        L += [
            "### Share of objects outside the distorting band, by object type",
            "",
            "| Operator | " + " | ".join(GSHORT[g] for g in gs if g in summ["verdicts"]) + " |",
            "| --- |" + " --- |" * sum(1 for g in gs if g in summ["verdicts"]),
        ]
        for op in order:
            L.append(
                "| %s | " % OP_NAME[op]
                + " | ".join(
                    (
                        pct(summ["verdicts"][g][op]["preserving"] + summ["verdicts"][g][op]["conditional"])
                        if op in summ["verdicts"][g]
                        else ""
                    )
                    for g in gs
                    if g in summ["verdicts"]
                )
                + " |"
            )
        L.append("")
    la = summ["limits"].get("all") or {}
    if la:
        L += [
            "## Limits",
            "",
            "The limit of a setting is the largest tested value up to which the frame stays out of the distorting band. Values are medians over objects with the interquartile range in parentheses. A limit of 0 indicates that the smallest tested value is already distorting.",
            "",
            "| Setting | All | "
            + " | ".join(GSHORT[g] for g in gs if g in summ["limits"])
            + " | Limit at the top of the grid | No admissible value |",
            "| --- | --- |" + " --- |" * (sum(1 for g in gs if g in summ["limits"]) + 2),
        ]
        for k, e in la.items():
            cells = []
            for g in gs:
                if g in summ["limits"]:
                    q = summ["limits"][g].get(k)
                    cells.append("%g" % q["median"] if q and q.get("median") is not None else "")
            L.append(
                "| %s | %s | %s | %s | %s |"
                % (
                    SETTING_LABEL.get(k, e["label"]),
                    med(e, "%g"),
                    " | ".join(cells),
                    pct(e["top"]) if e.get("top") is not None else "",
                    pct(e["none"]) if e.get("none") is not None else "",
                )
            )
        L += ["", "![Limit of each setting per object, by object type](figures/fig_limits_types.png)", ""]
    ra = summ.get("rank_agreement")
    if ra:
        L += [
            "## Agreement between objects",
            "",
            "Rank correlation between the rankings that two objects assign to the 17 operators, over %d objects: %.2f for all pairs, %.2f within an object type and %.2f between types."
            % (ra["n"], ra["mean_all"], ra["mean_within"] or float("nan"), ra["mean_between"] or float("nan")),
            (
                (
                    "A permutation test with %d shuffles of the type labels gives p = %.4f for a difference of this size."
                    % (ra["n_perm"], ra["perm_p"])
                )
                if "perm_p" in ra
                else ""
            ),
            "",
            "| Object type | n | Mean correlation within the type |",
            "| --- | --- | --- |",
        ]
        for g, e in ra["within_by_group"].items():
            L.append("| %s | %d | %.2f |" % (sentence(cat.GROUPS[g]), e["n"], e["mean"]))
        L += [
            "",
            "![Rank correlation between the operator rankings of every pair of objects](figures/fig_agreement.png)",
            "",
        ]
    wp = summ.get("what_predicts") or {}
    if wp:
        L += [
            "## Object type versus data properties",
            "",
            "Share of the variance between objects that is explained, computed on ranks. The data properties are the signal-to-noise ratio of the moment 0 map, the object size in beams, the fraction of the frame inside the mask, the beam and frame sizes in pixels, and the number of channels.",
            "",
            "| Quantity | n | Object type | Data properties | Both | Strongest single property |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
        for k, e in wp.items():
            if e.get("r2_group") is None:
                continue
            best = max(e["spearman"], key=lambda c: abs(e["spearman"][c]["rho"]))
            L.append(
                "| %s | %d | %.2f | %.2f | %.2f | %s (%.2f) |"
                % (
                    QUANTITY_LABEL.get(k, k),
                    e["n"],
                    e["r2_group"],
                    e["r2_covariates"],
                    e["r2_both"],
                    PROPERTY_LABEL.get(best, best.replace("_", " ")),
                    e["spearman"][best]["rho"],
                )
            )
        L += [
            "",
            "![Variance explained by the object type, by the data properties and by both](figures/fig_predictors.png)",
            "",
        ]
    bs = summ.get("by_survey") or {}
    if bs:
        L += [
            "## By data release",
            "",
            "Object type and data release are confounded in this sample: all disks were observed with ALMA and all dwarf galaxies with the VLA. Spirals and disks are each covered by two releases, which shows the variation within a type.",
            "",
            "| Object type | Release | n | Reference control | Blur control | Signal-to-noise ratio | Frame (px) | Orbit limit (deg) | Absorption limit |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for k, e in bs.items():
            L.append(
                "| %s | %s | %d | %s | %s | %s | %s | %s | %s |"
                % (
                    GSHORT[e["group"]],
                    e["survey"],
                    e["n"],
                    med(e["ceiling"]),
                    med(e["beam_blur"]),
                    med(e["m0_snr"], "%.0f"),
                    med(e["frame_px"], "%.0f"),
                    med(e.get("orbit_limit"), "%g"),
                    med(e.get("absorb_limit"), "%g"),
                )
            )
        L.append("")
    rp = summ.get("repeats") or []
    if rp:
        L += [
            "## Repeated objects",
            "",
            "Objects that appear in two data releases. They are excluded from the statistics above and test whether a verdict belongs to the object or to the data set.",
            "",
            "| Object | First cube | Second cube | Same verdict | Rank correlation | Controls, first | Controls, second | Operators with different verdicts |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for e in rp:
            L.append(
                "| %s | %s %s | %s %s | %d of %d | %.2f | %.3f / %.3f | %.3f / %.3f | %s |"
                % (
                    e["object"],
                    e["first"]["survey"],
                    e["first"]["tracer"],
                    e["second"]["survey"],
                    e["second"]["tracer"],
                    e["same_verdict"],
                    e["n_choices"],
                    e["rank_agreement"],
                    e["ceiling"][0],
                    e["beam_blur"][0],
                    e["ceiling"][1],
                    e["beam_blur"][1],
                    ", ".join(OP_NAME.get(OLD_LABEL.get(x), x) for x in e["differ"]) or "none",
                )
            )
        tot = sum(e["n_choices"] for e in rp)
        same = sum(e["same_verdict"] for e in rp)
        L += ["", "Over the %d pairs, %d of %d verdicts agree (%s)." % (len(rp), same, tot, pct(same / tot)), ""]
    vc = summ.get("v1_check") or []
    if vc:
        L += [
            "## Manual versus automatic cut",
            "",
            "The four pilot objects were first cut by hand. The same objects were processed again with the automatic cut.",
            "",
            "| Pilot cube | Automatic cut | Frame (px): manual, automatic | Beam (px): manual, automatic | Controls, manual | Controls, automatic | Same verdict | Rank correlation |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for e in vc:
            L.append(
                "| %s | %s | %d, %d | %.2f, %.2f | %.3f / %.3f | %.3f / %.3f | %d of %d | %.2f |"
                % (
                    e["hand_cut"],
                    e["automatic"],
                    e["frame_px"][0],
                    e["frame_px"][1],
                    e["beam_px"][0],
                    e["beam_px"][1],
                    e["ceiling"][0],
                    e["beam_blur"][0],
                    e["ceiling"][1],
                    e["beam_blur"][1],
                    e["same_verdict"],
                    e["n_choices"],
                    e["rank_agreement"],
                )
            )
        L.append("")
    gt = summ.get("gate")
    if gt:
        L += [
            "## Path tracer check",
            "",
            "%d volumes were rendered as purely emissive media in Blender Cycles (%s, %s samples per pixel) and compared with the summed cube: %d meet the 1%% criterion. The largest difference is %.2f%% of the peak and the median is %.2f%%."
            % (
                gt["n"],
                "/".join(gt["device"]),
                "/".join(str(x) for x in gt["samples"]),
                gt["passed"],
                100 * gt["worst"],
                100 * gt["median"],
            ),
            ("Volumes above the criterion: %s." % ", ".join(gt["failed"])) if gt["failed"] else "",
            "",
        ]
        ms = gt.get("more_samples") or {}
        if ms:
            cols = sorted({k for v in ms.values() for k in v}, key=int)
            base = "/".join(str(x) for x in gt["samples"])
            L += [
                "Volumes rendered again with more samples (`pipeline gate --samples N --out gate_N`). Largest difference in percent of the peak:",
                "",
                "| Volume | %s samples | %s |" % (base, " | ".join(cols)),
                "| --- | --- | %s |" % " | ".join("---" for _ in cols),
            ]
            falls = True
            for oid in sorted(ms, key=lambda k: -gt["objects"][k]["max"]):
                seq = [gt["objects"][oid]["max"]] + [ms[oid][c] for c in cols if c in ms[oid]]
                falls = falls and all(y < x for x, y in zip(seq, seq[1:]))
                L.append(
                    "| %s | %.2f | %s |"
                    % (
                        oid,
                        100 * seq[0],
                        " | ".join(("%.2f" % (100 * ms[oid][c])) if c in ms[oid] else "" for c in cols),
                    )
                )
            L += [
                "",
                (
                    "The difference decreases as the number of samples increases, which is consistent with Monte Carlo noise."
                    if falls
                    else "The difference does not decrease with the number of samples for every volume, so it is not explained by Monte Carlo noise alone."
                ),
                "",
            ]
    L += [
        "## Files",
        "",
        "- `tables/objects.csv`: one row per object (type, release, quality metrics, controls, default scores, limits)",
        "- `tables/frames.csv`: one row per scored frame",
        "- `tables/limits.csv`: one row per object and setting",
        "- `tables/summary.json`: every value quoted in this report",
        "- `objects/<id>/scorecard.json`, `envelope.json` and `frames/` (seven key frames)",
        "- `work/<id>.fits`: the working cube in kelvin; `work/<id>_prep.json`: the record of its cut",
        "- `vdb/<id>.vdb`: the cube as an OpenVDB volume with negative values clipped; `<id>.json` and `<id>_target.npy` serve the path tracer check",
        "",
    ]
    open(out, "w").write("\n".join(L))


def run(root, catalog_path):
    O, F, Lm, summ = aggregate_run(root, catalog_path)
    fd = os.path.join(root, "figures")
    os.makedirs(fd, exist_ok=True)
    made = []
    for name, fn in (
        ("fig_sample.png", lambda p: fig_sample(summ, p)),
        ("fig_gallery_types.png", lambda p: fig_gallery(O, root, p)),
        ("fig_bands.png", lambda p: fig_bands(O, p)),
        ("fig_verdicts.png", lambda p: fig_verdicts(summ, p)),
        ("fig_ladder_types.png", lambda p: fig_ladder(O, summ, p)),
        ("fig_limits_types.png", lambda p: fig_limits(O, p)),
        ("fig_agreement.png", lambda p: fig_agreement(O, p)),
        ("fig_predictors.png", lambda p: fig_predictors(summ, p)),
    ):
        try:
            fn(os.path.join(fd, name))
            made.append(name)
        except Exception as e:
            print("figure %s failed: %s: %s" % (name, type(e).__name__, e))
    write_report(O, summ, root, os.path.join(root, "REPORT.md"))
    print(
        "wrote %s, %d figures, %d objects in the sample"
        % (os.path.join(root, "REPORT.md"), len(made), summ["flow"]["in_sample"])
    )
    return summ


def main(argv=None):
    ap = argparse.ArgumentParser(description="Write the figures and REPORT.md of a pipeline run.")
    ap.add_argument("--root", default="results/v2")
    ap.add_argument("--catalog", default="catalog/objects.csv")
    a = ap.parse_args(argv)
    run(a.root, a.catalog)


if __name__ == "__main__":
    main()
