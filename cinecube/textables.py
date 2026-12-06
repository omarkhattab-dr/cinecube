import argparse
import csv
import os
import statistics

import yaml

from .operators import FAMILIES, OPERATORS

TYPES = [
    ("spiral_hi", "Spiral galaxies, atomic gas"),
    ("dwarf_hi", "Dwarf galaxies, atomic gas"),
    ("spiral_co", "Spiral galaxies, molecular gas"),
    ("disk", "Planet-forming disks"),
    ("protostar", "Protostars and outflows"),
    ("cloud", "Molecular clouds"),
    ("synthetic", "Simulated disks"),
]
CITE = {
    "THINGS": "walter2008things",
    "LITTLE THINGS": "hunter2012little",
    "HALOGAS": "heald2011halogas",
    "PHANGS-ALMA": "leroy2021phangs",
    "exoALMA": "teague2025exoalma1",
    "DSHARP": "andrews2018dsharp",
    "VANDAM Orion": "tobin2020vandam",
    "MASSES": "stephens2018masses",
    "COMPLETE": "ridge2006complete",
    "GAS": "friesen2017gas",
}
FAMILY = {
    "transfer": "Transfer",
    "compositing": "Compositing",
    "color": "Color",
    "camera": "Camera",
    "dof": "Focus",
    "lighting": "Lighting",
    "post": "Post",
    "resampling": "Resampling",
}
OPS = {
    "clip": "Clip at zero",
    "log": "Log stretch",
    "asinh": "Asinh stretch",
    "threshold": "Noise threshold",
    "absorb": "Absorption",
    "mip": "Maximum intensity",
    "colormap": "Colormap",
    "grade_teal_orange": "Teal-orange grade",
    "grade_nonmonotone": "Non-monotone grade",
    "orbit": "Orbit",
    "dof": "Depth of field",
    "shading": "Lambert shading",
    "bloom": "Bloom",
    "vignette": "Vignette",
    "grain": "Film grain",
    "spectral_bin": "Spectral binning",
    "sky_resample": "Sky resampling",
}
STAGE = {"volume": "V", "image": "I"}
STAGE_OF = {"sky_resample": "M"}
SYMBOL = {
    ("threshold", "k"): r"$k$",
    ("absorb", "tau"): r"$\tau$",
    ("grade_teal_orange", "strength"): r"$q$",
    ("grade_nonmonotone", "mix"): r"$q$",
    ("orbit", "theta"): r"$\phi$",
    ("orbit", "aspect"): r"$a$",
    ("dof", "sigma"): r"$w$",
    ("shading", "strength"): r"$q$",
    ("bloom", "gain"): r"$g$",
    ("vignette", "strength"): r"$q$",
    ("grain", "sigma"): r"$q$",
    ("spectral_bin", "factor"): r"$n$",
    ("sky_resample", "factor"): r"$n$",
}
DEFINITION = {
    "clip": r"$T \mapsto T^{+}$",
    "log": r"$T \mapsto \log_{10}(1 + T^{+}/\sigma)$",
    "asinh": r"$T \mapsto \operatorname{asinh}(T^{+}/\sigma)$",
    "threshold": r"$T \mapsto T\,[\,T > k\sigma\,]$",
    "absorb": r"\cref{eq:absorb}",
    "mip": r"$I = \max_k T(x,y,v_k)$",
    "colormap": r"gray ramp replaced by $c$",
    "grade_teal_orange": r"$F \mapsto (1-q)\,F + q\,g(L)$",
    "grade_nonmonotone": r"$F \mapsto (1-q)\,F + q\,(1 - |2L - 1|)$",
    "orbit": r"\cref{eq:orbit}",
    "dof": r"channel $k$ blurred by $G_{w_k}$,\; $w_k = w\,|k - k_0|/k_0$",
    "shading": r"$T \mapsto T\,(1 - q + q\lambda)$,\; $\lambda = (\hat{\mathbf{n}}\cdot\boldsymbol{\ell})^{+}$",
    "bloom": r"$F \mapsto F + g\;G_{7} * (F - 0.35)^{+}$",
    "vignette": r"$F \mapsto F\,(1 - q\,r^{2})$",
    "grain": r"$F \mapsto F + \mathcal{N}(0, q^{2})$",
    "spectral_bin": r"mean of $n$ adjacent channels",
    "sky_resample": r"$I_0$ reduced $n$ times, then restored",
}
CONTROLS = [
    ("ceiling", "Reference"),
    ("beam_blur", r"Blur, FWHM $2b$"),
    ("ctrl_random_ramp", r"Wrong ramp, $\gamma = 0.5$"),
    ("ctrl_shuffled", "Shuffled pixels"),
    ("ctrl_noise_only", "Noise only"),
]
SENS_OPS = [("orbit", "Orbit"), ("mip", "MIP"), ("shading", "Shad."), ("threshold", "Thr."), ("log", "Log")]
MIN_BAND = 0.005


