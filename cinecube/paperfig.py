import argparse
import json
import os

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import FancyArrowPatch, Rectangle

from .decode import decode_frame, ramp_bins, zero_color_lab
from .io import load_cube, moment0, sky_mask
from .metrics import bands_from_controls, controls, score_frame
from .operators import OPERATORS, apply_operator, colormap
from .plotting import BAND_COLOR, BANDS, INK, MUTED, OP_NAME, RULE, TYPE_COLOR, TYPE_MARKER, TYPES, save_figure, style
from .render import norm_disp, render

GOOD, WARN, BAD = BAND_COLOR["preserving"], BAND_COLOR["conditional"], BAND_COLOR["distorting"]
WIDTH, COLUMN = 6.875, 3.25
TYPE_LINE = {
    "spiral_hi": "H I",
    "dwarf_hi": "H I",
    "spiral_co": "CO",
    "disk": "CO",
    "protostar": "CO",
    "cloud": r"$^{13}$CO, NH$_3$",
    "synthetic": "model",
}
OP_SETTING = {
    "threshold": r"$k = 3$",
    "absorb": r"$\tau = 0.35$",
    "colormap": "inferno",
    "grade_teal_orange": r"$q = 0.6$",
    "grade_nonmonotone": r"$q = 0.75$",
    "orbit": r"$\phi = 30°$",
    "dof": r"$w = 3$",
    "shading": r"$q = 0.7$",
    "bloom": r"$g = 1.6$",
    "vignette": r"$q = 0.5$",
    "grain": r"$q = 0.03$",
    "spectral_bin": r"$n = 2$",
    "sky_resample": r"$n = 2$",
}
OPS = [n for n in OPERATORS if n != "reference"]


def op_label(name):
    return OP_NAME[name] + (" (%s)" % OP_SETTING[name] if name in OP_SETTING else "")


def tables(d):
    import pandas as pd

    O = pd.read_csv(os.path.join(d, "objects.csv"))
    S = O[O["in_sample"] == True]
    B = S[S["bands_ok"] == True]
    L = pd.read_csv(os.path.join(d, "limits.csv"))
    L = L[L["id"].isin(B["id"])]
    summ = json.load(open(os.path.join(d, "summary.json")))
    return O, S, B, L, summ


def panel(fig, x, y, text):
    fig.text(x, y, text, fontsize=7.5, fontweight="bold", color=INK, ha="left", va="bottom")


