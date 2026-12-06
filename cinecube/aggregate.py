import argparse
import json
import os

import numpy as np
import pandas as pd

from . import catalog as cat
from .figures import _defaults_rows
from .operators import OPERATORS

OPS = [n for n in OPERATORS if n != "reference"]
OP_LABEL = {
    "clip": "Clip negatives",
    "log": "Log stretch",
    "asinh": "Asinh stretch",
    "threshold": "Noise threshold",
    "absorb": "Absorption",
    "mip": "Max intensity projection",
    "colormap": "Colormap",
    "grade_teal_orange": "Teal-orange grade",
    "grade_nonmonotone": "Non-monotone grade",
    "orbit": "Camera orbit 30°",
    "dof": "Depth of field",
    "shading": "Lighting",
    "bloom": "Bloom",
    "vignette": "Vignette",
    "grain": "Film grain",
    "spectral_bin": "Spectral binning",
    "sky_resample": "Sky resampling",
}
KNOBS = [
    ("absorb", "tau", {}, "Absorption (optical depth)"),
    ("shading", "strength", {}, "Lighting strength"),
    ("orbit", "theta", {"aspect": 1}, "Camera orbit, degrees"),
    ("orbit", "theta", {"aspect": 2}, "Camera orbit, 2x stretch"),
    ("orbit", "theta", {"aspect": 3}, "Camera orbit, 3x stretch"),
    ("dof", "sigma", {}, "Depth of field blur"),
    ("threshold", "k", {}, "Noise threshold (sigma)"),
    ("bloom", "gain", {}, "Bloom gain"),
    ("vignette", "strength", {}, "Vignette strength"),
    ("grade_teal_orange", "strength", {}, "Teal-orange grade"),
    ("grade_nonmonotone", "mix", {}, "Non-monotone grade"),
    ("grain", "sigma", {}, "Film grain"),
    ("spectral_bin", "factor", {}, "Spectral binning"),
    ("sky_resample", "factor", {"method": "nearest"}, "Sky resampling, nearest"),
]
COVARIATES = ["log_m0_snr", "mask_fraction", "size_beams", "beam_px", "n_chan", "frame_px"]
BANDS = ["preserving", "conditional", "distorting"]
MIN_BAND = 0.005


def knob_key(op, param, fixed):
    return op + ("" if not fixed else "_" + "_".join("%s%s" % kv for kv in fixed.items()))