def yes(v):
    return str(v).strip().lower() in ("true", "1")


def num(v):
    return ("%g" % v) if isinstance(v, (int, float)) else str(v)


def on_grid(default, values):
    if isinstance(default, (int, float)) and all(isinstance(v, (int, float)) for v in values):
        return min(values, key=lambda v: abs(v - default))
    return default


def signed(v):
    s = "%.3f" % v
    return "0.000" if s == "-0.000" else s


def data_table(objects):
    bold = lambda n: r"\textbf{%d}" % n
    out = [
        r"\begin{tabular*}{\linewidth}{@{\extracolsep{\fill}}lrrr@{}}",
        r"\toprule",
        r" & \multicolumn{3}{c}{Number of objects} \\",
        r"\cmidrule{2-4}",
        r"Object type and data release & Catalog & Sample & With bands \\",
        r"\midrule",
    ]
    tot = [0, 0, 0]
    for k, (g, label) in enumerate(TYPES):
        surveys = []
        for r in objects:
            if r["group"] == g and r["survey"] not in surveys:
                surveys.append(r["survey"])
        rows = []
        for s in surveys:
            sel = [r for r in objects if r["group"] == g and r["survey"] == s and r["role"] != "repeat"]
            if not sel:
                continue
            n = [
                len(sel),
                sum(yes(r["in_sample"]) for r in sel),
                sum(yes(r["in_sample"]) and yes(r["bands_ok"]) for r in sel),
            ]
            rows.append((s, n))
        rows.sort(key=lambda x: -x[1][1])
        sub = [sum(r[1][i] for r in rows) for i in range(3)]
        tot = [a + b for a, b in zip(tot, sub)]
        if k:
            out.append(r"\addlinespace")
        if all(s not in CITE for s, _ in rows):
            out.append(r"\textbf{%s} (this work) & %s & %s & %s \\" % (label, *map(bold, sub)))
            continue
        out.append(r"\textbf{%s} & %s & %s & %s \\" % (label, *map(bold, sub)))
        for s, n in rows:
            out.append(r"\hspace{1em}%s~\cite{%s} & %d & %d & %d \\" % (s, CITE[s], *n))
    out += [r"\midrule", r"\textbf{Total} & %s & %s & %s \\" % tuple(map(bold, tot)), r"\bottomrule", r"\end{tabular*}"]
    return "\n".join(out) + "\n"


def operator_table(cfg):
    grids = {e["name"]: e.get("grid", {}) for e in cfg["operators"]}
    out = [r"\begin{tabular}{@{}lllll@{}}", r"\toprule", r"Family & Operator & Stage & Definition & Settings \\"]
    n = 0
    for fam in FAMILIES:
        first = True
        for name, spec in OPERATORS.items():
            if spec["family"] != fam:
                continue
            parts = []
            for k, values in grids.get(name, {}).items():
                default = on_grid(spec["params"].get(k), values)
                vals = ", ".join(r"\textbf{%s}" % num(v) if v == default else num(v) for v in values)
                sym = SYMBOL.get((name, k))
                parts.append("%s: %s" % (sym, vals) if sym else vals)
            if first:
                out.append(r"\midrule")
            out.append(
                r"%s & %s & %s & %s & %s \\"
                % (
                    FAMILY[fam] if first else "",
                    OPS[name],
                    STAGE_OF.get(name, STAGE[spec["kind"]]),
                    DEFINITION[name],
                    "; ".join(parts) if parts else "--",
                )
            )
            first = False
            n += 1
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out) + "\n", n


