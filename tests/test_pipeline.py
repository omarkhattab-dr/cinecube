import csv
import json
import os

import yaml

from cinecube import catalog as cat
from cinecube import pipeline
from cinecube.synth import keplerian_disk, write_fits


def tiny_setup(tmp_path):
    out = keplerian_disk(nx=48, ny=48, nz=32, nv=24, r_in=3.0, r_out=18.0)
    T, v = out[0], out[1]
    disk = str(tmp_path / "disk.fits")
    write_fits(T, v, disk, float(abs(v[1] - v[0])))
    rows = [
        dict(
            {k: "" for k in cat.FIELDS},
            id="synth_tiny",
            name="tiny disk",
            group="synthetic",
            object_type=cat.GROUPS["synthetic"],
            survey="cinecube.synth",
            role="control",
            url="local:" + disk,
        ),
        dict(
            {k: "" for k in cat.FIELDS},
            id="other",
            name="other",
            group="disk",
            object_type=cat.GROUPS["disk"],
            survey="x",
            role="repeat",
            url="local:" + disk,
        ),
    ]
    cpath = str(tmp_path / "objects.csv")
    with open(cpath, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cat.FIELDS)
        w.writeheader()
        w.writerows(rows)
    cfg = yaml.safe_load(open("sweeps/v2.yaml"))
    cfg["operators"] = [
        dict(name="clip"),
        dict(name="colormap", grid=dict(cmap=["inferno"])),
        dict(name="absorb", grid=dict(tau=[0.1, 1.0, 2.0])),
        dict(name="orbit", grid=dict(theta=[0, 30], aspect=[1, 2])),
    ]
    ypath = str(tmp_path / "tiny.yaml")
    yaml.safe_dump(cfg, open(ypath, "w"))
    return cpath, ypath, str(tmp_path / "run")


def test_select_filters_and_shards():
    rows = [
        dict(id="a%d" % i, group="disk" if i % 2 else "cloud", survey="s", role="primary" if i < 8 else "repeat")
        for i in range(10)
    ]
    assert len(pipeline.select(rows, groups=["disk"])) == 5
    assert len(pipeline.select(rows, roles=["primary"])) == 8
    assert [r["id"] for r in pipeline.select(rows, shard=(1, 3))] == ["a1", "a4", "a7"]
    assert len(pipeline.select(rows, per_group=2)) == 4
    assert len(pipeline.select(rows, limit=3)) == 3


def test_attempt_counter(tmp_path):
    p = str(tmp_path / "x.attempt")
    assert pipeline.attempts(p) == 0
    assert pipeline.attempts(p) == 1
    assert pipeline.attempts(p, bump=False) == 2


def test_acquire_sweep_aggregate_end_to_end(tmp_path):
    cpath, ypath, root = tiny_setup(tmp_path)
    P = pipeline._paths(root)
    rows = cat.load(cpath)
    info = pipeline.acquire_one(rows[0], P, rows)
    assert info["status"] == "ok" and os.path.exists(os.path.join(P["work"], "synth_tiny.fits"))
    pj = json.load(open(pipeline.prep_json(P, "synth_tiny")))
    assert pj["mask_px"] > 0 and "flags" in pj
    line = pipeline.sweep_one(("synth_tiny", os.path.join(P["work"], "synth_tiny.fits"), root, ypath, False, None))
    assert "SWEEP ERROR" not in line
    card = json.load(open(os.path.join(P["obj"], "synth_tiny", "scorecard.json")))
    assert len(card["rows"]) == 1 + 1 + 1 + 3 + 4
    assert card["equivalence_max_abs_diff"] < 1e-9 * card["m0_max"]
    env = json.load(open(os.path.join(P["obj"], "synth_tiny", "envelope.json")))
    assert any(e["operator"] == "absorb" for e in env["entries"])
    pngs = os.listdir(os.path.join(P["obj"], "synth_tiny", "frames"))
    assert any(f.startswith("000_reference") for f in pngs) and len(pngs) < 8

    from cinecube.aggregate import run

    O, F, L, summ = run(root, cpath)
    assert len(O) == 2 and int(O["scored"].sum()) == 1
    assert len(F) == len(card["rows"])
    assert summ["flow"]["scored"] == 1 and summ["zero_point"]["worst_relative"] < 1e-9
    assert summ["frames_scored"] == len(card["rows"]) and summ["zero_point"]["n"] == 1
    assert os.path.exists(os.path.join(root, "tables", "objects.csv"))

    def fake_gate(folder, samples, worst):
        os.makedirs(os.path.join(root, folder), exist_ok=True)
        json.dump(
            dict(
                cube="synth_tiny",
                passed=worst < 0.01,
                max_rel_dev_of_peak=worst,
                rms_rel_dev_of_peak=worst / 8,
                scale=1.0,
                extra=dict(samples=samples, device="GPU"),
            ),
            open(os.path.join(root, folder, "gate_synth_tiny.json"), "w"),
        )

    fake_gate("gate", 256, 0.012)
    fake_gate("gate_1024", 1024, 0.006)
    summ = run(root, cpath)[3]
    assert summ["gate"]["n"] == 1 and summ["gate"]["failed"] == ["synth_tiny"] and summ["gate"]["samples"] == [256]
    assert summ["gate"]["more_samples"] == {"synth_tiny": {"1024": 0.006}}

    pj = pipeline.prep_json(P, "synth_tiny")
    prep = json.load(open(pj))
    prep["accepted"] = False
    json.dump(prep, open(pj, "w"))
    O, F, L, summ = run(root, cpath)
    assert summ["flow"]["scored"] == 0 and "frames_scored" not in summ
    assert bool(O.set_index("id").loc["synth_tiny", "scored"]) and len(F) == 0 and len(L) == 0
    assert sum(1 for _ in open(os.path.join(root, "tables", "frames.csv"))) <= 1


