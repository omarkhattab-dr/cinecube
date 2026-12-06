import argparse
import csv
import os
import time

import numpy as np
from scipy import ndimage

from .decode import decode_frame, decode_rgb, zero_color_lab
from .io import load_cube, moment0, sky_mask
from .metrics import FWHM2SIGMA, score_frame
from .operators import OPERATORS, apply_operator, colormap
from .render import norm_disp, render

OPS = [n for n in OPERATORS if n != "reference"]
JNDS = (1.45, 2.9, 5.8)
WIDTHS = (1.0, 1.5, 2.0, 2.5, 3.0, 4.0)
SCORES = ("spearman", "pearson", "ssim")


def default_params(sweep="sweeps/v2.yaml"):
    import yaml

    from .sweep import expand

    cfg = yaml.safe_load(open(sweep))
    out = {}
    for e in cfg["operators"]:
        want = OPERATORS[e["name"]]["params"]

        def dist(p):
            d = 0.0
            for k, v in want.items():
                x = p.get(k)
                if isinstance(v, (int, float)) and isinstance(x, (int, float)):
                    d += abs(x - v) / (abs(v) + 1e-9)
                elif x != v:
                    d += 1.0
            return d

        out[e["name"]] = min((p for _, p in expand(e)), key=dist)
    return out


def three(s):
    return dict(
        spearman=s["data"]["mask"]["spearman"], pearson=s["data"]["mask"]["pearson"], ssim=s["structure"]["ssim"]
    )


def control(img, m0, ref01, mask, jnd):
    rgb = colormap(norm_disp(img), "gray")
    rec01 = decode_rgb(rgb, "gray", recipe="jnd", jnd=jnd)
    return three(
        score_frame(m0, ref01, rec01 * float(np.percentile(img, 99.8) + 1e-12), mask, rgb, zero_color_lab("gray"), 2.3)
    )


def one(args):
    oid, group, path, defaults = args
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    t0 = time.time()
    cube = load_cube(path, name=oid, n_edge=3, beam_fwhm_px=2.5 if oid.startswith("synth_") else None)
    m0 = moment0(cube)
    ref = render(cube.T, cube.dv)
    ref01 = norm_disp(ref)
    mask = sky_mask(m0, cube.sigma_m0, 3.0, cube.valid)
    beam = float(cube.beam_fwhm_px or 2.0)
    blur = [
        dict(
            id=oid,
            group=group,
            width=k,
            rho_blur=control(ndimage.gaussian_filter(ref, k * beam * FWHM2SIGMA), m0, ref01, mask, 2.9)["spearman"],
        )
        for k in WIDTHS
    ]
    frames = {name: apply_operator(cube, name, dict(defaults[name])) for name in OPS}
    rows = []
    for jnd in JNDS:
        c_ref = control(ref, m0, ref01, mask, jnd)
        c_blur = control(ndimage.gaussian_filter(ref, 2.0 * beam * FWHM2SIGMA), m0, ref01, mask, jnd)
        got = {}
        for name, fr in frames.items():
            rec, _ = decode_frame(fr, mode="blind", recipe="jnd", jnd=jnd)
            got[name] = three(score_frame(m0, ref01, rec, mask, fr["rgb"], zero_color_lab(fr["cmap"]), 2.3))
        for score in SCORES if jnd == 2.9 else ("spearman",):
            r = dict(id=oid, group=group, jnd=jnd, score=score, ref=c_ref[score], blur=c_blur[score])
            r.update({"d_" + name: got[name][score] for name in OPS})
            rows.append(r)
    return oid, blur, rows, time.time() - t0


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Score the default frames again under other blur widths, reader bin sizes and scores."
    )
    ap.add_argument("--root", default="results/v2")
    ap.add_argument("--tables", default="results/frozen/v2/tables")
    ap.add_argument("--out", default=None, help="Output folder for the two CSV files; default: the tables folder")
    ap.add_argument("--sweep", default="sweeps/v2.yaml")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args(argv)
    objects = [r for r in csv.DictReader(open(os.path.join(a.tables, "objects.csv"))) if r["in_sample"] == "True"]
    if a.limit:
        objects = objects[: a.limit]
    defaults = default_params(a.sweep)
    jobs = [(r["id"], r["group"], os.path.join(a.root, "work", r["id"] + ".fits"), defaults) for r in objects]
    missing = [j[0] for j in jobs if not os.path.exists(j[2])]
    if missing:
        raise SystemExit("%d working cubes are not in %s/work, first %s" % (len(missing), a.root, missing[0]))
    blur, rows = [], []
    t0 = time.time()
    if a.jobs > 1:
        import multiprocessing as mp

        with mp.get_context("spawn").Pool(a.jobs, maxtasksperchild=20) as pool:
            results = pool.imap_unordered(one, jobs)
            for k, (oid, b, r, dt) in enumerate(results):
                blur += b
                rows += r
                if (k + 1) % 20 == 0:
                    print("%d of %d  %.0f s" % (k + 1, len(jobs), time.time() - t0), flush=True)
    else:
        for j in jobs:
            oid, b, r, dt = one(j)
            blur += b
            rows += r
    order = {r["id"]: k for k, r in enumerate(objects)}
    blur.sort(key=lambda r: (order[r["id"]], r["width"]))
    rows.sort(key=lambda r: (order[r["id"]], r["jnd"], SCORES.index(r["score"])))
    out = a.out or a.tables
    os.makedirs(out, exist_ok=True)
    for name, data in (("sensitivity_blur.csv", blur), ("sensitivity_scores.csv", rows)):
        with open(os.path.join(out, name), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0]))
            w.writeheader()
            w.writerows(data)
    print("%d objects, %.0f s -> %s/sensitivity_blur.csv, sensitivity_scores.csv" % (len(jobs), time.time() - t0, out))


if __name__ == "__main__":
    main()