def collect(root, catalog_path):
    rows = cat.load(catalog_path)
    objs, frames, limits = [], [], []
    for r in rows:
        oid = r["id"]
        o = dict(
            id=oid,
            name=r["name"],
            group=r["group"],
            object_type=r["object_type"],
            tracer=r["tracer"],
            survey=r["survey"],
            telescope=r["telescope"],
            role=r["role"],
            status="not run",
            accepted=False,
            flags="",
            scored=False,
        )
        pj = os.path.join(root, "work", oid + "_prep.json")
        if os.path.exists(pj):
            p = json.load(open(pj))
            o.update(
                status=p.get("status"),
                accepted=bool(p.get("accepted")),
                flags=" ".join(p.get("flags") or []),
                reason=p.get("reason", ""),
            )
            sh = p.get("shape_out")
            if sh:
                o.update(n_chan=sh[0], frame_px=max(sh[1], sh[2]))
            for k in (
                "beam_fwhm_px",
                "dv_kms",
                "sigma_K",
                "m0_snr",
                "peak_snr",
                "mask_px",
                "mask_fraction",
                "core_px",
                "size_beams",
                "valid_fraction",
                "flux_fraction_kept",
                "edge_noise_ratio",
                "block_mean",
                "spectral_bin",
                "raw_mb",
                "beam_arcsec",
                "pixel_arcsec_out",
                "mask_in_rim",
                "edge_excess",
            ):
                o[k] = p.get(k)
        sc = os.path.join(root, "objects", oid, "scorecard.json")
        if os.path.exists(sc):
            card = json.load(open(sc))
            b = card["bands"]
            o.update(
                scored=True,
                ceiling=b["preserving_min"],
                beam_blur=b["conditional_min"],
                beam_px=card["beam_fwhm_px"],
                zero_point_rel=card["equivalence_max_abs_diff"] / max(card["m0_max"], 1e-30),
                seconds=card["seconds"],
                n_chan=card["shape"][0],
                frame_px=max(card["shape"][1:]),
            )
            for c in ("noise_only", "shuffled", "random_ramp"):
                o["ctrl_" + c] = card["controls"][c]["data_recovered"]
            cnt = {k: 0 for k in BANDS}
            for fr in card["rows"]:
                cnt[fr["band"]] += 1
                frames.append(
                    dict(
                        id=oid,
                        group=r["group"],
                        operator=fr["name"],
                        params=json.dumps(fr["params"], sort_keys=True),
                        label=fr["label"],
                        data_recovered=fr["data_recovered"],
                        structure_kept=fr["structure_kept"],
                        flux_visible=fr["flux_visible"],
                        band=fr["band"],
                    )
                )
            o.update({"n_" + k: v for k, v in cnt.items()})
            for d in _defaults_rows(card):
                o["d_" + d["name"]] = d["data_recovered"]
                o["b_" + d["name"]] = d["band"]
            ev = os.path.join(root, "objects", oid, "envelope.json")
            if os.path.exists(ev):
                env = json.load(open(ev))
                for e in env["entries"]:
                    if e.get("param") is None or e.get("categorical"):
                        continue
                    for op, param, fixed, _ in KNOBS:
                        if (
                            e["operator"] == op
                            and e["param"] == param
                            and all((e.get("fixed") or {}).get(k) == v for k, v in fixed.items())
                        ):
                            c = e["conditional"]
                            val = c["value"] if c["status"] != "none" else 0.0
                            limits.append(
                                dict(
                                    id=oid,
                                    group=r["group"],
                                    knob=knob_key(op, param, fixed),
                                    status=c["status"],
                                    limit=val,
                                    grid_min=min(e["grid"]),
                                    grid_max=max(e["grid"]),
                                )
                            )
                            o["lim_" + knob_key(op, param, fixed)] = val
            vj = os.path.join(root, "vdb", oid + ".json")
            if os.path.exists(vj):
                v = json.load(open(vj))
                o.update(vdb=bool(v.get("vdb")), clip_cost=v.get("clip_cost_of_peak"))
        objs.append(o)
    O = pd.DataFrame(objs)
    for c in ("ceiling", "beam_blur", "m0_snr", "edge_noise_ratio"):
        if c not in O:
            O[c] = np.nan
    O["band_width"] = O["ceiling"] - O["beam_blur"]
    O["bands_ok"] = O["band_width"] >= MIN_BAND
    O["log_m0_snr"] = np.log10(O["m0_snr"].astype(float).clip(lower=1))
    clean_edges = ~(O["edge_noise_ratio"].astype(float) > 1.6)
    O["in_sample"] = O["scored"] & O["accepted"] & (O["role"] != "repeat") & clean_edges
    return O, pd.DataFrame(frames), pd.DataFrame(limits)


def _q(x):
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    if x.size == 0:
        return dict(n=0, median=None, q25=None, q75=None, min=None, max=None)
    return dict(
        n=int(x.size),
        median=float(np.median(x)),
        q25=float(np.percentile(x, 25)),
        q75=float(np.percentile(x, 75)),
        min=float(x.min()),
        max=float(x.max()),
    )


