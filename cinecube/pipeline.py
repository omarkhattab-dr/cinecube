import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import traceback

import yaml

from . import catalog as cat
from .fetch import download, gunzip


def _paths(root, raw=None):
    p = dict(
        root=root,
        raw=raw or os.path.join(root, "raw"),
        work=os.path.join(root, "work"),
        obj=os.path.join(root, "objects"),
        vdb=os.path.join(root, "vdb"),
        log=os.path.join(root, "logs"),
    )
    for d in p.values():
        os.makedirs(d, exist_ok=True)
    return p


def prep_json(P, oid):
    return os.path.join(P["work"], oid + "_prep.json")


def read_prep(P, oid):
    p = prep_json(P, oid)
    return json.load(open(p)) if os.path.exists(p) else None


def raw_name(P, row):
    return os.path.join(P["raw"], hashlib.sha1(row["url"].encode()).hexdigest()[:12] + ".fits")


def fetch_raw(row, P):
    raw = raw_name(P, row)
    if os.path.exists(raw):
        return raw
    download(row["url"], raw)
    with open(raw, "rb") as f:
        gz = f.read(2) == b"\x1f\x8b"
    if gz:
        os.replace(raw, raw + ".gz")
        gunzip(raw + ".gz")
    return raw


def mirror(src, P, dest_root):
    if not dest_root:
        return
    rel = os.path.relpath(src, P["root"])
    dst = os.path.join(dest_root, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    try:
        shutil.copyfile(src, dst)
    except Exception as e:
        print("mirror failed for %s: %s" % (rel, e), flush=True)


def select(rows, groups=None, ids=None, roles=None, limit=None, shard=None, surveys=None, per_group=None):
    out = []
    seen = {}
    for r in rows:
        if groups and r["group"] not in groups:
            continue
        if surveys and r["survey"] not in surveys:
            continue
        if ids and r["id"] not in ids:
            continue
        if roles and r["role"] not in roles:
            continue
        if per_group and seen.get(r["group"], 0) >= per_group:
            continue
        seen[r["group"]] = seen.get(r["group"], 0) + 1
        out.append(r)
    if shard:
        i, n = shard
        out = [r for k, r in enumerate(out) if k % n == i]
    return out[:limit] if limit else out


def attempts(path, bump=True):
    n = int(open(path).read().strip() or 0) if os.path.exists(path) else 0
    if bump:
        open(path, "w").write(str(n + 1))
    return n


def acquire_one(row, P, rows_left, keep_raw=False, mirror_to=None, rules=None):
    from .autoprep import Reject, autoprep, qa_metrics

    oid = row["id"]
    out = os.path.join(P["work"], oid + ".fits")
    t0 = time.time()
    info = dict(id=oid, name=row["name"], group=row["group"], survey=row["survey"], url=row["url"])
    raw = None
    tried = attempts(os.path.join(P["log"], oid + "_prep.attempt"))
    try:
        if tried >= 2:
            raise RuntimeError("the process terminated twice on this cube, possibly for lack of memory")
        if row["url"].startswith("local:"):
            shutil.copyfile(row["url"][6:], out)
            from astropy.io import fits

            info.update(
                status="ok",
                shape_out=list(fits.getdata(out).shape),
                block_mean=1,
                spectral_bin=1,
                source_file=row["url"][6:],
                seconds_download=0.0,
            )
            info.update(qa_metrics(out))
        else:
            raw = fetch_raw(row, P)
            plain = raw
            info["seconds_download"] = round(time.time() - t0, 1)
            info["raw_mb"] = round(os.path.getsize(plain) / 1e6, 1)
            kw = dict(rules or {})
            if row.get("beam_arcsec"):
                kw["beam_arcsec"] = float(row["beam_arcsec"])
            if row.get("unit"):
                kw["unit"] = row["unit"]
            if row.get("center_ra") and row.get("fov_arcmin"):
                kw["center_deg"] = (float(row["center_ra"]), float(row["center_dec"]))
                kw["fov_arcmin"] = float(row["fov_arcmin"])
            prov = autoprep(
                plain, out, name=row["name"], line=row.get("line") or None, source=row.get("source"), quiet=True, **kw
            )
            info.update(prov)
    except Reject as e:
        info.update(status="rejected", reason=str(e), accepted=False, flags=["rejected"])
    except Exception as e:
        info.update(
            status="error",
            reason="%s: %s" % (type(e).__name__, str(e)[:300]),
            trace=traceback.format_exc()[-1200:],
            accepted=False,
            flags=["error"],
        )
    info["seconds"] = round(time.time() - t0, 1)
    json.dump(info, open(prep_json(P, oid), "w"), indent=1)
    if info["status"] == "ok":
        mirror(out, P, mirror_to)
    mirror(prep_json(P, oid), P, mirror_to)
    if raw and not keep_raw and os.path.exists(raw):
        still = [
            r
            for r in rows_left
            if r["url"] == row["url"] and r["id"] != oid and not os.path.exists(prep_json(P, r["id"]))
        ]
        if not still:
            os.remove(raw)
    return info


def cmd_acquire(a):
    P = _paths(a.root, a.raw)
    rows = select(cat.load(a.catalog), a.group, a.ids, a.role, a.limit, a.shard, a.survey, a.per_group)
    todo = [
        r
        for r in rows
        if not os.path.exists(prep_json(P, r["id"]))
        or (a.retry_errors and (read_prep(P, r["id"]) or {}).get("status") == "error")
    ]
    print("acquire: %d selected, %d to do" % (len(rows), len(todo)), flush=True)
    t_end = time.time() + a.minutes * 60 if a.minutes else None
    for k, r in enumerate(todo):
        if t_end and time.time() > t_end:
            print("acquire: time budget used, stopping with %d left" % (len(todo) - k), flush=True)
            break
        info = acquire_one(r, P, todo[k:], a.keep_raw, a.mirror)
        if info["status"] == "ok":
            print(
                "%-22s ok   %s bin %d spec %d beam %.2f px  m0 s/n %.0f  mask %d  %s  %s  (%.0fs)"
                % (
                    r["id"],
                    info.get("shape_out"),
                    info.get("block_mean", 1),
                    info.get("spectral_bin", 1),
                    info.get("beam_fwhm_px") or 0,
                    info.get("m0_snr") or 0,
                    info.get("mask_px") or 0,
                    "accepted" if info.get("accepted") else "not accepted",
                    info.get("flags"),
                    info["seconds"],
                ),
                flush=True,
            )
        else:
            print("%-22s %s: %s (%.0fs)" % (r["id"], info["status"], info.get("reason"), info["seconds"]), flush=True)
    print("acquire: done", flush=True)


def sweep_one(args):
    oid, path, root, cfg_path, do_vdb, mirror_to = args
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    from .envelope import envelope_for_card
    from .sweep import run_cube

    P = _paths(root)
    cfg = yaml.safe_load(open(cfg_path))
    t0 = time.time()
    try:
        if oid.startswith("synth_"):
            cfg.setdefault("beams", {})[oid] = 2.5
        card = run_cube(cfg, oid, path, P["obj"], quiet=True)
        env = envelope_for_card(card)
        json.dump(env, open(os.path.join(P["obj"], oid, "envelope.json"), "w"), indent=1)
        vdb_note = ""
        if do_vdb:
            from .houdini.export_vdb import export_cube

            meta = export_cube(oid, path, P["vdb"], 1.0, cfg.get("beams", {}).get(oid), npz=False, quiet=True)
            vdb_note = " vdb" if meta.get("vdb") else " (OpenVDB not available)"
            for ext in (".vdb", ".json", "_target.npy", "_mask.npy"):
                f = os.path.join(P["vdb"], oid + ext)
                if os.path.exists(f):
                    mirror(f, P, mirror_to)
        for f in ("scorecard.json", "envelope.json", "controls.json"):
            mirror(os.path.join(P["obj"], oid, f), P, mirror_to)
        fr = os.path.join(P["obj"], oid, "frames")
        for f in sorted(os.listdir(fr)) if os.path.isdir(fr) else []:
            mirror(os.path.join(fr, f), P, mirror_to)
        b = card["bands"]
        return "%-22s %s  bands %.3f / %.3f  zero point %.1e  %.0fs%s" % (
            oid,
            card["shape"],
            b["preserving_min"],
            b["conditional_min"],
            card["equivalence_max_abs_diff"] / max(card["m0_max"], 1e-30),
            time.time() - t0,
            vdb_note,
        )
    except Exception as e:
        json.dump(
            dict(id=oid, error="%s: %s" % (type(e).__name__, str(e)[:300]), trace=traceback.format_exc()[-1500:]),
            open(os.path.join(P["log"], oid + "_sweep_error.json"), "w"),
            indent=1,
        )
        return "%-22s SWEEP ERROR %s: %s" % (oid, type(e).__name__, str(e)[:200])


def pending_sweeps(P, rows, all_ok=False):
    out = []
    for r in rows:
        p = read_prep(P, r["id"])
        if not p or p.get("status") != "ok":
            continue
        if not all_ok and not p.get("accepted"):
            continue
        if os.path.exists(os.path.join(P["obj"], r["id"], "scorecard.json")) or os.path.exists(
            os.path.join(P["log"], r["id"] + "_sweep_error.json")
        ):
            continue
        out.append(r)
    return out


def cmd_sweep(a):
    import multiprocessing as mp
    from concurrent.futures import ProcessPoolExecutor, as_completed
    from concurrent.futures.process import BrokenProcessPool

    P = _paths(a.root)
    rows = select(cat.load(a.catalog), a.group, a.ids, a.role, a.limit, a.shard, a.survey)
    t_end = time.time() + a.minutes * 60 if a.minutes else None
    idle = 0
    done = 0
    ctx = mp.get_context("spawn")
    while True:
        todo = pending_sweeps(P, rows, a.all_ok)
        if t_end and time.time() > t_end:
            print("sweep: time budget used, %d still pending" % len(todo), flush=True)
            break
        if not todo:
            finished = a.watch and os.path.exists(os.path.join(P["root"], a.watch))
            if not a.watch or finished:
                break
            idle += 1
            if idle > a.idle_minutes * 2:
                print("sweep: nothing new for %d minutes, stopping" % a.idle_minutes, flush=True)
                break
            time.sleep(30)
            continue
        idle = 0
        batch = []
        for r in todo[: a.jobs * 3]:
            mark = os.path.join(P["log"], r["id"] + "_sweep.attempt")
            if attempts(mark) >= 3:
                json.dump(
                    dict(id=r["id"], error="the worker terminated twice on this cube, possibly for lack of memory"),
                    open(os.path.join(P["log"], r["id"] + "_sweep_error.json"), "w"),
                )
                print("%-22s SWEEP ERROR worker terminated twice" % r["id"], flush=True)
                continue
            batch.append(r)
        if not batch:
            continue
        jobs = a.jobs_after if a.jobs_after and a.watch and os.path.exists(os.path.join(P["root"], a.watch)) else a.jobs
        try:
            with ProcessPoolExecutor(max_workers=jobs, mp_context=ctx, max_tasks_per_child=3) as ex:
                futs = [
                    ex.submit(
                        sweep_one,
                        (r["id"], os.path.join(P["work"], r["id"] + ".fits"), a.root, a.config, not a.no_vdb, a.mirror),
                    )
                    for r in batch
                ]
                for f in as_completed(futs):
                    done += 1
                    print(f.result(), flush=True)
        except BrokenProcessPool:
            print("sweep: a worker was killed, restarting the pool", flush=True)
            time.sleep(5)
    print("sweep: done, %d objects this run" % done, flush=True)


def cmd_gate(a):
    import subprocess

    from .houdini.gate import gate

    P = _paths(a.root)
    gd = os.path.join(P["root"], a.out)
    os.makedirs(gd, exist_ok=True)
    rows = select(cat.load(a.catalog), a.group, a.ids, a.role, a.limit, a.shard, a.survey)
    todo = [
        r
        for r in rows
        if os.path.exists(os.path.join(P["vdb"], r["id"] + ".vdb"))
        and not os.path.exists(os.path.join(gd, "gate_%s.json" % r["id"]))
        and (a.all_ok or (read_prep(P, r["id"]) or {}).get("accepted", True))
    ]
    print(
        "gate: %d volumes to render (%s, %d samples, %d per blender process)"
        % (len(todo), a.device, a.samples, a.batch),
        flush=True,
    )
    t_end = time.time() + a.minutes * 60 if a.minutes else None
    here = os.path.dirname(os.path.abspath(__file__))
    script = os.path.join(here, "blender", "cycles_render.py")
    n_pass = n_fail = n_err = 0
    for k in range(0, len(todo), a.batch):
        if t_end and time.time() > t_end:
            print("gate: time budget used, %d left" % (len(todo) - k), flush=True)
            break
        ids = [r["id"] for r in todo[k : k + a.batch]]
        args = [
            ",".join(ids),
            P["vdb"],
            gd,
            "--samples",
            str(a.samples),
            "--device",
            a.device,
            "--step-rate",
            str(a.step_rate),
        ]
        cmd = [a.blender, "-b", "-P", script, "--"] + args if a.blender else [sys.executable, script] + args
        run = subprocess.run(cmd, capture_output=True, text=True)
        for oid in ids:
            exr = os.path.join(gd, oid + "_plain.exr")
            rj = os.path.join(gd, oid + "_plain.json")
            if not os.path.exists(exr) or not os.path.exists(rj):
                n_err += 1
                print(
                    "%-22s render failed: %s" % (oid, (run.stderr or run.stdout)[-200:].replace("\n", " ")), flush=True
                )
                continue
            try:
                rm = json.load(open(rj))
                g = gate(
                    exr,
                    oid,
                    P["vdb"],
                    out_dir=gd,
                    tol=a.tol,
                    cube_path=os.path.join(P["work"], oid + ".fits"),
                    beam_fwhm_px=2.5 if oid.startswith("synth_") else None,
                    plot=a.plots,
                    quiet=True,
                    extra=dict(
                        samples=a.samples,
                        step=a.step_rate,
                        device=rm.get("device", a.device),
                        backend=rm.get("backend"),
                        gpu=rm.get("gpu"),
                        blender=rm.get("blender"),
                        seconds=round(rm.get("seconds", 0), 1),
                    ),
                )
                n_pass += bool(g["passed"])
                n_fail += not g["passed"]
                print(
                    "%-22s %s  largest mismatch %.3f%% of peak, rms %.3f%%  (%s, render %.1fs)"
                    % (
                        oid,
                        "pass" if g["passed"] else "FAIL",
                        100 * g["max_rel_dev_of_peak"],
                        100 * g["rms_rel_dev_of_peak"],
                        rm.get("backend"),
                        rm.get("seconds", 0),
                    ),
                    flush=True,
                )
                if not a.keep_exr:
                    os.remove(exr)
                os.remove(rj)
                mirror(os.path.join(gd, "gate_%s.json" % oid), P, a.mirror)
            except BaseException as e:
                n_err += 1
                print("%-22s gate failed: %s" % (oid, str(e)[:200]), flush=True)
    print("gate: done, %d pass, %d fail, %d not rendered" % (n_pass, n_fail, n_err), flush=True)


def cmd_qa(a):
    from .autoprep import FROM_THE_CUT, qa_metrics

    P = _paths(a.root)
    rows = select(cat.load(a.catalog), a.group, a.ids, a.role, a.limit, a.shard, a.survey)
    n = changed = missing = 0
    for r in rows:
        p = read_prep(P, r["id"])
        if not p or p.get("status") != "ok" or ("edge_excess" in p and not a.all):
            continue
        path = next(
            (
                f
                for f in [os.path.join(d, r["id"] + ".fits") for d in [P["work"]] + (a.also or [])]
                if os.path.exists(f)
            ),
            None,
        )
        if not path:
            missing += 1
            continue
        q = qa_metrics(path, (p.get("rules") or {}).get("n_edge", 3))
        q["flags"] += [f for f in p.get("flags", []) if f in FROM_THE_CUT]
        was = bool(p.get("accepted"))
        p.update(q)
        json.dump(p, open(prep_json(P, r["id"]), "w"), indent=1)
        mirror(prep_json(P, r["id"]), P, a.mirror)
        n += 1
        if was != p["accepted"]:
            changed += 1
            print("%-22s %s  %s" % (r["id"], "accepted" if p["accepted"] else "not accepted", p["flags"]), flush=True)
    print(
        "qa: quality check redone for %d cubes, %d changed, %d working cubes not found" % (n, changed, missing),
        flush=True,
    )


def cmd_status(a):
    P = _paths(a.root)
    rows = cat.load(a.catalog)
    tab = {}
    for r in rows:
        t = tab.setdefault(r["group"], dict(catalog=0, prepared=0, accepted=0, rejected=0, error=0, scored=0, vdb=0))
        t["catalog"] += 1
        p = read_prep(P, r["id"])
        if p:
            if p.get("status") == "ok":
                t["prepared"] += 1
                t["accepted"] += bool(p.get("accepted"))
            elif p.get("status") == "rejected":
                t["rejected"] += 1
            else:
                t["error"] += 1
        t["scored"] += os.path.exists(os.path.join(P["obj"], r["id"], "scorecard.json"))
        t["vdb"] += os.path.exists(os.path.join(P["vdb"], r["id"] + ".vdb"))
    cols = ["catalog", "prepared", "accepted", "rejected", "error", "scored", "vdb"]
    print("%-12s " % "group" + " ".join("%9s" % c for c in cols))
    tot = {c: 0 for c in cols}
    for g, t in tab.items():
        print("%-12s " % g + " ".join("%9d" % t[c] for c in cols))
        for c in cols:
            tot[c] += t[c]
    print("%-12s " % "all" + " ".join("%9d" % tot[c] for c in cols))
    return tab


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Catalog pipeline: working cubes, scores, limits and volumes. Every step can be repeated."
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--catalog", default="catalog/objects.csv")
        p.add_argument("--root", default="results/v2")
        p.add_argument("--group", nargs="*")
        p.add_argument("--survey", nargs="*")
        p.add_argument("--ids", nargs="*")
        p.add_argument("--role", nargs="*")
        p.add_argument("--limit", type=int)
        p.add_argument("--shard", type=int, nargs=2, metavar=("I", "N"))
        p.add_argument("--minutes", type=float, help="Stop starting new objects after this many minutes")
        p.add_argument("--mirror", help="Also copy every finished file to this folder")

    p = sub.add_parser("catalog")
    p.add_argument("--out", default="catalog/objects.csv")
    p.add_argument("--cache", default="catalog/cache")
    p = sub.add_parser("acquire")
    common(p)
    p.add_argument("--keep-raw", action="store_true")
    p.add_argument("--retry-errors", action="store_true")
    p.add_argument("--raw", help="Folder for the archive downloads; default: <root>/raw")
    p.add_argument("--per-group", type=int)
    p = sub.add_parser("sweep")
    common(p)
    p.add_argument("--config", default="sweeps/v2.yaml")
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--all-ok", action="store_true", help="Also score cubes that do not meet the quality criteria")
    p.add_argument("--no-vdb", action="store_true")
    p.add_argument("--watch", help="File under the root whose presence indicates that the acquisition has finished")
    p.add_argument("--idle-minutes", type=int, default=20)
    p.add_argument("--jobs-after", type=int, help="Number of workers once the watch file exists")
    p = sub.add_parser("gate")
    common(p)
    p.add_argument("--device", default="CPU", choices=["CPU", "GPU"])
    p.add_argument("--samples", type=int, default=256)
    p.add_argument("--step-rate", type=float, default=0.25)
    p.add_argument("--tol", type=float, default=0.01)
    p.add_argument("--batch", type=int, default=20)
    p.add_argument("--blender", help="Path to a Blender binary; default: the bpy Python package")
    p.add_argument("--plots", action="store_true")
    p.add_argument("--keep-exr", action="store_true")
    p.add_argument(
        "--all-ok", action="store_true", help="Also render the volumes of cubes that do not meet the quality criteria"
    )
    p.add_argument(
        "--out",
        default="gate",
        help="Folder under the root for the results; use gate_<name> for a repeated run with other settings, which the report lists next to the main run",
    )
    p = sub.add_parser("qa")
    common(p)
    p.add_argument("--also", nargs="*", help="Additional folders that may hold the working cubes")
    p.add_argument("--all", action="store_true")
    p = sub.add_parser("status")
    common(p)
    a = ap.parse_args(argv)
    if a.cmd == "catalog":
        cat.build(a.out, a.cache)
    elif a.cmd == "acquire":
        cmd_acquire(a)
    elif a.cmd == "sweep":
        cmd_sweep(a)
    elif a.cmd == "gate":
        cmd_gate(a)
    elif a.cmd == "qa":
        cmd_qa(a)
    elif a.cmd == "status":
        cmd_status(a)


if __name__ == "__main__":
    main()
