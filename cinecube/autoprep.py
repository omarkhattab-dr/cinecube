import argparse
import json
import os
import re
import warnings

import numpy as np
from scipy import ndimage

warnings.filterwarnings("ignore")

C_KMS = 299792.458
LINES = {
    "HI": 1420.405751768e6,
    "12CO10": 115.2712018e9,
    "12CO21": 230.538e9,
    "12CO32": 345.7959899e9,
    "13CO10": 110.2013543e9,
    "13CO21": 220.3986842e9,
    "13CO32": 330.5879653e9,
    "C18O10": 109.7821734e9,
    "NH3_11": 23.6944955e9,
    "N2H+10": 93.1737637e9,
    "CS76": 342.8828503e9,
}


class Reject(Exception):
    pass


def block_mean_nan(a, f):
    if f == 1:
        return a.astype(np.float32, copy=False), np.isfinite(a).astype(np.float32)
    nv, ny, nx = a.shape
    ny2, nx2 = ny // f, nx // f
    a = a[:, : ny2 * f, : nx2 * f].reshape(nv, ny2, f, nx2, f)
    ok = np.isfinite(a)
    cnt = ok.sum(axis=(2, 4)).astype(np.float32)
    tot = np.where(ok, a, 0).sum(axis=(2, 4), dtype=np.float64)
    out = np.full(cnt.shape, np.nan, dtype=np.float32)
    np.divide(tot, cnt, out=out, where=cnt > 0)
    return out, cnt / (f * f)


def aips_beam(header):
    for card in header.get("HISTORY", []):
        m = re.search(r"BMAJ=\s*([0-9.eE+-]+)\s+BMIN=\s*([0-9.eE+-]+)\s+BPA=\s*([0-9.eE+-]+)", str(card))
        if m:
            return float(m.group(1)), float(m.group(2)), float(m.group(3))
    return None


def find_beam(sc, header, fallback_arcsec=None):
    try:
        if getattr(sc, "beams", None) is not None:
            bs = sc.beams
            return (
                float(np.median([b.major.to("deg").value for b in bs])),
                float(np.median([b.minor.to("deg").value for b in bs])),
                float(np.median([b.pa.to("deg").value for b in bs])),
                "beams table (median)",
            )
    except Exception:
        pass
    if header.get("BMAJ"):
        return float(header["BMAJ"]), float(header.get("BMIN", header["BMAJ"])), float(header.get("BPA", 0.0)), "header"
    a = aips_beam(header)
    if a:
        return a[0], a[1], a[2], "aips history"
    if fallback_arcsec:
        return fallback_arcsec / 3600.0, fallback_arcsec / 3600.0, 0.0, "catalog"
    return None


RIM = 0.15
EDGE_EXCESS = 1.4
NOT_ACCEPTED = ("small_mask", "no_core", "under_5_beams", "low_snr", "edge_dominated")
FROM_THE_CUT = ("no_line_free_edges", "cropped")


def robust_sigma(a, axis=None):
    med = np.nanmedian(a, axis=axis, keepdims=True)
    return 1.4826 * np.nanmedian(np.abs(a - med), axis=axis)


def noise_map(B):
    nv = B.shape[0]
    s2 = np.zeros(B.shape[1:], dtype=np.float64)
    cnt = np.zeros(B.shape[1:], dtype=np.int32)
    for i in range(nv):
        x = np.nan_to_num(B[i])
        neg = x < 0
        cnt += neg
        s2 += np.where(neg, x, 0.0) ** 2
    n = np.sqrt(s2 / np.maximum(cnt, 1))
    good = (cnt >= max(4, 0.1 * nv)) & (n > 0)
    if not good.any():
        raise Reject("no finite noise")
    fill = float(np.median(n[good]))
    n = np.where(good, n, fill)
    n = ndimage.gaussian_filter(ndimage.median_filter(n, 9), 3.0)
    return np.clip(n, 0.3 * fill, None), fill