def rank_agreement(S, n_perm=2000, seed=0):

    cols = [c for c in ("d_" + o for o in OPS) if c in S]
    if len(cols) < 5:
        return None
    S = S.dropna(subset=cols)
    if len(S) < 3:
        return None
    X = S[cols].to_numpy(dtype=float)
    R = np.apply_along_axis(lambda v: pd.Series(v).rank().to_numpy(), 1, X)
    Rz = (R - R.mean(axis=1, keepdims=True)) / R.std(axis=1, keepdims=True)
    M = Rz @ Rz.T / Rz.shape[1]
    g = S["group"].to_numpy()
    iu = np.triu_indices(len(S), 1)
    same = (g[:, None] == g[None, :])[iu]
    vals = M[iu]
    out = dict(
        n=int(len(S)),
        mean_all=float(vals.mean()),
        median_all=float(np.median(vals)),
        mean_within=float(vals[same].mean()) if same.any() else None,
        mean_between=float(vals[~same].mean()) if (~same).any() else None,
    )
    if same.any() and (~same).any():
        obs = out["mean_within"] - out["mean_between"]
        rng = np.random.default_rng(seed)
        cnt = 0
        for _ in range(n_perm):
            gp = rng.permutation(g)
            sm = (gp[:, None] == gp[None, :])[iu]
            cnt += (vals[sm].mean() - vals[~sm].mean()) >= obs
        out.update(within_minus_between=float(obs), perm_p=float((cnt + 1) / (n_perm + 1)), n_perm=n_perm)
    by = {}
    for grp in sorted(set(g)):
        idx = np.where(g == grp)[0]
        if len(idx) >= 3:
            sub = M[np.ix_(idx, idx)][np.triu_indices(len(idx), 1)]
            by[grp] = dict(n=int(len(idx)), mean=float(sub.mean()))
    out["within_by_group"] = by
    gl = sorted(set(g))
    gm = []
    for ga in gl:
        line = []
        ia = np.where(g == ga)[0]
        for gb in gl:
            ib = np.where(g == gb)[0]
            if ga == gb:
                line.append(float(M[np.ix_(ia, ia)][np.triu_indices(len(ia), 1)].mean()) if len(ia) > 1 else None)
            else:
                line.append(float(M[np.ix_(ia, ib)].mean()) if len(ia) and len(ib) else None)
        gm.append(line)
    out["group_matrix"] = dict(groups=gl, mean=gm)
    return out, M, S["id"].tolist(), g.tolist()


def rank_r2(y, X):
    y = pd.Series(y).rank().to_numpy(dtype=float)
    A = np.column_stack([np.ones(len(y)), X])
    beta, *_ = np.linalg.lstsq(A, y, rcond=None)
    res = y - A @ beta
    tss = ((y - y.mean()) ** 2).sum()
    return float(1 - (res**2).sum() / tss) if tss > 0 else None


def explain(S, responses):
    from scipy.stats import kruskal, spearmanr

    out = {}
    for y in responses:
        if y not in S:
            continue
        D = S.dropna(subset=[y] + COVARIATES)
        D = D[np.isfinite(D[y].astype(float))]
        if len(D) < 20 or D[y].nunique() < 3:
            continue
        groups = [d[y].to_numpy(dtype=float) for _, d in D.groupby("group") if len(d) >= 3]
        e = dict(n=int(len(D)))
        if len(groups) >= 2:
            try:
                H, p = kruskal(*groups)
                k = len(groups)
                n = sum(len(x) for x in groups)
                e.update(
                    kruskal_H=float(H), kruskal_p=float(p), epsilon2=float((H - k + 1) / (n - k)) if n > k else None
                )
            except ValueError:
                pass
        G = pd.get_dummies(D["group"], drop_first=True).to_numpy(dtype=float)
        C = np.column_stack([pd.Series(D[c].to_numpy(dtype=float)).rank().to_numpy() for c in COVARIATES])
        e.update(
            r2_group=rank_r2(D[y], G), r2_covariates=rank_r2(D[y], C), r2_both=rank_r2(D[y], np.column_stack([G, C]))
        )
        e["spearman"] = {}
        for c in COVARIATES:
            rho, p = spearmanr(D[c].astype(float), D[y].astype(float))
            e["spearman"][c] = dict(rho=float(rho), p=float(p))
        out[y] = e
    return out