def test_mirror_copies_finished_files(tmp_path):
    cpath, ypath, root = tiny_setup(tmp_path)
    P = pipeline._paths(root)
    rows = cat.load(cpath)
    dest = str(tmp_path / "safe")
    pipeline.acquire_one(rows[0], P, rows, mirror_to=dest)
    assert os.path.exists(os.path.join(dest, "work", "synth_tiny.fits"))
    assert os.path.exists(os.path.join(dest, "work", "synth_tiny_prep.json"))


def test_copy_safe_retries_and_leaves_no_partial_file(tmp_path, monkeypatch):
    from cinecube import runall

    src = tmp_path / "a.bin"
    src.write_bytes(b"x" * 1000)
    dst = str(tmp_path / "out" / "a.bin")
    real = runall.shutil.copyfile
    calls = []

    def flaky(s, d):
        calls.append(d)
        if len(calls) < 3:
            open(d, "wb").write(b"half")
            raise ConnectionAbortedError(103, "Software caused connection abort")
        return real(s, d)

    monkeypatch.setattr(runall.shutil, "copyfile", flaky)
    assert runall.copy_safe(str(src), dst, wait=0) is True
    assert len(calls) == 3 and open(dst, "rb").read() == b"x" * 1000
    assert os.listdir(os.path.dirname(dst)) == ["a.bin"]

    calls.clear()
    monkeypatch.setattr(runall.shutil, "copyfile", lambda s, d: (_ for _ in ()).throw(OSError("gone")))
    other = str(tmp_path / "out" / "b.bin")
    assert runall.copy_safe(str(src), other, tries=2, wait=0) is False
    assert not os.path.exists(other) and not os.path.exists(other + ".part")


def test_restore_survives_a_keep_folder_that_drops_reads(tmp_path, monkeypatch):
    from cinecube import runall

    keep, root = tmp_path / "keep", tmp_path / "root"
    (keep / "vdb").mkdir(parents=True)
    (root / "work").mkdir(parents=True)
    (root / "objects" / "obj1").mkdir(parents=True)
    json.dump(dict(status="ok", accepted=True), open(root / "work" / "obj1_prep.json", "w"))
    (root / "objects" / "obj1" / "scorecard.json").write_text("{}")
    for ext in (".vdb", ".json", "_target.npy", "_mask.npy"):
        (keep / "vdb" / ("obj1" + ext)).write_bytes(b"data")
    real = runall.shutil.copyfile
    state = dict(n=0)

    def flaky(s, d):
        state["n"] += 1
        if state["n"] == 2:
            raise ConnectionAbortedError(103, "Software caused connection abort")
        return real(s, d)

    monkeypatch.setattr(runall.shutil, "copyfile", flaky)
    monkeypatch.setattr(runall.time, "sleep", lambda s: None)
    runall.restore(str(root), str(keep), True)
    assert sorted(os.listdir(root / "vdb")) == ["obj1.json", "obj1.vdb", "obj1_mask.npy", "obj1_target.npy"]


def test_copy_new_skips_what_is_there_even_with_coarse_file_times(tmp_path):
    from cinecube import runall

    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir()
    for k in range(5):
        (src / ("f%d.bin" % k)).write_bytes(b"y" * (100 + k))
    (src / "skip.part").write_bytes(b"z")
    assert runall.copy_new(str(src), str(dst)) == 5
    assert sorted(os.listdir(dst)) == ["f%d.bin" % k for k in range(5)]
    for f in os.listdir(dst):
        st = os.stat(dst / f)
        os.utime(dst / f, (st.st_atime, int(st.st_mtime)))
    assert runall.copy_new(str(src), str(dst)) == 0
    (src / "f0.bin").write_bytes(b"y" * 500)
    assert runall.copy_new(str(src), str(dst)) == 1
    assert runall.copy_new(str(src), str(dst), lambda f: f.startswith("nothing")) == 0