def pipeline(
    cube_path, out, op="absorb", param="tau", grid=(0.1, 0.25, 0.35, 0.5, 1.0, 1.5, 2.0), show=1.0, name=None, dpi=400
):
    style()
    cube = load_cube(cube_path)
    m0 = moment0(cube)
    ref = render(cube.T, cube.dv)
    ref01 = norm_disp(ref)
    mask = sky_mask(m0, cube.sigma_m0, 3.0, cube.valid)
    dec = dict(recipe="jnd", jnd=2.9)
    ctrl = controls(m0, ref, mask, beam_fwhm_px=float(cube.beam_fwhm_px or 2.0), decoder=dec)
    bands = bands_from_controls(ctrl)
    rows = []
    for g in grid:
        fr = apply_operator(cube, op, {param: g})
        rec, rec01 = decode_frame(fr, mode="blind", **dec)
        s = score_frame(m0, ref01, rec, mask, fr["rgb"], zero_color_lab(fr["cmap"]))
        rows.append((g, s["headline"]["data_recovered"], fr, rec))
    pick = min(rows, key=lambda r: abs(r[0] - show))
    inside = [r[1] >= bands["conditional_min"] - 1e-9 for r in rows]
    limit = rows[inside.index(False) - 1][0] if (inside[0] and not all(inside)) else None

    fig = plt.figure(figsize=(WIDTH, 1.62))
    h, y0 = 0.66, 0.17
    w = h * 1.62 / WIDTH
    xs = [0.012, 0.215, 0.405, 0.595]
    ax = [fig.add_axes([x, y0, w, h]) for x in xs]
    for a in ax:
        a.set_xticks([])
        a.set_yticks([])
        for sp in a.spines.values():
            sp.set_visible(False)

    nv = cube.T.shape[0]
    peak = np.argsort(cube.T.reshape(nv, -1).sum(axis=1))[::-1]
    lo, hi = sorted(peak[: max(3, nv // 3)])[0], sorted(peak[: max(3, nv // 3)])[-1]
    chans = [int(round(c)) for c in np.linspace(lo, hi, 4)]
    vmax = float(np.percentile(cube.T[chans], 99.8))
    a = ax[0]
    a.set_xlim(0, 1.36)
    a.set_ylim(0, 1.36)
    for k, c in enumerate(chans[::-1]):
        o = 0.12 * (len(chans) - 1 - k)
        a.imshow(
            np.clip(cube.T[c] / vmax, 0, 1),
            origin="lower",
            cmap="gray",
            vmin=0,
            vmax=1,
            extent=(o, o + 1, o, o + 1),
            zorder=k + 1,
        )
        a.plot([o, o + 1, o + 1, o, o], [o, o, o + 1, o + 1, o], color="white", lw=0.5, zorder=k + 1.5)
    a.annotate(
        "",
        xy=(1.33, 0.27),
        xytext=(1.09, 0.03),
        arrowprops=dict(arrowstyle="-|>", lw=0.6, color=INK, mutation_scale=6),
        zorder=10,
    )
    a.text(1.30, 0.06, r"$v$", fontsize=7, color=INK, ha="center", va="center", zorder=10)

    ax[1].imshow(ref01, origin="lower", cmap="gray", vmin=0, vmax=1)
    ax[2].imshow(pick[2]["rgb"], origin="lower")
    ax[3].imshow(norm_disp(pick[3]), origin="lower", cmap="gray", vmin=0, vmax=1)

    centers01, _, _ = ramp_bins("gray", 2.9, 1024)
    lg = fig.add_axes([xs[3], 0.065, w, 0.045])
    edges = np.linspace(0, 1, len(centers01) + 1)
    for i, c in enumerate(centers01):
        lg.axvspan(edges[i], edges[i + 1], color=colormap(np.array([c]), "gray")[0], lw=0)
    lg.set_xlim(0, 1)
    lg.set_xticks([])
    lg.set_yticks([])
    for sp in lg.spines.values():
        sp.set_linewidth(0.4)
        sp.set_color(MUTED)
    fig.text(
        xs[3] + w / 2, 0.012, "%d readable levels" % len(centers01), ha="center", va="bottom", fontsize=6, color=MUTED
    )

    titles = [r"(a) cube $T(x,y,v)$", r"(b) reference $I_0 = M_0$", r"(c) frame $F$", r"(d) read back $\hat{M}$"]
    for a, t in zip(ax, titles):
        fig.text(a.get_position().x0 + w / 2, y0 + h + 0.035, t, ha="center", va="bottom", fontsize=7, color=INK)
    labels = [r"$\sum_v$", r"$\mathcal{O}_p$", r"$\mathcal{R}$"]
    for i, t in enumerate(labels):
        x0, x1 = xs[i] + w + 0.004, xs[i + 1] - 0.004
        if i == 0:
            x0 += 0.36 * w * 0.2
        fig.add_artist(
            FancyArrowPatch(
                (x0, y0 + h / 2),
                (x1, y0 + h / 2),
                transform=fig.transFigure,
                arrowstyle="-|>",
                mutation_scale=7,
                lw=0.7,
                color=INK,
            )
        )
        fig.text(
            0.5 * (x0 + x1),
            y0 + h / 2 + 0.04,
            t,
            ha="center",
            va="bottom",
            fontsize=7.5,
            color=INK,
            math_fontfamily="dejavusans",
        )

    e = fig.add_axes([0.826, y0 + 0.02, 0.128, h - 0.02])
    gx = [r[0] for r in rows]
    gy = [r[1] for r in rows]
    lo_y = min(0.0, min(gy) - 0.05)
    e.axhspan(bands["preserving_min"], 1.03, color=GOOD, alpha=0.30, lw=0)
    e.axhspan(bands["conditional_min"], bands["preserving_min"], color=WARN, alpha=0.20, lw=0)
    e.axhspan(lo_y, bands["conditional_min"], color=BAD, alpha=0.13, lw=0)
    e.axhline(bands["preserving_min"], color=GOOD, lw=0.8)
    e.axhline(bands["conditional_min"], color=WARN, lw=0.8)
    e.plot(gx, gy, "-", color=INK, lw=0.7, zorder=3)
    e.plot(gx, gy, "o", color=INK, ms=2.6, zorder=4)
    e.plot([pick[0]], [pick[1]], "o", mfc="white", mec=INK, ms=5.2, mew=0.8, zorder=3.5)
    if limit is not None:
        e.axvline(limit, color=MUTED, lw=0.6, ls=(0, (3, 2)))
        e.text(limit, lo_y + 0.03, " limit", fontsize=6, color=MUTED, ha="left", va="bottom")
    xr = max(gx) * 1.06
    e.text(
        xr * 1.03,
        bands["preserving_min"],
        r"$\rho_{\mathrm{ref}}$",
        fontsize=6.5,
        color=INK,
        ha="left",
        va="center",
        clip_on=False,
    )
    e.text(
        xr * 1.03,
        bands["conditional_min"],
        r"$\rho_{\mathrm{blur}}$",
        fontsize=6.5,
        color=INK,
        ha="left",
        va="center",
        clip_on=False,
    )
    e.text(
        xr * 0.97,
        0.5 * (bands["conditional_min"] + bands["preserving_min"]),
        "conditional",
        fontsize=6,
        color=INK,
        ha="right",
        va="center",
    )
    e.text(
        xr * 0.03, 0.5 * (lo_y + bands["conditional_min"]), "distorting", fontsize=6, color=INK, ha="left", va="center"
    )
    e.set_xlim(0, xr)
    e.set_ylim(lo_y, 1.03)
    e.set_xlabel(r"setting $p$ (optical depth $\tau$)" if op == "absorb" else "setting $p$", fontsize=6.5, labelpad=1.5)
    e.set_ylabel(r"data recovered $\rho$", fontsize=6.5, labelpad=1.5)
    e.tick_params(labelsize=6, length=2, width=0.5, pad=1.5)
    for sp in ("top", "right"):
        e.spines[sp].set_visible(False)
    fig.text(0.826 + 0.064, y0 + h + 0.035, "(e) score, bands, limit", ha="center", va="bottom", fontsize=7, color=INK)

    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    save_figure(fig, out, dpi=dpi)
    plt.close(fig)
    return dict(
        cube=name or os.path.basename(cube_path),
        shape=list(cube.T.shape),
        shown=pick[0],
        shown_score=float(pick[1]),
        limit=limit,
        reference=float(bands["preserving_min"]),
        blur=float(bands["conditional_min"]),
        levels=int(len(centers01)),
        scores={str(g): float(s) for g, s, _, _ in rows},
    )


def verdicts(tables_dir, out):
    style()
    O, S, B, L, summ = tables(tables_dir)
    share = {o: [float((B["b_" + o] == b).mean()) for b in BANDS] for o in OPS}
    order = sorted(OPS, key=lambda o: (share[o][2], -share[o][0]))
    types = [(g, lab, int((B["group"] == g).sum())) for g, lab in TYPES]
    n = len(order)
    H = 2.52
    left, wbar, gap, cell, top, bottom = 1.50, 2.22, 0.20, 0.385, 0.36, 0.44
    wheat = cell * len(types)
    rows_h = H - top - bottom
    hatch_color = "#d27c89"
    fig = plt.figure(figsize=(WIDTH, H))
    ax = fig.add_axes([left / WIDTH, bottom / H, wbar / WIDTH, rows_h / H])
    for k, o in enumerate(order):
        y = n - 1 - k
        x = 0.0
        for b, v in zip(BANDS, share[o]):
            if v <= 0:
                continue
            if b == "distorting":
                ax.barh(
                    y,
                    100 * v,
                    left=100 * x,
                    height=0.74,
                    color=BAND_COLOR[b],
                    edgecolor=hatch_color,
                    linewidth=0,
                    hatch="///",
                )
            ax.barh(
                y,
                100 * v,
                left=100 * x,
                height=0.74,
                color="none" if b == "distorting" else BAND_COLOR[b],
                edgecolor="white",
                linewidth=0.5,
            )
            if v >= 0.085:
                ax.text(
                    100 * (x + v / 2),
                    y,
                    "%.0f" % (100 * v),
                    ha="center",
                    va="center",
                    fontsize=5.6,
                    color=INK if b == "conditional" else "white",
                    bbox=dict(boxstyle="square,pad=0.1", fc=BAND_COLOR[b], ec="none") if b == "distorting" else None,
                )
            x += v
    ax.set_ylim(-0.6, n - 0.4)
    ax.set_xlim(0, 100)
    ax.set_yticks(range(n))
    ax.set_yticklabels([op_label(o) for o in order[::-1]], fontsize=6.5)
    ax.tick_params(axis="y", length=0, pad=3)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xlabel("share of the %d objects with bands (%%)" % len(B))
    ax.spines["left"].set_visible(False)
    yl = (bottom + rows_h + 0.035) / H
    x0 = left / WIDTH
    for k, b in enumerate(BANDS):
        xx = x0 + k * 0.112
        if b == "distorting":
            fig.patches.append(
                Rectangle(
                    (xx, yl + 0.004),
                    0.012,
                    0.030,
                    transform=fig.transFigure,
                    fc=BAND_COLOR[b],
                    ec=hatch_color,
                    lw=0,
                    hatch="///",
                )
            )
        else:
            fig.patches.append(
                Rectangle((xx, yl + 0.004), 0.012, 0.030, transform=fig.transFigure, fc=BAND_COLOR[b], ec="none")
            )
        fig.text(xx + 0.016, yl, b, fontsize=6.5, color=INK, ha="left", va="bottom")
    panel(fig, 0.004, 1 - 0.17 / H, "(a) Verdict at the default setting")

    hx = left + wbar + gap
    hm = fig.add_axes([hx / WIDTH, bottom / H, wheat / WIDTH, rows_h / H])
    M = np.array([[float((B[B["group"] == g]["b_" + o] == "distorting").mean()) for g, _, _ in types] for o in order])
    cmap = LinearSegmentedColormap.from_list("d", ["#ffffff", "#f3d6da", BAND_COLOR["distorting"]])
    hm.pcolormesh(
        np.arange(len(types) + 1),
        np.arange(n + 1),
        M[::-1],
        cmap=cmap,
        vmin=0,
        vmax=1,
        edgecolors="white",
        linewidth=0.8,
    )
    for i in range(n):
        for j in range(len(types)):
            v = M[i, j]
            hm.text(
                j + 0.5,
                n - 1 - i + 0.5,
                "%.0f" % (100 * v),
                ha="center",
                va="center",
                fontsize=5.6,
                color="white" if v > 0.55 else (INK if v > 0 else "#a3a8b1"),
            )
    hm.set_xlim(0, len(types))
    hm.set_ylim(-0.6 + 0.5, n - 0.4 + 0.5)
    hm.set_xticks([])
    hm.set_yticks([])
    for sp in hm.spines.values():
        sp.set_visible(False)
    for j, (g, lab, k) in enumerate(types):
        fig.text(
            (hx + cell * (j + 0.5)) / WIDTH,
            (bottom - 0.035) / H,
            lab.split(", ")[0] + "\n" + TYPE_LINE[g] + "\n$n$ = %d" % k,
            ha="center",
            va="top",
            fontsize=6.0,
            color=INK,
            linespacing=1.08,
        )
    panel(fig, (hx + 0.02) / WIDTH, 1 - 0.17 / H, "(b) Share distorting, by object type (%)")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    save_figure(fig, out)
    plt.close(fig)
    return dict(order=order, share={o: share[o] for o in order}, n=len(B), types=[(g, k) for g, _, k in types])


LIMIT_PANELS = [
    ("orbit", None, r"Orbit, by stretch $a$", r"angle $\phi$ (deg)"),
    ("orbit", "theta", r"Orbit ($a = 1$)", r"angle $\phi$ (deg)"),
    ("absorb", "tau", "Absorption", r"optical depth $\tau$"),
    ("threshold", "k", "Noise threshold", r"threshold $k$ ($\sigma$)"),
    ("shading", "strength", "Lambert shading", r"strength $q$"),
    ("grain", "sigma", "Film grain", r"amplitude $q$"),
]


def survival(L, knob, grid, ids=None):
    d = L[L["knob"] == knob]
    if ids is not None:
        d = d[d["id"].isin(ids)]
    top = (d["status"] == "top").to_numpy()
    val = (d["status"] == "value").to_numpy()
    lim = d["limit"].to_numpy(dtype=float)
    return [100.0 * float((top | (val & (lim >= p - 1e-9))).mean()) for p in grid]


def limits(tables_dir, out, sweep="sweeps/v2.yaml"):
    import yaml

    from .sensitivity import default_params

    style()
    O, S, B, L, summ = tables(tables_dir)
    grids = {e["name"]: e.get("grid", {}) for e in yaml.safe_load(open(sweep))["operators"]}
    defaults = default_params(sweep)
    groups = [(g, lab, B[B["group"] == g]["id"]) for g, lab in TYPES if g != "synthetic"]
    n = len(LIMIT_PANELS)
    left, right, top, bottom, hgap, ph = 0.40, 0.07, 0.33, 0.29, 0.17, 0.82
    H = top + ph + bottom
    pw = (WIDTH - left - right - (n - 1) * hgap) / n
    fig = plt.figure(figsize=(WIDTH, H))
    out_data = {}
    for k, (op, param, title, xlabel) in enumerate(LIMIT_PANELS):
        c = k
        ax = fig.add_axes([(left + c * (pw + hgap)) / WIDTH, bottom / H, pw / WIDTH, ph / H])
        ax.axhline(50, color=RULE, lw=0.5, zorder=0)
        if param is None:
            grid = [v for v in grids["orbit"]["theta"] if v <= 20]
            for a, ls, mk in ((1, "-", "o"), (2, (0, (4, 1.5)), "s"), (3, (0, (1, 1.2)), "^")):
                y = survival(L, "orbit_aspect%d" % a, grid)
                ax.plot(
                    grid, y, color=INK, lw=1.1, ls=ls, marker=mk, ms=2.4, mew=0, label=r"$a = %d$" % a, clip_on=False
                )
                out_data["orbit_aspect%d" % a] = dict(zip(grid, y))
            ax.legend(
                loc="upper right", frameon=False, handlelength=2.3, borderaxespad=0.0, labelspacing=0.15, fontsize=6.0
            )
        else:
            knob = "orbit_aspect1" if op == "orbit" else op
            grid = [v for v in grids[op][param] if op != "orbit" or v <= 20]
            for g, lab, ids in groups:
                ax.plot(
                    grid,
                    survival(L, knob, grid, ids),
                    color=TYPE_COLOR[g],
                    lw=0.8,
                    marker=TYPE_MARKER[g],
                    ms=2.0,
                    mew=0,
                    alpha=0.95,
                    clip_on=False,
                )
            y = survival(L, knob, grid)
            ax.plot(grid, y, color=INK, lw=1.4, marker="o", ms=2.6, mew=0, clip_on=False, zorder=5)
            out_data[knob] = dict(zip(grid, y))
            d = defaults[op].get(param)
            if d is not None and op != "orbit":
                ax.axvline(d, color=MUTED, lw=0.6, ls=(0, (2, 1.6)), zorder=1)
        ax.set_ylim(0, 104)
        ax.set_yticks([0, 50, 100])
        if c:
            ax.set_yticklabels([])
        lo, hi = min(grid), max(grid)
        pad = 0.04 * (hi - lo)
        ax.set_xlim(lo - pad, hi + pad)
        if op == "orbit":
            ax.set_xticks([0, 5, 10, 15, 20])
        elif op == "dof":
            ax.set_xticks([0.5, 2, 4, 6, 8])
            ax.set_xticklabels(["0.5", "2", "4", "6", "8"])
        elif op == "absorb":
            ax.set_xticks([0.1, 0.5, 1, 1.5, 2])
            ax.set_xticklabels(["0.1", "0.5", "1", "1.5", "2"])
        elif len(grid) <= 5:
            ax.set_xticks(grid)
            ax.set_xticklabels(["%g" % v for v in grid])
        ax.set_xlabel(xlabel, fontsize=6.5)
        ax.set_title(title, fontsize=6.8, pad=3, loc="left", color=INK)
    fig.text(0.006, (bottom + ph / 2) / H, "within the limit (%)", rotation=90, ha="left", va="center", fontsize=7)
    handles = [plt.Line2D([], [], color=INK, lw=1.4, marker="o", ms=2.6, mew=0, label="All (%d)" % len(B))]
    handles += [
        plt.Line2D(
            [], [], color=TYPE_COLOR[g], lw=0.9, marker=TYPE_MARKER[g], ms=2.4, mew=0, label="%s (%d)" % (lab, len(ids))
        )
        for g, lab, ids in groups
    ]
    handles += [plt.Line2D([], [], color=MUTED, lw=0.6, ls=(0, (2, 1.6)), label="default")]
    fig.legend(
        handles=handles,
        loc="upper center",
        ncol=len(handles),
        frameon=False,
        bbox_to_anchor=(0.5, 1.005),
        columnspacing=1.3,
        handlelength=1.7,
        handletextpad=0.5,
        fontsize=6.5,
    )
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    save_figure(fig, out)
    plt.close(fig)
    return out_data


EXPLAIN_ROWS = [
    ("ceiling", r"reference line $\rho_{\mathrm{ref}}$"),
    ("beam_blur", r"blur line $\rho_{\mathrm{blur}}$"),
    ("lim_orbit_aspect1", "limit: orbit"),
    ("lim_absorb", "limit: absorption"),
    ("lim_dof", "limit: depth of field"),
    ("lim_shading", "limit: Lambert shading"),
    ("lim_threshold", "limit: noise threshold"),
]


def explain(tables_dir, out):
    style()
    O, S, B, L, summ = tables(tables_dir)
    H = 1.76
    fig = plt.figure(figsize=(WIDTH, H))
    top, bottom = 0.25, 0.40
    ph = H - top - bottom

    gm = summ["rank_agreement"]["group_matrix"]
    order = [g for g, _ in TYPES]
    idx = [gm["groups"].index(g) for g in order]
    M = np.array(gm["mean"], dtype=float)[np.ix_(idx, idx)]
    x0, w = 0.52, ph
    ax = fig.add_axes([x0 / WIDTH, bottom / H, w / WIDTH, ph / H])
    cmap = LinearSegmentedColormap.from_list("b", ["#ffffff", "#c9dcea", BAND_COLOR["preserving"]])
    ax.pcolormesh(
        np.arange(8), np.arange(8), M[::-1], cmap=cmap, vmin=0.45, vmax=1.0, edgecolors="white", linewidth=0.7
    )
    for i in range(7):
        for j in range(7):
            ax.text(
                j + 0.5,
                6 - i + 0.5,
                ("%.2f" % M[i, j])[1:] if M[i, j] < 0.995 else "1.0",
                ha="center",
                va="center",
                fontsize=5.2,
                color="white" if M[i, j] > 0.78 else INK,
                fontweight="bold" if i == j else "normal",
            )
    short = ["Sp. H I", "Dw. H I", "Sp. CO", "Disks", "Protost.", "Clouds", "Simul."]
    ax.set_xticks(np.arange(7) + 0.5)
    ax.set_yticks(np.arange(7) + 0.5)
    ax.set_xticklabels(short, rotation=40, ha="right", rotation_mode="anchor", fontsize=5.8)
    ax.set_yticklabels(short[::-1], fontsize=5.8)
    ax.tick_params(length=0, pad=2)
    for sp in ax.spines.values():
        sp.set_visible(False)
    panel(fig, 0.004, 1 - 0.16 / H, "(a) Agreement of rankings")

    x1 = x0 + w + 0.56
    w1 = 1.26
    ax = fig.add_axes([x1 / WIDTH, bottom / H, w1 / WIDTH, ph / H])
    for g, lab in TYPES:
        d = S[S["group"] == g]
        ok = d["bands_ok"].to_numpy(dtype=bool)
        ax.scatter(
            d["m0_snr"][ok],
            d["ceiling"][ok],
            s=5.5,
            marker=TYPE_MARKER[g],
            color=TYPE_COLOR[g],
            linewidths=0,
            alpha=0.9,
            zorder=3,
        )
        ax.scatter(
            d["m0_snr"][~ok],
            d["ceiling"][~ok],
            s=7.5,
            marker=TYPE_MARKER[g],
            facecolors="none",
            edgecolors=TYPE_COLOR[g],
            linewidths=0.6,
            zorder=4,
        )
    ax.set_xscale("log")
    ax.set_xlim(8, 2000)
    ax.set_ylim(0.48, 1.012)
    ax.set_xticks([10, 100, 1000])
    ax.set_xticklabels(["10", "100", "1000"])
    ax.set_xlabel(r"peak signal to noise of $M_0$")
    ax.set_ylabel(r"reference line $\rho_{\mathrm{ref}}$")
    rs = summ["what_predicts_bands_all_sample"]["ceiling"]["spearman"]["log_m0_snr"]["rho"]
    ax.text(
        0.04,
        0.06,
        r"$r_s = %.2f$" % rs + "\n" + r"$n = %d$" % len(S),
        transform=ax.transAxes,
        fontsize=6.3,
        color=INK,
        ha="left",
        va="bottom",
        linespacing=1.2,
    )
    panel(fig, (x1 - 0.46) / WIDTH, 1 - 0.16 / H, "(b) Reference line and depth")

    x2 = x1 + w1 + 1.17
    w2 = 0.88
    ax = fig.add_axes([x2 / WIDTH, bottom / H, w2 / WIDTH, ph / H])
    wp = summ["what_predicts"]
    n = len(EXPLAIN_ROWS)
    bars = [
        ("r2_group", "object type", "#c3c7cf"),
        ("r2_covariates", "data properties", "#6b7280"),
        ("r2_both", "both", INK),
    ]
    for k, (key, lab) in enumerate(EXPLAIN_ROWS):
        y = n - 1 - k
        for j, (f, _, col) in enumerate(bars):
            ax.barh(y + 0.27 - 0.27 * j, wp[key][f], height=0.25, color=col, linewidth=0)
    ax.set_yticks(range(n))
    ax.set_yticklabels([lab for _, lab in EXPLAIN_ROWS][::-1], fontsize=6.0)
    ax.tick_params(axis="y", length=0, pad=3)
    ax.set_xlim(0, 0.8)
    ax.set_xticks([0, 0.2, 0.4, 0.6, 0.8])
    ax.set_xticklabels(["0", ".2", ".4", ".6", ".8"])
    ax.set_ylim(-0.6, n - 0.4)
    ax.set_xlabel(r"variance explained ($R^2$ on ranks)")
    ax.spines["left"].set_visible(False)
    xl = x2 - 0.20
    for lab, col in (("type", bars[0][2]), ("data", bars[1][2]), ("both", bars[2][2])):
        fig.patches.append(
            Rectangle((xl / WIDTH, 1 - 0.135 / H), 0.07 / WIDTH, 0.07 / H, transform=fig.transFigure, fc=col, ec="none")
        )
        fig.text((xl + 0.09) / WIDTH, 1 - 0.16 / H, lab, fontsize=6.0, color=INK, ha="left", va="bottom")
        xl += 0.33
    panel(fig, (x2 - 1.10) / WIDTH, 1 - 0.16 / H, "(c) Type or data")

    x3 = x2 + w2 + 0.46
    w3 = WIDTH - x3 - 0.10
    ax = fig.add_axes([x3 / WIDTH, bottom / H, w3 / WIDTH, ph / H])
    reps = summ["repeats"]
    same = [
        r["same_verdict"]
        for r in reps
        if r["first"]["survey"] in ("LITTLE THINGS",) and r["second"]["survey"] == "THINGS"
    ]
    other = [
        r["same_verdict"]
        for r in reps
        if not (r["first"]["survey"] in ("LITTLE THINGS",) and r["second"]["survey"] == "THINGS")
    ]
    for xpos, vals, col in ((0, same, INK), (1, other, "#8a909b")):
        vals = sorted(vals)
        seen = {}
        for v in vals:
            j = seen.get(v, 0)
            seen[v] = j + 1
            ax.plot([xpos + 0.17 * (j - (vals.count(v) - 1) / 2)], [v], "o", ms=3.4, color=col, mew=0, clip_on=False)
        ax.plot([xpos - 0.3, xpos + 0.3], [np.median(vals)] * 2, color=col, lw=0.9)
    ax.set_xlim(-0.55, 1.55)
    ax.set_ylim(0, 17.6)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(
        ["same\ntelescope\n$n$ = %d" % len(same), "other tel.\nor line\n$n$ = %d" % len(other)],
        fontsize=5.8,
        linespacing=1.05,
    )
    ax.set_yticks([0, 5, 10, 15, 17])
    ax.set_yticklabels(["0", "5", "10", "15", "17"])
    ax.set_ylabel("equal verdicts (of 17)")
    ax.tick_params(axis="x", length=0)
    panel(fig, (x3 - 0.38) / WIDTH, 1 - 0.16 / H, "(d) Repeats")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    save_figure(fig, out)
    plt.close(fig)
    return dict(same=sorted(same), other=sorted(other), matrix=M.round(3).tolist())


TEASER_OBJECTS = [("phangs_ngc0628", "NGC 628", "spiral, CO"), ("dsharp_hd163296", "HD 163296", "disk")]
TEASER_OPS = ["reference", "colormap", "log", "threshold", "mip", "shading", "bloom", "orbit"]
TEASER_TITLE = {"reference": "Reference", "colormap": "Colormap (inferno)", "orbit": "Orbit (30°)"}


def teaser(tables_dir, work, out, objects=TEASER_OBJECTS, ops=TEASER_OPS, sweep="sweeps/v2.yaml", dpi=400):
    from .sensitivity import default_params

    style()
    O, S, B, L, summ = tables(tables_dir)
    O = O.set_index("id")
    defaults = default_params(sweep)
    nr, nc = len(objects), len(ops)
    left, right, top, gap, under = 0.19, 0.01, 0.16, 0.045, 0.15
    cell = (WIDTH - left - right - (nc - 1) * gap) / nc
    H = top + nr * (cell + under) + 0.02
    fig = plt.figure(figsize=(WIDTH, H))
    for i, (oid, name, kind) in enumerate(objects):
        cube = load_cube(os.path.join(work, oid + ".fits"), name=oid, n_edge=3)
        y = H - top - (i + 1) * cell - i * under
        fig.text(
            0.075 / WIDTH,
            (y + cell / 2) / H,
            "%s (%s)" % (name, kind),
            rotation=90,
            ha="center",
            va="center",
            fontsize=6.5,
            color=INK,
        )
        for j, op in enumerate(ops):
            fr = apply_operator(cube, op, dict(defaults.get(op, {})))
            x = left + j * (cell + gap)
            ax = fig.add_axes([x / WIDTH, y / H, cell / WIDTH, cell / H])
            ax.imshow(np.clip(fr["rgb"], 0, 1), origin="lower", interpolation="nearest")
            ax.set_xticks([])
            ax.set_yticks([])
            for sp in ax.spines.values():
                sp.set_visible(False)
            if op == "reference":
                rho, band = float(O.loc[oid, "ceiling"]), "preserving"
            else:
                rho, band = float(O.loc[oid, "d_" + op]), str(O.loc[oid, "b_" + op])
            fig.patches.append(
                Rectangle(
                    (x / WIDTH, (y - 0.115) / H),
                    0.095 / WIDTH,
                    0.095 / H,
                    transform=fig.transFigure,
                    fc=BAND_COLOR[band],
                    ec="none",
                )
            )
            fig.text(
                (x + 0.0475) / WIDTH,
                (y - 0.0675) / H,
                band[0].upper(),
                fontsize=5.6,
                fontweight="bold",
                color=INK if band == "conditional" else "white",
                ha="center",
                va="center",
            )
            fig.text(
                (x + 0.135) / WIDTH,
                (y - 0.0675) / H,
                (r"$\rho_{\mathrm{ref}}$ = %.3f" if op == "reference" else r"$\rho$ = %.3f") % rho,
                fontsize=6.0,
                color=INK,
                ha="left",
                va="center",
            )
            if i == 0:
                fig.text(
                    (x + cell / 2) / WIDTH,
                    (H - top + 0.03) / H,
                    TEASER_TITLE.get(op, OP_NAME.get(op, "")),
                    fontsize=6.5,
                    color=INK,
                    ha="center",
                    va="bottom",
                )
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    save_figure(fig, out, dpi=dpi)
    plt.close(fig)
    return dict(height=H, cell=cell)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Draw the figures of the paper from the frozen tables and the working cubes."
    )
    ap.add_argument(
        "which", nargs="?", default="all", choices=["all", "pipeline", "verdicts", "limits", "explain", "teaser"]
    )
    ap.add_argument("--tables", default="results/frozen/v2/tables")
    ap.add_argument(
        "--work",
        default="results/v2/work",
        help="Folder with the working cubes, needed for the overview figure and the teaser",
    )
    ap.add_argument("--out", default="paper/figures")
    ap.add_argument("--cube", default="things_ngc2403", help="Object shown in the overview figure")
    a = ap.parse_args(argv)
    todo = ["teaser", "pipeline", "verdicts", "limits", "explain"] if a.which == "all" else [a.which]
    for w in todo:
        out = os.path.join(a.out, "fig_%s.pdf" % w)
        if w == "pipeline":
            r = pipeline(os.path.join(a.work, a.cube + ".fits"), out)
            print(
                "%s  %s  shown tau %g (%.3f), limit %s, reference %.3f, blur %.3f, %d levels"
                % (out, r["shape"], r["shown"], r["shown_score"], r["limit"], r["reference"], r["blur"], r["levels"])
            )
        elif w == "verdicts":
            r = verdicts(a.tables, out)
            print("%s  %d objects, most faithful %s, least %s" % (out, r["n"], r["order"][0], r["order"][-1]))
        elif w == "limits":
            r = limits(a.tables, out)
            print("%s  orbit within the limit at 4 deg: %.0f%%" % (out, r["orbit_aspect1"][4]))
        elif w == "explain":
            r = explain(a.tables, out)
            print("%s  repeats: same telescope %s, other %s" % (out, r["same"], r["other"]))
        else:
            r = teaser(a.tables, a.work, out)
            print("%s  %.2f in tall" % (out, r["height"]))


if __name__ == "__main__":
    main()