def analyze(O, F, L):
    S = O[O["in_sample"]].copy()
    B = S[S["bands_ok"]].copy()
    out = dict(counts={}, flow={}, zero_point={}, bands={}, verdicts={}, defaults={}, limits={}, stable={}, by_group={})
    prim = O[O["role"] != "repeat"]
    out["flow"] = dict(
        catalog=int(len(prim)),
        downloaded_and_prepared=int((prim["status"] == "ok").sum()),
        rejected_no_signal=int((prim["status"] == "rejected").sum()),
        errors=int((prim["status"] == "error").sum()),
        not_run=int((prim["status"] == "not run").sum()),
        passed_quality=int(((prim["status"] == "ok") & prim["accepted"]).sum()),
        scored=int((prim["scored"] & prim["accepted"]).sum()),
        in_sample=int(len(S)),
        bands_ordered=int(len(B)),
        bands_inverted=int(len(S) - len(B)),
        edge_dominated=int(prim["flags"].str.contains("edge_dominated").sum()),
        too_little_signal=int(
            ((prim["status"] == "ok") & ~prim["accepted"] & ~prim["flags"].str.contains("edge_dominated")).sum()
        ),
    )
    for g, d in prim.groupby("group"):
        s = d[d["in_sample"]]
        out["counts"][g] = dict(
            object_type=cat.GROUPS[g],
            catalog=int(len(d)),
            prepared=int((d["status"] == "ok").sum()),
            rejected=int((d["status"] == "rejected").sum()),
            errors=int((d["status"] == "error").sum()),
            passed_quality=int(((d["status"] == "ok") & d["accepted"]).sum()),
            scored=int((d["scored"] & d["accepted"]).sum()),
            in_sample=int(len(s)),
            bands_ordered=int(s["bands_ok"].sum()),
            surveys=sorted(set(d["survey"])),
        )
    sc = O[O["scored"] & O["accepted"]]
    if len(sc):
        Fq = F[F["id"].isin(set(sc["id"]))]
        out["zero_point"] = dict(
            n=int(len(sc)),
            repeats=int((sc["role"] == "repeat").sum()),
            worst_relative=float(sc["zero_point_rel"].max()),
            median_relative=float(sc["zero_point_rel"].median()),
        )
        out["frames_scored"] = int(len(Fq))
        out["band_counts_all_frames"] = {b: int((Fq["band"] == b).sum()) for b in BANDS}
    for g, d in list(S.groupby("group")) + [("all", S)]:
        out["bands"][g] = dict(
            ceiling=_q(d["ceiling"]),
            beam_blur=_q(d["beam_blur"]),
            band_width=_q(d["band_width"]),
            inverted=int((~d["bands_ok"]).sum()),
            n=int(len(d)),
            m0_snr=_q(d["m0_snr"]),
            frame_px=_q(d["frame_px"]),
            size_beams=_q(d["size_beams"]),
            mask_fraction=_q(d["mask_fraction"]),
            beam_px=_q(d["beam_px"]),
            n_chan=_q(d["n_chan"]),
        )
    for g, d in list(B.groupby("group")) + [("all", B)]:
        v = {}
        dd = {}
        for op in OPS:
            if "b_" + op not in d:
                continue
            col = d["b_" + op].dropna()
            if len(col) == 0:
                continue
            v[op] = {b: float((col == b).mean()) for b in BANDS}
            v[op]["n"] = int(len(col))
            dd[op] = _q(d["d_" + op])
            z = (d["d_" + op] - d["beam_blur"]) / d["band_width"]
            dd[op]["band_position_median"] = float(np.nanmedian(z)) if len(z) else None
        out["verdicts"][g] = v
        out["defaults"][g] = dd
        lim = {}
        for op, param, fixed, label in KNOBS:
            k = "lim_" + knob_key(op, param, fixed)
            if k not in d:
                continue
            x = d[k].dropna()
            if len(x) == 0:
                continue
            st = L[(L["knob"] == knob_key(op, param, fixed)) & (L["id"].isin(d["id"]))]["status"]
            lim[knob_key(op, param, fixed)] = dict(
                label=label,
                **_q(x),
                none=float((st == "none").mean()) if len(st) else None,
                top=float((st == "top").mean()) if len(st) else None,
            )
        out["limits"][g] = lim
    if len(B):
        va = out["verdicts"]["all"]
        out["stable"] = dict(
            threshold=0.9,
            operators={op: max(BANDS, key=lambda b: va[op][b]) for op in va if max(va[op][b] for b in BANDS) >= 0.9},
            same_in_every_object=[op for op in va if max(va[op][b] for b in BANDS) == 1.0],
        )
        ra = rank_agreement(B)
        if ra:
            out["rank_agreement"] = ra[0]
        resp = (
            ["ceiling", "beam_blur", "band_width"]
            + ["lim_" + knob_key(o, p, f) for o, p, f, _ in KNOBS[:9]]
            + ["d_" + o for o in ("orbit", "mip", "shading", "absorb", "bloom", "vignette", "log", "clip")]
        )
        out["what_predicts"] = explain(B, resp)
        out["what_predicts_bands_all_sample"] = explain(S, ["ceiling", "beam_blur", "band_width"])
    return out