def sci(v):
    m, e = ("%.1e" % v).split("e")
    return r"$%s \times 10^{%d}$" % (m, int(e))


def validation_table(objects, summ, repro):
    sample = [r for r in objects if yes(r["in_sample"])]
    ind = r"\hspace{0.5em}"
    out = [
        r"\begin{tabular}{@{}lrr@{}}",
        r"\toprule",
        r"Check & $n$ & Result \\",
        r"\midrule",
        r"\multicolumn{3}{@{}l}{\textit{Controls: median $\rho$ [quartiles]}} \\",
    ]
    for key, label in CONTROLS:
        v = sorted(float(r[key]) for r in sample if r[key] not in ("", "nan"))
        q = statistics.quantiles(v, n=4, method="inclusive")
        out.append(
            r"%s%s & %d & $%s$ $[%s,\, %s]$ \\"
            % (ind, label, len(v), signed(statistics.median(v)), signed(q[0]), signed(q[2]))
        )
    z, g = summ["zero_point"], summ["gate"]
    more = max(v["4096"] for v in g["more_samples"].values())
    big = lambda n: "{:,}".format(n).replace(",", "{,}")
    out += [
        r"\midrule",
        r"\multicolumn{3}{@{}l}{\textit{Reference render: difference from $M_0$, of the peak}} \\",
        r"%sOur renderer, largest & %d & %s \\" % (ind, z["n"], sci(z["worst_relative"])),
        r"%sPath tracer, 256 samples, median & %d & %.2f\%% \\" % (ind, g["n"], 100 * g["median"]),
        r"%sPath tracer, 256 samples, largest & %d & %.2f\%% \\" % (ind, g["n"], 100 * g["worst"]),
        r"%sPath tracer, 256 samples, below 1\%% & %d & %d \\" % (ind, g["n"], g["passed"]),
        r"%sPath tracer, 4096 samples, largest & %d & %.2f\%% \\" % (ind, len(g["more_samples"]), 100 * more),
        r"\midrule",
        r"\multicolumn{3}{@{}l}{\textit{Reproducibility}} \\",
        r"%sTwo machines, verdicts that differ & %s & %d \\"
        % (ind, big(repro["verdicts_compared"]), repro["verdicts_different"]),
        r"%sTwo machines, largest difference & %s & %s \\"
        % (ind, big(repro["scores_compared"]), sci(repro["max_abs_difference"])),
        r"%sHand or automatic cut, equal verdicts & %d & %d to %d of 17 \\"
        % (
            ind,
            len(summ["v1_check"]),
            min(r["same_verdict"] for r in summ["v1_check"]),
            max(r["same_verdict"] for r in summ["v1_check"]),
        ),
        r"\bottomrule",
        r"\end{tabular}",
    ]
    return "\n".join(out) + "\n"


def bands_of(scores, ref, blur):
    return ["P" if s >= ref - 1e-9 else ("C" if s >= blur - 1e-9 else "D") for s in scores]


