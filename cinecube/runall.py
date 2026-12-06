import argparse
import glob
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import time

SMALL = [
    ["THINGS"],
    ["exoALMA", "VANDAM Orion", "MASSES", "COMPLETE", "GAS", "cinecube.synth"],
    ["LITTLE THINGS", "PHANGS-ALMA", "DSHARP", "HALOGAS"],
]
LARGE = [
    (["THINGS"], 2),
    (["PHANGS-ALMA"], 2),
    (["VANDAM Orion"], 2),
    (["exoALMA", "MASSES", "COMPLETE", "GAS", "cinecube.synth", "DSHARP", "HALOGAS"], 1),
    (["LITTLE THINGS"], 1),
]
NEED_GB = dict(work=5.5, vdb=2.5, small=0.5)


def has_gpu():
    try:
        return subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True).returncode == 0
    except OSError:
        return False


def say(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def streams(cores, a):
    base = [
        sys.executable,
        "-m",
        "cinecube.pipeline",
        "acquire",
        "--root",
        a.root,
        "--catalog",
        a.catalog,
        "--minutes",
        str(a.minutes),
    ]
    if a.raw:
        base += ["--raw", a.raw]
    if a.ids or a.per_group:
        sel = (["--ids"] + a.ids if a.ids else []) + (["--per-group", str(a.per_group)] if a.per_group else [])
        return [[base + sel]]
    main = ["--role", "primary", "control"]
    from . import catalog as cat

    in_catalog = sorted(set(r["survey"] for r in cat.load(a.catalog)))
    if cores >= 6:
        other = [x for x in in_catalog if not any(x in sv for sv, _ in LARGE)]
        out = []
        for surveys, n in LARGE:
            for i in range(n):
                out.append([base + main + ["--survey"] + surveys + (["--shard", str(i), str(n)] if n > 1 else [])])
    else:
        other = [x for x in in_catalog if not any(x in sv for sv in SMALL)]
        out = [[base + main + ["--survey"] + sv] for sv in SMALL]
    if other:
        out[-1].append(base + main + ["--survey"] + other)
    out[-1].append(base + ["--role", "repeat"])
    return out


def counts(root):
    acc = ok = bad = 0
    for f in glob.glob(os.path.join(root, "work", "*_prep.json")):
        try:
            p = json.load(open(f))
        except Exception:
            continue
        if p.get("status") == "ok":
            ok += 1
            acc += bool(p.get("accepted"))
        else:
            bad += 1
    return dict(
        cut=ok,
        accepted=acc,
        rejected_or_error=bad,
        scored=len(glob.glob(os.path.join(root, "objects", "*", "scorecard.json"))),
        volumes=len(glob.glob(os.path.join(root, "vdb", "*.vdb"))),
        gated=len(glob.glob(os.path.join(root, "gate", "gate_*.json"))),
    )


def copy_safe(src, dst, tries=4, wait=5):
    tmp = dst + ".part"
    for k in range(tries):
        try:
            os.makedirs(os.path.dirname(dst) or ".", exist_ok=True)
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
            try:
                st = os.stat(src)
                os.utime(dst, (st.st_atime, st.st_mtime))
            except OSError:
                pass
            return True
        except OSError as err:
            try:
                os.remove(tmp)
            except OSError:
                pass
            if k == tries - 1:
                say("keep: %s not copied after %d tries (%s)" % (os.path.basename(src), tries, err))
                return False
            time.sleep(wait * (k + 1))


def copy_many(pairs, threads=8):
    if not pairs:
        return 0
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(threads) as ex:
        return sum(ex.map(lambda p: bool(copy_safe(*p)), pairs))


def copy_new(src, dst, want=None):
    if not os.path.isdir(src):
        return 0
    os.makedirs(dst, exist_ok=True)
    have = {e.name: (e.stat().st_size, e.stat().st_mtime) for e in os.scandir(dst) if e.is_file()}
    pairs = []
    for e in os.scandir(src):
        if not e.is_file() or e.name.endswith(".part") or (want and not want(e.name)):
            continue
        s = e.stat()
        h = have.get(e.name)
        if h and h[0] == s.st_size and h[1] >= s.st_mtime - 2:
            continue
        pairs.append((e.path, os.path.join(dst, e.name)))
    return copy_many(pairs)


def keep_level(keep):
    if not keep:
        return []
    os.makedirs(keep, exist_ok=True)
    free = shutil.disk_usage(keep).free / 1e9
    have = (
        sum(
            os.path.getsize(os.path.join(d, f))
            for sub in ("work", "vdb")
            for d, _, fs in os.walk(os.path.join(keep, sub))
            for f in fs
        )
        / 1e9
    )
    room = free + have
    lv = ["small"]
    if room > NEED_GB["small"] + NEED_GB["vdb"]:
        lv.append("vdb")
    if room > NEED_GB["small"] + NEED_GB["vdb"] + NEED_GB["work"]:
        lv.append("work")
    say("keep folder %s: %.1f GB free, keeping: %s" % (keep, free, ", ".join(lv)))
    return lv


def pack(root, keep, name, members):
    tmp = os.path.join(root, name)
    with tarfile.open(tmp, "w:gz" if name.endswith("gz") else "w") as t:
        for rel in members:
            if os.path.exists(os.path.join(root, rel)):
                t.add(os.path.join(root, rel), arcname=rel)
    copy_safe(tmp, os.path.join(keep, name))
    os.remove(tmp)


def sync(root, keep, levels, final=False):
    if not keep:
        return
    t0 = time.time()
    try:
        small = [
            os.path.relpath(f, root)
            for f in glob.glob(os.path.join(root, "work", "*_prep.json"))
            + glob.glob(os.path.join(root, "objects", "*", "*.json"))
            + glob.glob(os.path.join(root, "gate*", "gate_*.json"))
            + glob.glob(os.path.join(root, "logs", "*"))
        ]
        pack(root, keep, "state.tar.gz", small)
        n = 0
        if "vdb" in levels:
            n += copy_new(os.path.join(root, "vdb"), os.path.join(keep, "vdb"))
        if "work" in levels:
            n += copy_new(os.path.join(root, "work"), os.path.join(keep, "work"), lambda f: f.endswith(".fits"))
        if final:
            pack(
                root,
                keep,
                "frames.tar",
                [os.path.relpath(f, root) for f in glob.glob(os.path.join(root, "objects", "*", "frames"))],
            )
            for sub in ["tables", "figures"] + sorted(
                os.path.basename(d) for d in glob.glob(os.path.join(root, "gate*")) if os.path.isdir(d)
            ):
                n += copy_new(os.path.join(root, sub), os.path.join(keep, sub))
            for sub in ("work", "logs"):
                n += copy_new(os.path.join(root, sub), os.path.join(keep, sub), lambda f: not f.endswith(".fits"))
            for d in glob.glob(os.path.join(root, "objects", "*")):
                n += copy_new(d, os.path.join(keep, "objects", os.path.basename(d)))
            if os.path.exists(os.path.join(root, "REPORT.md")):
                copy_safe(os.path.join(root, "REPORT.md"), os.path.join(keep, "REPORT.md"))
        say("keep: %d files copied in %.0f s" % (n, time.time() - t0))
    except Exception as e:
        say("keep: sync failed (%s), the run goes on" % e)


def restore(root, keep, gpu):
    if not keep or not os.path.isdir(keep):
        return
    fresh = not glob.glob(os.path.join(root, "work", "*_prep.json"))
    for name in ("state.tar.gz", "frames.tar"):
        f = os.path.join(keep, name)
        local = os.path.join(root, name)
        if fresh and os.path.exists(f) and copy_safe(f, local):
            with tarfile.open(local) as t:
                t.extractall(root, filter="data")
            os.remove(local)
            say("restored %s" % name)

    def listing(sub):
        try:
            return set(os.listdir(os.path.join(keep, sub)))
        except FileNotFoundError:
            return set()
        except OSError:
            return None

    in_work, in_vdb = listing("work"), listing("vdb")
    cubes, side, vols, redo = [], [], [], 0
    for f in glob.glob(os.path.join(root, "work", "*_prep.json")):
        oid = os.path.basename(f)[:-10]
        try:
            p = json.load(open(f))
        except Exception:
            os.remove(f)
            continue
        scored = os.path.exists(os.path.join(root, "objects", oid, "scorecard.json"))
        fits = os.path.join(root, "work", oid + ".fits")
        failed = os.path.exists(os.path.join(root, "logs", oid + "_sweep_error.json"))
        if p.get("status") == "ok" and p.get("accepted") and not scored and not failed and not os.path.exists(fits):
            if in_work is not None and oid + ".fits" in in_work:
                cubes.append((os.path.join(keep, "work", oid + ".fits"), fits))
            elif in_work is not None:
                os.remove(f)
                redo += 1
        if (
            gpu
            and scored
            and p.get("accepted")
            and not os.path.exists(os.path.join(root, "gate", "gate_%s.json" % oid))
        ):
            for ext in ("_mask.npy", "_target.npy", ".json", ".vdb"):
                dst = os.path.join(root, "vdb", oid + ext)
                if in_vdb and oid + ext in in_vdb and not os.path.exists(dst):
                    (vols if ext == ".vdb" else side).append((os.path.join(keep, "vdb", oid + ext), dst))
    back, n_side, vol = copy_many(cubes), copy_many(side), copy_many(vols)
    lost = len(cubes) + len(side) + len(vols) - back - n_side - vol
    if in_work is None or in_vdb is None:
        say("restore: the keep folder could not be listed, run again to pick up what is there")
    if back or redo or vol or lost:
        say(
            "restore: %d working cubes copied back, %d to cut again, %d volumes copied back for the gate"
            % (back, redo, vol)
            + (", %d files could not be read from the keep folder, run again to pick them up" % lost if lost else "")
        )


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Run the complete pipeline: download and cut the cubes in parallel, score the frames, export the volumes, run the path tracer check and write the report. The command can be repeated; finished work is skipped."
    )
    ap.add_argument("--root", default="results/v2")
    ap.add_argument("--catalog", default="catalog/objects.csv")
    ap.add_argument("--raw", help="Folder for the archive downloads; default: <root>/raw")
    ap.add_argument(
        "--keep",
        help="Second folder, for example a mounted drive, that receives the results during the run and is read back when the root is empty",
    )
    ap.add_argument("--jobs", type=int, help="Number of sweep workers; default: half the cores")
    ap.add_argument("--minutes", type=float, default=600, help="Stop starting new objects after this many minutes")
    ap.add_argument(
        "--device",
        default="auto",
        choices=["auto", "CPU", "GPU", "none"],
        help="Device for the path tracer check; auto uses a GPU if present and skips the check otherwise",
    )
    ap.add_argument("--samples", type=int, default=256)
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--per-group", type=int)
    ap.add_argument("--every", type=float, default=60, help="Seconds between status lines")
    ap.add_argument("--no-report", action="store_true")
    a = ap.parse_args(argv)

    t0 = time.time()
    cores = os.cpu_count() or 2
    gpu = has_gpu()
    jobs = a.jobs or max(2, cores // 2)
    os.makedirs(os.path.join(a.root, "logs"), exist_ok=True)
    say("cores %d, gpu %s, sweep workers %d, root %s" % (cores, "yes" if gpu else "no", jobs, a.root))
    levels = keep_level(a.keep)
    restore(a.root, a.keep, gpu or a.device in ("CPU", "GPU"))
    subprocess.run(
        [sys.executable, "-m", "cinecube.pipeline", "qa", "--root", a.root, "--catalog", a.catalog]
        + (["--also", os.path.join(a.keep, "work")] if a.keep else [])
    )
    done_flag = os.path.join(a.root, "acquire.done")
    if os.path.exists(done_flag):
        os.remove(done_flag)

    procs = []
    for k, seq in enumerate(streams(cores, a)):
        log = open(os.path.join(a.root, "logs", "acquire_%d.log" % k), "a")
        procs.append(
            subprocess.Popen(
                ["bash", "-c", " ; ".join(shlex.join(c) for c in seq)],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        )
    sel = (["--ids"] + a.ids) if a.ids else []
    sw = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "cinecube.pipeline",
            "sweep",
            "--root",
            a.root,
            "--catalog",
            a.catalog,
            "--jobs",
            str(jobs),
            "--watch",
            "acquire.done",
            "--jobs-after",
            str(cores),
            "--idle-minutes",
            "30",
            "--minutes",
            str(a.minutes),
        ]
        + sel,
        stdin=subprocess.DEVNULL,
        stdout=open(os.path.join(a.root, "logs", "sweep.log"), "a"),
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    say("%d download streams and the sweep are running, logs in %s/logs" % (len(procs), a.root))

    last_sync = last_say = time.time()
    try:
        while True:
            time.sleep(5)
            alive = sum(p.poll() is None for p in procs)
            if not alive and not os.path.exists(done_flag):
                open(done_flag, "w").write("done")
            over = sw.poll() is not None and not alive
            if not over and time.time() - last_say < a.every:
                continue
            last_say = time.time()
            c = counts(a.root)
            say(
                "cut %(cut)d (accepted %(accepted)d, rejected or error %(rejected_or_error)d)  scored %(scored)d  volumes %(volumes)d"
                % c,
                " streams running %d" % alive,
            )
            if a.keep and time.time() - last_sync > 600:
                sync(a.root, a.keep, levels)
                last_sync = time.time()
                try:
                    open(os.path.join(a.keep, "status.txt"), "w").write(
                        "%s %s streams %d\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), json.dumps(c), alive)
                    )
                except OSError:
                    pass
            if over:
                break
            if time.time() - t0 > (a.minutes + 20) * 60:
                say("time budget used, stopping here. run the same command again to continue")
                break
    except KeyboardInterrupt:
        say("interrupted, the background jobs keep running. run the same command again to pick up")
        sync(a.root, a.keep, levels)
        return
    for line in subprocess.run(
        "grep -hE ' (rejected|error): |SWEEP ERROR' %s/logs/acquire_*.log %s/logs/sweep.log | cut -c1-200 | tail -n 40"
        % (a.root, a.root),
        shell=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines():
        print("   ", line)
    sync(a.root, a.keep, levels)

    subprocess.run(
        [sys.executable, "-m", "cinecube.pipeline", "qa", "--root", a.root, "--catalog", a.catalog]
        + (["--also", os.path.join(a.keep, "work")] if a.keep else [])
    )
    dev = a.device if a.device in ("CPU", "GPU") else ("GPU" if gpu else None)
    if a.device == "none":
        dev = None
    if dev:
        say("gate: reference render of every volume in Cycles on the %s" % dev.lower())
        subprocess.run(
            [
                sys.executable,
                "-m",
                "cinecube.pipeline",
                "gate",
                "--root",
                a.root,
                "--catalog",
                a.catalog,
                "--device",
                dev,
                "--samples",
                str(a.samples),
                "--batch",
                "25",
            ]
            + sel
        )
    else:
        c = counts(a.root)
        left = c["accepted"] - c["gated"]
        say(
            "no gpu here, the gate is skipped (%d volumes not gated yet). run the same command on a gpu machine with the same --keep folder and only the gate runs"
            % left
            if left > 0
            else "no gpu here, and nothing left for the gate: all %d volumes are gated" % c["gated"]
        )
    if not a.no_report:
        r = subprocess.run(
            [sys.executable, "-m", "cinecube.report", "--root", a.root, "--catalog", a.catalog],
            capture_output=True,
            text=True,
        )
        print((r.stdout + r.stderr).strip()[-600:], flush=True)
    sync(a.root, a.keep, levels, final=True)
    subprocess.run([sys.executable, "-m", "cinecube.pipeline", "status", "--root", a.root, "--catalog", a.catalog])
    c = counts(a.root)
    say(
        "finished in %.0f min: %d cut, %d accepted, %d scored, %d volumes, %d gated"
        % ((time.time() - t0) / 60, c["cut"], c["accepted"], c["scored"], c["volumes"], c["gated"])
    )


if __name__ == "__main__":
    main()