def find_signal(B, beam_px, snr=4.0, min_beams=2.0, noisy=1.5, det=2):
    nmap, n0 = noise_map(B)
    nv, ny, nx = B.shape
    det = det if min(ny, nx) // det >= 32 else 1
    nyd, nxd = ny // det, nx // det
    D = np.empty((nv, nyd, nxd), dtype=np.float32)
    okc = np.zeros((nyd, nxd), dtype=np.float32)
    nd = np.sqrt(block_mean_nan((nmap**2)[None, : nyd * det, : nxd * det].astype(np.float32), det)[0][0]) / det
    for i in range(nv):
        d, fr = block_mean_nan(B[i : i + 1, : nyd * det, : nxd * det], det)
        D[i] = np.nan_to_num(d[0]) / nd
        okc += fr[0] > 0.5
    ok = okc > 0.5 * nv
    if ok.sum() < 64:
        raise Reject("almost all blank")
    bp = beam_px / det
    S = ndimage.gaussian_filter(D, (0, bp / 2.3548, bp / 2.3548))
    S = ndimage.uniform_filter1d(S, 3, axis=0)
    inner = ndimage.binary_erosion(ok, iterations=max(1, int(round(bp))))
    use = inner if inner.sum() >= 64 else ok
    samp = S[:, use]
    if samp.size > 2000000:
        samp = samp.ravel()[:: samp.size // 2000000 + 1]
    s1 = float(robust_sigma(samp))
    del samp
    if not s1 > 0:
        raise Reject("flat data")
    S /= s1
    S[:, ~ok] = 0
    m = S > snr
    lab, n = ndimage.label(m, structure=np.ones((3, 3, 3)))
    empty = np.zeros((ny, nx))
    if n == 0:
        return empty, empty.astype(bool), np.zeros(nv, bool), nmap, n0
    idx = np.arange(1, n + 1)
    vol = ndimage.sum(m, lab, idx)
    peak = ndimage.maximum(S, lab, idx)
    flux = ndimage.sum(D, lab, idx)
    min_vox = max(8.0, min_beams * 1.133 * bp**2 * 2)
    keep = (vol >= min_vox) & ((peak >= snr + 1.5) | (vol >= 4 * min_vox)) & (flux > 0)
    if keep.any():
        keep &= flux >= 0.03 * flux[keep].max()
    lut = np.zeros(n + 1, dtype=bool)
    lut[idx[keep]] = True
    out = lut[lab]
    del lab, m
    out = ndimage.binary_dilation(out, structure=np.ones((3, 3, 3)))
    if not out.any():
        return empty, empty.astype(bool), np.zeros(nv, bool), nmap, n0
    wd = (np.where(out, D, 0).clip(0, None) * nd[None]).sum(axis=0)
    up = lambda a: np.pad(np.repeat(np.repeat(a, det, axis=0), det, axis=1), ((0, ny - nyd * det), (0, nx - nxd * det)))
    w = up(wd)
    foot = up(out.any(axis=0))
    edge = (nmap > noisy * n0) & ~ndimage.binary_dilation(foot, iterations=max(2, int(round(2 * beam_px))))
    if edge.any() and edge.mean() < 0.9:
        B[:, edge] = np.nan
    return w, foot, (out, det), nmap, n0


def flux_extent(profile, tail=0.005):
    c = np.cumsum(np.clip(profile, 0, None))
    if c[-1] <= 0:
        idx = np.where(profile != 0)[0]
        return (int(idx.min()), int(idx.max()) + 1) if idx.size else (0, len(profile))
    lo = int(np.searchsorted(c, tail * c[-1]))
    hi = int(np.searchsorted(c, (1 - tail) * c[-1])) + 1
    return lo, min(hi, len(profile))


def square_box(w, shape, fill=0.8, min_side=48):
    y0, y1 = flux_extent(w.sum(axis=1))
    x0, x1 = flux_extent(w.sum(axis=0))
    side = int(np.ceil(max(y1 - y0, x1 - x0) / fill))
    side = max(side, min_side)
    cy, cx = 0.5 * (y0 + y1), 0.5 * (x0 + x1)
    ny, nx = shape
    side = min(side, ny, nx)
    a = int(round(cy - side / 2))
    a = min(max(a, 0), ny - side)
    b = int(round(cx - side / 2))
    b = min(max(b, 0), nx - side)
    return a, a + side, b, b + side


def to_kelvin_factor(unit, nu_hz, bmaj_deg, bmin_deg):
    txt = str(unit or "").strip()
    low = txt.lower().replace(" ", "")
    if low in ("", "none", "dimensionless", "undefined"):
        return None, "no unit, treated as K"
    if low.startswith("k") and "jy" not in low:
        return np.ones_like(nu_hz), "already K (%s)" % txt
    if "jy" in low:
        scale = 1.0
        if low.startswith("mjy"):
            scale = 1e-3
        elif low.startswith("ujy") or low.startswith("microjy"):
            scale = 1e-6
        if "beam" not in low:
            return None, "unit %s is not per beam, treated as K" % txt
        if not bmaj_deg:
            raise Reject("Jy/beam and no beam")
        th = bmaj_deg * 3600.0 * bmin_deg * 3600.0
        return scale * 1.222e6 / ((nu_hz / 1e9) ** 2 * th), "%s -> K with the beam" % txt
    return None, "unit %s left as is, treated as K" % txt


def autoprep(
    path,
    out,
    name=None,
    line=None,
    restfrq=None,
    beam_arcsec=None,
    unit=None,
    center_deg=None,
    fov_arcmin=None,
    vrange=None,
    target_beam_px=2.5,
    min_beam_px=2.0,
    max_px=320,
    max_chan=128,
    n_edge=3,
    snr=4.0,
    fill=0.8,
    source=None,
    quiet=False,
):
    import astropy.units as u
    from astropy.io import fits
    from astropy.wcs.utils import proj_plane_pixel_scales
    from spectral_cube import SpectralCube

    say = (lambda *a: None) if quiet else print
    sc = SpectralCube.read(path)
    if hasattr(sc, "stokes_data"):
        sc = sc.stokes_data[list(sc.components)[0]] if hasattr(sc, "components") else sc
    h0 = sc.header
    nv0, ny0, nx0 = sc.shape
    ctype3_in = str(h0.get("CTYPE3"))
    unit_in = unit or str(h0.get("BUNIT", "") or sc.unit)

    rest = restfrq or h0.get("RESTFRQ") or h0.get("RESTFREQ") or (LINES.get(line) if line else None)
    try:
        if rest:
            scv = sc.with_spectral_unit(u.km / u.s, velocity_convention="radio", rest_value=float(rest) * u.Hz)
        else:
            scv = sc.with_spectral_unit(u.km / u.s)
    except Exception:
        if sc.spectral_axis.unit.is_equivalent(u.Hz):
            raise Reject("frequency axis and no rest frequency")
        scv = sc.with_spectral_unit(u.km / u.s)
    v_all = np.asarray(scv.spectral_axis.value, dtype=np.float64)
    if not np.all(np.isfinite(v_all)) or nv0 < 2 * n_edge + 4:
        raise Reject("bad or too short spectral axis (%d channels)" % nv0)

    pix = float(abs(proj_plane_pixel_scales(sc.wcs.celestial)[0]) * 3600.0)
    bm = find_beam(sc, h0, beam_arcsec)
    if bm is None:
        raise Reject("no beam in the file or the catalog")
    bmaj, bmin, bpa, beam_src = bm
    beam_px_in = bmaj * 3600.0 / pix

    Y0, Y1, X0, X1 = 0, ny0, 0, nx0
    if center_deg is not None and fov_arcmin:
        from astropy.coordinates import SkyCoord

        px, py = SkyCoord(center_deg[0], center_deg[1], unit="deg").to_pixel(sc.wcs.celestial)
        half = 0.5 * fov_arcmin * 60.0 / pix
        Y0, Y1 = int(max(0, py - half)), int(min(ny0, py + half))
        X0, X1 = int(max(0, px - half)), int(min(nx0, px + half))
        if Y1 - Y0 < 16 or X1 - X0 < 16:
            raise Reject("region is outside the map")
    C0, C1 = 0, nv0
    if vrange is not None:
        sel = np.where((v_all >= min(vrange)) & (v_all <= max(vrange)))[0]
        if sel.size < 2 * n_edge + 4:
            raise Reject("velocity window has %d channels" % sel.size)
        C0, C1 = int(sel.min()), int(sel.max()) + 1

    b1 = max(1, int(beam_px_in // target_beam_px))
    while b1 > 1 and ((Y1 - Y0) // b1 < 48 or (X1 - X0) // b1 < 48):
        b1 -= 1
    ny1, nx1 = (Y1 - Y0) // b1, (X1 - X0) // b1
    nvr = C1 - C0
    B = np.empty((nvr, ny1, nx1), dtype=np.float32)
    frac = np.zeros((ny1, nx1), dtype=np.float32)
    data = sc.unmasked_data
    step = max(1, int(6e7 // max(1, (Y1 - Y0) * (X1 - X0) * 4)))
    for c in range(0, nvr, step):
        q = data[C0 + c : C0 + c + step, Y0:Y1, X0:X1]
        blk = np.asarray(getattr(q, "value", q), dtype=np.float32)
        B[c : c + step], fr = block_mean_nan(blk, b1)
        frac = np.maximum(frac, fr.max(axis=0))
    del blk
    v = v_all[C0:C1]
    B[:, frac < 0.5] = np.nan
    if not np.isfinite(B).any():
        raise Reject("all blank")
    beam_px = beam_px_in / b1

    w, foot, det3, nmap, n0 = find_signal(B, beam_px, snr)
    if not foot.any():
        raise Reject("no signal above %.1f sigma" % snr)
    mask_d, det = det3
    y0, y1, x0, x1 = square_box(w, foot.shape, fill)
    side = max(y1 - y0, x1 - x0)

    b2 = 1
    if side > max_px:
        want = int(np.ceil(side / max_px))
        allowed = max(1, int(beam_px // min_beam_px))
        b2 = min(want, allowed)
    kept = 1.0
    if side // b2 > max_px:
        tot = float(w.sum())
        yy, xx = np.mgrid[0 : w.shape[0], 0 : w.shape[1]]
        cy, cx = float((w * yy).sum() / tot), float((w * xx).sum() / tot)
        half = max_px * b2 // 2
        y0 = int(min(max(cy - half, 0), max(foot.shape[0] - 2 * half, 0)))
        y1 = min(y0 + 2 * half, foot.shape[0])
        x0 = int(min(max(cx - half, 0), max(foot.shape[1] - 2 * half, 0)))
        x1 = min(x0 + 2 * half, foot.shape[1])
        kept = float(w[y0:y1, x0:x1].sum() / tot)

    chan = np.where(
        mask_d[:, y0 // det : max(y1 // det, y0 // det + 1), x0 // det : max(x1 // det, x0 // det + 1)].any(axis=(1, 2))
    )[0]
    if chan.size == 0:
        raise Reject("no signal left in the crop")
    lo, hi = int(chan.min()), int(chan.max()) + 1
    fs = 1
    pad = max(n_edge + 2, int(np.ceil(0.15 * (hi - lo))))
    if (hi - lo) + 2 * pad > max_chan:
        fs = int(np.ceil(((hi - lo) + 2 * pad) / max_chan))
        pad = max(pad, (n_edge + 1) * fs)
        fs = int(np.ceil(((hi - lo) + 2 * pad) / max_chan))
    lo2, hi2 = max(0, lo - pad), min(nvr, hi + pad)
    free_lo, free_hi = (lo - lo2) // fs, (hi2 - hi) // fs
    nvc = ((hi2 - lo2) // fs) * fs
    off = ((hi2 - lo2) - nvc) // 2
    lo2, hi2 = lo2 + off, lo2 + off + nvc

    T = B[lo2:hi2, y0:y1, x0:x1]
    foot_frac = float(foot[y0:y1, x0:x1].mean())
    vv = v[lo2:hi2]
    if fs > 1:
        T = T.reshape(nvc // fs, fs, *T.shape[1:]).mean(axis=1)
        vv = vv.reshape(nvc // fs, fs).mean(axis=1)
    if b2 > 1:
        T, _ = block_mean_nan(T, b2)
    down = b1 * b2
    beam_px_out = beam_px_in / down
    dv = float(np.median(np.diff(vv)))

    nu = float(rest) * (1.0 - vv / C_KMS) if rest else np.full_like(vv, np.nan)
    fac, conv = to_kelvin_factor(unit_in, nu, bmaj, bmin)
    if fac is not None:
        if not np.all(np.isfinite(fac)):
            raise Reject("Jy/beam and no rest frequency")
        T = T * fac[:, None, None].astype(np.float32)
    T = T.astype(np.float32)

    gy0, gx0 = Y0 + y0 * b1, X0 + x0 * b1
    try:
        w2 = sc.wcs.celestial.slice((slice(gy0, None, down), slice(gx0, None, down)))
        h = w2.to_header()
        for k in ("WCSAXES", "MJDREF", "MJD-OBS", "DATE-OBS", "MJDREFI", "MJDREFF"):
            h.remove(k, ignore_missing=True)
    except Exception:
        h = fits.Header()
        h["CTYPE1"], h["CTYPE2"] = h0["CTYPE1"], h0["CTYPE2"]
        h["CUNIT1"], h["CUNIT2"] = "deg", "deg"
        h["CDELT1"], h["CDELT2"] = h0["CDELT1"] * down, h0["CDELT2"] * down
        h["CRPIX1"] = (h0["CRPIX1"] - 1 - gx0 - (down - 1) / 2) / down + 1
        h["CRPIX2"] = (h0["CRPIX2"] - 1 - gy0 - (down - 1) / 2) / down + 1
        h["CRVAL1"], h["CRVAL2"] = h0["CRVAL1"], h0["CRVAL2"]
    h["BUNIT"] = "K"
    h["CTYPE3"], h["CUNIT3"], h["CRPIX3"], h["CRVAL3"], h["CDELT3"] = "VRAD", "km/s", 1.0, float(vv[0]), dv
    h["SPECSYS"] = h0.get("SPECSYS", "LSRK")
    if rest:
        h["RESTFRQ"] = float(rest)
    h["BMAJ"], h["BMIN"], h["BPA"] = bmaj, bmin, bpa
    h["OBJECT"] = name or str(h0.get("OBJECT", "")) or os.path.basename(path).split(".")[0]
    h["TELESCOP"] = str(h0.get("TELESCOP", ""))
    h["HISTORY"] = "cinecube.autoprep from %s" % os.path.basename(path)
    h["HISTORY"] = "channels %d:%d bin %d, pixels y %d:%d x %d:%d, block mean %dx%d" % (
        C0 + lo2,
        C0 + hi2,
        fs,
        gy0,
        gy0 + T.shape[1] * down,
        gx0,
        gx0 + T.shape[2] * down,
        down,
        down,
    )
    h["HISTORY"] = "unit: %s. spectral axis %s -> VRAD km/s" % (conv, ctype3_in)
    if source:
        h["HISTORY"] = "source %s" % source[:60]
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    fits.PrimaryHDU(T, header=h).writeto(out, overwrite=True)

    prov = dict(
        status="ok",
        source_file=os.path.basename(path),
        source=source,
        shape_in=[int(nv0), int(ny0), int(nx0)],
        shape_out=list(T.shape),
        unit_in=unit_in,
        unit_note=conv,
        spectral_in=ctype3_in,
        restfrq_hz=float(rest) if rest else None,
        region=[int(Y0), int(Y1), int(X0), int(X1)],
        channels=[int(C0 + lo2), int(C0 + hi2)],
        spectral_bin=int(fs),
        pixels_y=[int(gy0), int(gy0 + T.shape[1] * down)],
        pixels_x=[int(gx0), int(gx0 + T.shape[2] * down)],
        block_mean=int(down),
        pixel_arcsec_in=pix,
        pixel_arcsec_out=pix * down,
        beam_arcsec=bmaj * 3600.0,
        beam_minor_arcsec=bmin * 3600.0,
        beam_source=beam_src,
        beam_fwhm_px_in=beam_px_in,
        beam_fwhm_px=beam_px_out,
        dv_kms=dv,
        v_kms=[float(vv[0]), float(vv[-1])],
        line_channels=int(np.ceil((hi - lo) / fs)),
        free_edge_channels=[int(free_lo), int(free_hi)],
        footprint_fraction=foot_frac,
        flux_fraction_kept=kept,
        detect_snr=snr,
        rules=dict(
            target_beam_px=target_beam_px,
            min_beam_px=min_beam_px,
            max_px=max_px,
            max_chan=max_chan,
            fill=fill,
            n_edge=n_edge,
        ),
    )
    prov.update(qa_metrics(out, n_edge))
    if min(free_lo, free_hi) < n_edge:
        prov["flags"].append("no_line_free_edges")
    if kept < 0.9:
        prov["flags"].append("cropped")
    json.dump(prov, open(out.replace(".fits", "_prep.json"), "w"), indent=1)
    say(
        "wrote %s %s K  dv %.3f km/s  beam %.2f px  bin %dx%d spec %d  flags %s"
        % (out, T.shape, dv, beam_px_out, down, down, fs, prov["flags"])
    )
    return prov


def qa_metrics(path, n_edge=3, k=3.0):
    from .io import load_cube, sky_mask

    cube = load_cube(path, n_edge=n_edge)
    m0 = cube.T.sum(axis=0) * cube.dv
    mask = sky_mask(m0, cube.sigma_m0, k, cube.valid)
    rob = float(robust_sigma(cube.T[:, cube.valid]))
    n = int(mask.sum())
    beam = float(cube.beam_fwhm_px or 2.0)
    diam = 2.0 * np.sqrt(n / np.pi) / beam
    lab, nl = ndimage.label(mask)
    core = int(np.bincount(lab.ravel())[1:].max()) if nl else 0
    q = dict(
        sigma_K=cube.sigma,
        sigma_robust_K=rob,
        edge_noise_ratio=cube.sigma / rob if rob > 0 else None,
        m0_peak=float(m0.max()),
        m0_snr=float(m0.max() / cube.sigma_m0) if cube.sigma_m0 > 0 else None,
        peak_snr=float(cube.T.max() / cube.sigma) if cube.sigma > 0 else None,
        mask_px=n,
        mask_fraction=float(mask.mean()),
        core_px=core,
        core_fraction=float(core / n) if n else 0.0,
        size_beams=float(diam),
        valid_fraction=float(cube.valid.mean()),
        negative_fraction=float((m0[mask] < 0).mean()) if n else None,
    )
    dist = ndimage.distance_transform_edt(np.pad(cube.valid, 1, constant_values=False))[1:-1, 1:-1]
    rim = cube.valid & (dist < RIM * dist.max())
    q["rim_area_fraction"] = float(rim.sum() / max(int(cube.valid.sum()), 1))
    q["mask_in_rim"] = float((mask & rim).sum() / n) if n else 0.0
    q["edge_excess"] = q["mask_in_rim"] / q["rim_area_fraction"] if q["rim_area_fraction"] > 0 else 0.0
    flags = []
    if n < 300:
        flags.append("small_mask")
    if core < max(150, 5 * 1.133 * beam**2):
        flags.append("no_core")
    if diam < 5:
        flags.append("under_5_beams")
    if not q["m0_snr"] or q["m0_snr"] < 10:
        flags.append("low_snr")
    if q["edge_noise_ratio"] is None or q["edge_noise_ratio"] > 1.6:
        flags.append("edges_not_line_free")
    elif q["edge_noise_ratio"] < 0.6:
        flags.append("edges_too_quiet")
    if beam < 1.95:
        flags.append("beam_under_2px")
    if q["valid_fraction"] < 0.7:
        flags.append("partly_blank")
    if n and q["edge_excess"] > EDGE_EXCESS:
        flags.append("edge_dominated")
    q["flags"] = flags
    q["accepted"] = not any(f in flags for f in NOT_ACCEPTED)
    return q


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Reduce an archive cube to a working cube in kelvin with fixed parameters."
    )
    ap.add_argument("--in", dest="path", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--name")
    ap.add_argument("--line")
    ap.add_argument("--restfrq", type=float)
    ap.add_argument("--beam-arcsec", type=float)
    ap.add_argument("--unit")
    ap.add_argument("--center", type=float, nargs=2, help="Right ascension and declination in degrees, used with --fov")
    ap.add_argument("--fov", type=float, help="Field of view in arcminutes")
    ap.add_argument("--max-px", type=int, default=320)
    ap.add_argument("--max-chan", type=int, default=128)
    a = ap.parse_args(argv)
    try:
        autoprep(
            a.path,
            a.out,
            a.name,
            a.line,
            a.restfrq,
            a.beam_arcsec,
            a.unit,
            a.center,
            a.fov,
            max_px=a.max_px,
            max_chan=a.max_chan,
        )
    except Reject as e:
        print("rejected:", e)


if __name__ == "__main__":
    main()