def pair_check(a, b):
    from scipy.stats import spearmanr

    ops = [
        o
        for o in OPS
        if a.get("b_" + o) is not None
        and b.get("b_" + o) is not None
        and not (pd.isna(a.get("b_" + o)) or pd.isna(b.get("b_" + o)))
    ]
    if not ops:
        return None
    same = [o for o in ops if a["b_" + o] == b["b_" + o]]
    rho = spearmanr([a["d_" + o] for o in ops], [b["d_" + o] for o in ops]).correlation
    return dict(
        n_choices=len(ops),
        same_verdict=len(same),
        differ=[OP_LABEL[o] for o in ops if o not in same],
        rank_agreement=float(rho),
        ceiling=[float(a["ceiling"]), float(b["ceiling"])],
        beam_blur=[float(a["beam_blur"]), float(b["beam_blur"])],
        orbit_limit=[a.get("lim_orbit_aspect1"), b.get("lim_orbit_aspect1")],
        absorb_limit=[a.get("lim_absorb"), b.get("lim_absorb")],
        frame_px=[a.get("frame_px"), b.get("frame_px")],
        beam_px=[a.get("beam_px"), b.get("beam_px")],
    )


def repeats(O, catalog_path):
    import re

    by = {r["id"]: r for _, r in O.iterrows()}
    out = []
    for row in cat.load(catalog_path):
        m = re.search(r"same \w+ as (\w+)", row.get("notes", ""))
        if row["role"] != "repeat" or not m or m.group(1) not in by or row["id"] not in by:
            continue
        a, b = by[m.group(1)], by[row["id"]]
        if not (a["scored"] and b["scored"]):
            continue
        c = pair_check(a, b)
        if c:
            out.append(
                dict(
                    object=a["name"],
                    first=dict(id=a["id"], survey=a["survey"], tracer=a["tracer"]),
                    second=dict(id=b["id"], survey=b["survey"], tracer=b["tracer"]),
                    **c,
                )
            )
    return out


def v1_check(O, v1_root="results/v1"):
    pairs = [
        ("l1448", "complete_l1448"),
        ("j1615", "exoalma_j1615"),
        ("ngc2403", "things_ngc2403"),
        ("disk", "synth_disk_inc45"),
    ]
    by = {r["id"]: r for _, r in O.iterrows()}
    out = []
    for old, new in pairs:
        p = os.path.join(v1_root, old, "scorecard.json")
        if not os.path.exists(p) or new not in by or not by[new]["scored"]:
            continue
        card = json.load(open(p))
        a = dict(
            ceiling=card["bands"]["preserving_min"],
            beam_blur=card["bands"]["conditional_min"],
            frame_px=max(card["shape"][1:]),
            beam_px=card["beam_fwhm_px"],
        )
        for d in _defaults_rows(card):
            a["d_" + d["name"]] = d["data_recovered"]
            a["b_" + d["name"]] = d["band"]
        c = pair_check(a, by[new])
        if c:
            out.append(dict(hand_cut=old, automatic=new, hand_shape=card["shape"], **c))
    return out


