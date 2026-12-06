import argparse
import json
import os

import numpy as np
import yaml

from ..io import cube_hash, load_cube
from ..render import render


def _vdb_module():
    for name in ("openvdb", "pyopenvdb"):
        try:
            return __import__(name)
        except ImportError:
            continue
    try:
        import glob
        import sys

        import bpy

        d = os.path.dirname(os.path.abspath(bpy.__file__))
        for _ in range(6):
            for sp in glob.glob(os.path.join(d, "python", "lib", "python*", "site-packages")) + glob.glob(
                os.path.join(d, "*", "python", "lib", "python*", "site-packages")
            ):
                if sp not in sys.path:
                    sys.path.append(sp)
            d = os.path.dirname(d)
        return __import__("openvdb")
    except Exception:
        return None


def write_vdb(path, density, stretch=1.0, name="density", meta=None):
    vdb = _vdb_module()
    if vdb is None:
        return False
    grid = vdb.FloatGrid()
    grid.copyFromArray(np.ascontiguousarray(density.transpose(2, 1, 0).astype(np.float32)))
    m = np.eye(4)
    m[2, 2] = stretch
    grid.transform = vdb.createLinearTransform(m.tolist())
    grid.name = name
    grid.gridClass = vdb.GridClass.FOG_VOLUME
    for k, v in (meta or {}).items():
        if isinstance(v, (int, float, str, bool)):
            grid[k] = v
    vdb.write(path, grids=[grid])
    return True


def export_cube(key, path, out, stretch=1.0, yaml_beam=None, npz=True, quiet=False):
    cube = load_cube(path, name=key, beam_fwhm_px=yaml_beam)
    T = np.clip(cube.T, 0, None).astype(np.float32)
    ref = render(cube.T, cube.dv)
    target = T.sum(axis=0) * cube.dv
    scale = float(np.percentile(ref, 99.8))
    from ..io import moment0, sky_mask

    mask = sky_mask(moment0(cube), cube.sigma_m0, 3.0, cube.valid)
    clip_cost = float(np.abs(target - ref)[mask].max() / ref.max())
    meta = dict(
        key=key,
        source=os.path.basename(path),
        cube_hash=cube_hash(path),
        shape_zyx=[int(s) for s in T.shape],
        voxel_size_xyz=[1.0, 1.0, float(stretch)],
        stretch=float(stretch),
        dv_kms=float(cube.dv),
        v_kms=[float(cube.v[0]), float(cube.v[-1])],
        unit="K",
        display_scale_K_kms=scale,
        moment0_max_K_kms=float(ref.max()),
        sigma_K=float(cube.sigma),
        beam_fwhm_px=cube.beam_fwhm_px,
        clip_cost_of_peak=clip_cost,
    )
    os.makedirs(out, exist_ok=True)
    got_vdb = write_vdb(os.path.join(out, key + ".vdb"), T, stretch, "density", meta)
    if npz or not got_vdb:
        np.savez_compressed(
            os.path.join(out, key + ".npz"), density=T, v=cube.v.astype(np.float32), meta=json.dumps(meta)
        )
    np.save(os.path.join(out, key + "_target.npy"), target.astype(np.float32))
    np.save(os.path.join(out, key + "_mask.npy"), mask)
    meta["vdb"] = bool(got_vdb)
    json.dump(meta, open(os.path.join(out, key + ".json"), "w"), indent=1)
    if not quiet:
        print(
            "%-8s %s  scale %.2f K km/s  dv %.3f  clip cost %.4f of peak  -> json + target%s"
            % (
                key,
                T.shape,
                scale,
                cube.dv,
                clip_cost,
                (
                    " + vdb"
                    if got_vdb
                    else " + npz (OpenVDB bindings not available; convert with npz_to_vdb.py in hython)"
                ),
            )
        )
    return meta


def export_truth(truth_path, out, key="disk_truth"):
    tr = np.load(truth_path, allow_pickle=False)
    rho = tr["rho"].astype(np.float32)
    params = json.loads(str(tr["params"]))
    meta = dict(
        key=key,
        source=os.path.basename(truth_path),
        shape_zyx=[int(s) for s in rho.shape],
        voxel_size_xyz=[1.0, 1.0, 1.0],
        stretch=1.0,
        unit="column density units, sum over z = moment0 of the disk",
        params=params,
    )
    np.savez_compressed(os.path.join(out, key + ".npz"), density=rho, meta=json.dumps(meta))
    json.dump(meta, open(os.path.join(out, key + ".json"), "w"), indent=1)
    got_vdb = write_vdb(os.path.join(out, key + ".vdb"), rho, 1.0, "density", meta)
    print("%-8s %s  (true density) -> npz + json%s" % (key, rho.shape, " + vdb" if got_vdb else ""))
    return meta


def main(argv=None):
    ap = argparse.ArgumentParser(description="Export the pilot cubes as volumes for a production renderer.")
    ap.add_argument("--yaml", default="sweeps/v1.yaml")
    ap.add_argument("--cube", default=None, help="One cube key; default: all cubes")
    ap.add_argument("--out", default="results/houdini/vdb")
    ap.add_argument("--stretch", type=float, default=1.0, help="Voxel size along the velocity axis")
    ap.add_argument("--truth", default="data/synthetic_disk_truth.npz")
    a = ap.parse_args(argv)
    cfg = yaml.safe_load(open(a.yaml))
    for key, path in cfg["cubes"].items():
        if a.cube and key != a.cube:
            continue
        if not os.path.exists(path):
            print("skipped %s: %s is missing (run make disk first)" % (key, path))
            continue
        yb = (cfg.get("beams") or {}).get(key)
        export_cube(key, path, a.out, a.stretch, float(yb) if yb else None)
    if (not a.cube or a.cube == "disk") and os.path.exists(a.truth):
        export_truth(a.truth, a.out)


if __name__ == "__main__":
    main()