def sensitivity_table(tables):
    import json

    blur = list(csv.DictReader(open(os.path.join(tables, "sensitivity_blur.csv"))))
    rows = list(csv.DictReader(open(os.path.join(tables, "sensitivity_scores.csv"))))
    ops = [c[2:] for c in rows[0] if c.startswith("d_")]
    pick = lambda jnd, score: {r["id"]: r for r in rows if abs(float(r["jnd"]) - jnd) < 1e-9 and r["score"] == score}
    base = pick(2.9, "spearman")
    ids = list(base)
    orbit = {}
    for r in csv.DictReader(open(os.path.join(tables, "frames.csv"))):
        if r["operator"] == "orbit" and r["id"] in base:
            p = json.loads(r["params"])
            if p["aspect"] == 1:
                orbit.setdefault(r["id"], []).append((p["theta"], float(r["data_recovered"])))

    def verdicts(src, ref, blr):
        ok = [i for i in ids if ref[i] - blr[i] >= MIN_BAND]
        return ok, {i: bands_of([float(src[i]["d_" + o]) for o in ops], ref[i], blr[i]) for i in ok}

    def limit(ok, blr):
        out = []
        for i in ok:
            ser = sorted(orbit[i])
            inside = [s >= blr[i] - 1e-9 for _, s in ser]
            out.append(ser[-1][0] if all(inside) else ser[max(inside.index(False) - 1, 0)][0])
        return statistics.median(out)

    ref0 = {i: float(base[i]["ref"]) for i in ids}
    ok0, v0 = verdicts(base, ref0, {i: float(base[i]["blur"]) for i in ids})

    def line(label, src, ref, blr, with_limit, first=False):
        ok, v = verdicts(src, ref, blr)
        both = [i for i in ok if i in v0]
        same = sum(a == b for i in both for a, b in zip(v[i], v0[i])) / (len(both) * len(ops))
        share = [100.0 * sum(v[i][ops.index(o)] == "D" for i in ok) / len(ok) for o, _ in SENS_OPS]
        return r"%s & %d & %s & %s & %s \\" % (
            label,
            len(ok),
            "--" if first else "%.0f" % (100 * same),
            " & ".join("%.0f" % s for s in share),
            "%g" % limit(ok, blr) if with_limit else "--",
        )

    out = [
        r"\begin{tabular}{@{}lrrrrrrrr@{}}",
        r"\toprule",
        r" & & & \multicolumn{5}{c}{Distorting (\%)} & \\",
        r"\cmidrule(lr){4-8}",
        r"Variant & $n$ & Same & %s & $\phi^\star$ \\" % " & ".join(lab for _, lab in SENS_OPS),
        r"\midrule",
        line(r"Baseline", base, ref0, {i: float(base[i]["blur"]) for i in ids}, True, True),
        r"\midrule",
    ]
    for k in (1.0, 1.5, 3.0, 4.0):
        blr = {r["id"]: float(r["rho_blur"]) for r in blur if abs(float(r["width"]) - k) < 1e-9}
        out.append(line(r"Blur control, $%gb$" % k, base, ref0, blr, True))
    out.append(r"\midrule")
    for jnd in (1.45, 5.8):
        d = pick(jnd, "spearman")
        out.append(
            line(
                r"Reader, $\delta = %g$" % jnd,
                d,
                {i: float(d[i]["ref"]) for i in ids},
                {i: float(d[i]["blur"]) for i in ids},
                False,
            )
        )
    out.append(r"\midrule")
    for score, lab in (("pearson", r"Score: Pearson $r$"), ("ssim", r"Score: $S$ (SSIM)")):
        d = pick(2.9, score)
        out.append(line(lab, d, {i: float(d[i]["ref"]) for i in ids}, {i: float(d[i]["blur"]) for i in ids}, False))
    out += [r"\bottomrule", r"\end{tabular}"]
    return "\n".join(out) + "\n"


def main(argv=None):
    import json

    ap = argparse.ArgumentParser(description="Write the LaTeX tables of the paper from the frozen tables.")
    ap.add_argument("tables", nargs="?", default="results/frozen/v2/tables")
    ap.add_argument("out", nargs="?", default="paper/tables")
    ap.add_argument("--sweep", default="sweeps/v2.yaml")
    a = ap.parse_args(argv)
    objects = list(csv.DictReader(open(os.path.join(a.tables, "objects.csv"))))
    cfg = yaml.safe_load(open(a.sweep))
    summ = json.load(open(os.path.join(a.tables, "summary.json")))
    repro = json.load(open(os.path.join(a.tables, "reproducibility.json")))
    os.makedirs(a.out, exist_ok=True)
    ops, n_ops = operator_table(cfg)
    made = dict(
        data=data_table(objects),
        operators=ops,
        validation=validation_table(objects, summ, repro),
        sensitivity=sensitivity_table(a.tables),
    )
    for name, text in made.items():
        open(os.path.join(a.out, name + ".tex"), "w").write(text)
    print("%s: %s (%d operators)" % (a.out, ", ".join(k + ".tex" for k in made), n_ops))


if __name__ == "__main__":
    main()