def by_survey(S):
    out = {}
    for (g, sv), d in S.groupby(["group", "survey"]):
        out["%s | %s" % (g, sv)] = dict(
            group=g,
            survey=sv,
            n=int(len(d)),
            bands_ordered=int(d["bands_ok"].sum()),
            ceiling=_q(d["ceiling"]),
            beam_blur=_q(d["beam_blur"]),
            m0_snr=_q(d["m0_snr"]),
            frame_px=_q(d["frame_px"]),
            beam_px=_q(d["beam_px"]),
            orbit_limit=_q(d[d["bands_ok"]]["lim_orbit_aspect1"]) if "lim_orbit_aspect1" in d else None,
            absorb_limit=_q(d[d["bands_ok"]]["lim_absorb"]) if "lim_absorb" in d else None,
        )
    return out


def run(root, catalog_path, out=None):
    out = out or os.path.join(root, "tables")
    os.makedirs(out, exist_ok=True)
    O, F, L = collect(root, catalog_path)
    ok = set(O[O["scored"] & O["accepted"]]["id"])
    F = F[F["id"].isin(ok)] if len(F) else F
    L = L[L["id"].isin(ok)] if len(L) else L
    O.to_csv(os.path.join(out, "objects.csv"), index=False)
    F.to_csv(os.path.join(out, "frames.csv"), index=False)
    L.to_csv(os.path.join(out, "limits.csv"), index=False)
    summ = analyze(O, F, L)
    summ["by_survey"] = by_survey(O[O["in_sample"]])
    summ["repeats"] = repeats(O, catalog_path)
    summ["v1_check"] = v1_check(O)
    gd = os.path.join(root, "gate")
    gates = (
        [
            json.load(open(os.path.join(gd, f)))
            for f in sorted(os.listdir(gd))
            if f.startswith("gate_") and f.endswith(".json")
        ]
        if os.path.isdir(gd)
        else []
    )
    if gates:
        mx = [g["max_rel_dev_of_peak"] for g in gates]
        summ["gate"] = dict(
            n=len(gates),
            passed=int(sum(g["passed"] for g in gates)),
            worst=float(max(mx)),
            median=float(np.median(mx)),
            failed=[g["cube"] for g in gates if not g["passed"]],
            objects={
                g["cube"]: dict(
                    passed=g["passed"], max=g["max_rel_dev_of_peak"], rms=g["rms_rel_dev_of_peak"], scale=g["scale"]
                )
                for g in gates
            },
            device=sorted(set(str((g.get("extra") or {}).get("device")) for g in gates)),
            samples=sorted(set((g.get("extra") or {}).get("samples") or 0 for g in gates)),
        )
        more = {}
        for d in sorted(x for x in os.listdir(root) if x.startswith("gate_") and os.path.isdir(os.path.join(root, x))):
            for f in sorted(
                x for x in os.listdir(os.path.join(root, d)) if x.startswith("gate_") and x.endswith(".json")
            ):
                g = json.load(open(os.path.join(root, d, f)))
                n = (g.get("extra") or {}).get("samples")
                if n and g["cube"] in summ["gate"]["objects"]:
                    more.setdefault(g["cube"], {})[str(int(n))] = g["max_rel_dev_of_peak"]
        if more:
            summ["gate"]["more_samples"] = more
    json.dump(
        summ,
        open(os.path.join(out, "summary.json"), "w"),
        indent=1,
        default=lambda x: (
            None if isinstance(x, float) and np.isnan(x) else (x.item() if hasattr(x, "item") else str(x))
        ),
    )
    return O, F, L, summ


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Compute the result tables and summary statistics over all scored objects."
    )
    ap.add_argument("--root", default="results/v2")
    ap.add_argument("--catalog", default="catalog/objects.csv")
    a = ap.parse_args(argv)
    O, F, L, s = run(a.root, a.catalog)
    f = s["flow"]
    print(
        "catalog %(catalog)d  prepared %(downloaded_and_prepared)d  passed quality %(passed_quality)d  scored %(scored)d  in sample %(in_sample)d  bands ordered %(bands_ordered)d"
        % f
    )
    for g, c in s["counts"].items():
        print(
            "  %-10s catalog %3d  prepared %3d  rejected %3d  passed %3d  scored %3d  sample %3d"
            % (g, c["catalog"], c["prepared"], c["rejected"], c["passed_quality"], c["scored"], c["in_sample"])
        )


if __name__ == "__main__":
    main()
