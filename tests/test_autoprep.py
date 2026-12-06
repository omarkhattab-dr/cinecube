import os

import numpy as np
import pytest
from astropy.io import fits

from cinecube.autoprep import Reject, autoprep, block_mean_nan, flux_extent, to_kelvin_factor
from cinecube.decode import invert_colormap
from cinecube.operators import colormap, grain
from cinecube.render import render

REST = 230.538e9


def raw_cube(path, signal=True, n=240, nv=60, beam_px=6.0, seed=3, unit="Jy/beam", cy=150, cx=90):
    rng = np.random.default_rng(seed)
    from scipy import ndimage

    noise = ndimage.gaussian_filter(rng.normal(0, 1, (nv, n, n)), (0, beam_px / 2.3548, beam_px / 2.3548))
    noise *= 0.01 / noise.std()
    cube = noise.astype(np.float32)
    if signal:
        y, x = np.mgrid[0:n, 0:n]
        blob = np.exp(-(((x - cx) / 28.0) ** 2 + ((y - cy) / 16.0) ** 2))
        for i in range(nv // 2 - 8, nv // 2 + 8):
            cube[i] += (0.2 * blob * np.exp(-(((i - nv // 2) / 6.0) ** 2))).astype(np.float32)
    h = fits.Header()
    pix = 0.05 / 3600
    h["CTYPE1"], h["CTYPE2"], h["CTYPE3"] = "RA---SIN", "DEC--SIN", "FREQ"
    h["CRVAL1"], h["CRVAL2"], h["CRVAL3"] = 150.0, -20.0, REST
    h["CRPIX1"], h["CRPIX2"], h["CRPIX3"] = n / 2, n / 2, nv / 2
    h["CDELT1"], h["CDELT2"], h["CDELT3"] = -pix, pix, -REST * 0.2 / 299792.458
    h["CUNIT1"], h["CUNIT2"], h["CUNIT3"] = "deg", "deg", "Hz"
    h["RESTFRQ"] = REST
    h["BUNIT"] = unit
    h["BMAJ"], h["BMIN"], h["BPA"] = beam_px * pix, beam_px * pix, 0.0
    h["SPECSYS"] = "LSRK"
    fits.PrimaryHDU(cube, header=h).writeto(path, overwrite=True)
    return cube


def test_block_mean_ignores_blanks():
    a = np.arange(16, dtype=np.float32).reshape(1, 4, 4)
    a[0, 0, 0] = np.nan
    out, frac = block_mean_nan(a, 2)
    assert out.shape == (1, 2, 2)
    assert out[0, 0, 0] == pytest.approx((1 + 4 + 5) / 3)
    assert frac[0, 0, 0] == pytest.approx(0.75)
    assert out[0, 1, 1] == pytest.approx((10 + 11 + 14 + 15) / 4)


def test_flux_extent_trims_the_tails():
    p = np.zeros(100)
    p[40:60] = 1.0
    p[5] = 1e-4
    lo, hi = flux_extent(p)
    assert 39 <= lo <= 41 and 59 <= hi <= 61


def test_jy_per_beam_to_kelvin_matches_astropy():
    import astropy.units as u

    nu = np.array([REST])
    fac, note = to_kelvin_factor("Jy/beam", nu, 1.0 / 3600, 0.5 / 3600)
    omega = np.pi * (1.0 * u.arcsec) * (0.5 * u.arcsec) / (4 * np.log(2))
    ref = (1 * u.Jy / u.beam).to(u.K, u.brightness_temperature(REST * u.Hz, beam_area=omega)).value
    assert fac[0] == pytest.approx(ref, rel=2e-3)
    assert to_kelvin_factor("K (Tmb)", nu, None, None)[0][0] == 1.0
    assert to_kelvin_factor("mJy/beam", nu, 1.0 / 3600, 0.5 / 3600)[0][0] == pytest.approx(ref * 1e-3, rel=2e-3)


def test_autoprep_frames_the_source(tmp_path):
    raw = str(tmp_path / "raw.fits")
    out = str(tmp_path / "work.fits")
    raw_cube(raw)
    p = autoprep(raw, out, name="blob", quiet=True)
    assert p["status"] == "ok" and p["accepted"]
    assert p["block_mean"] == 2 and p["beam_fwhm_px"] == pytest.approx(3.0)
    y0, y1 = p["pixels_y"]
    x0, x1 = p["pixels_x"]
    assert abs(0.5 * (y0 + y1) - 150) < 8 and abs(0.5 * (x0 + x1) - 90) < 8
    assert 100 <= (x1 - x0) <= 200
    c0, c1 = p["channels"]
    assert c0 <= 22 - 3 and c1 >= 38 + 3
    assert min(p["free_edge_channels"]) >= 3
    h = fits.getheader(out)
    assert h["BUNIT"] == "K" and h["CTYPE3"] == "VRAD"
    assert 0.7 < p["edge_noise_ratio"] < 1.3
    assert os.path.exists(out.replace(".fits", "_prep.json"))


def test_autoprep_units_match_spectral_cube(tmp_path):
    import astropy.units as u
    from spectral_cube import SpectralCube

    raw = str(tmp_path / "raw.fits")
    out = str(tmp_path / "work.fits")
    raw_cube(raw)
    p = autoprep(raw, out, quiet=True)
    sc = (
        SpectralCube.read(raw)
        .with_spectral_unit(u.km / u.s, velocity_convention="radio", rest_value=REST * u.Hz)
        .to(u.K)
    )
    c0, c1 = p["channels"]
    y0, y1 = p["pixels_y"]
    x0, x1 = p["pixels_x"]
    b = p["block_mean"]
    ref = sc.unmasked_data[c0:c1, y0:y1, x0:x1].value
    ref = ref.reshape(ref.shape[0], ref.shape[1] // b, b, ref.shape[2] // b, b).mean(axis=(2, 4))
    got = fits.getdata(out)
    assert got.shape == ref.shape
    assert np.max(np.abs(got - ref)) < 3e-3 * np.max(np.abs(ref))


def test_autoprep_rejects_pure_noise(tmp_path):
    raw = str(tmp_path / "noise.fits")
    raw_cube(raw, signal=False)
    with pytest.raises(Reject):
        autoprep(raw, str(tmp_path / "w.fits"), quiet=True)


def test_autoprep_keeps_a_bright_source_from_being_blanked(tmp_path):
    raw = str(tmp_path / "raw.fits")
    out = str(tmp_path / "work.fits")
    raw_cube(raw, nv=24)
    p = autoprep(raw, out, quiet=True)
    got = fits.getdata(out)
    assert np.isfinite(got).all()
    assert p["m0_snr"] > 20


def test_unique_colour_decode_equals_full_decode():
    rng = np.random.default_rng(0)
    img01 = np.clip(rng.gamma(1.2, 0.2, (64, 64)), 0, 1)
    for cmap in ("gray", "inferno"):
        rgb = colormap(img01, cmap)
        assert np.array_equal(invert_colormap(rgb, cmap, unique=True), invert_colormap(rgb, cmap, unique=False))
        noisy = grain(rgb, 0.03)
        assert np.array_equal(invert_colormap(noisy, cmap, unique=True), invert_colormap(noisy, cmap, unique=False))


def test_orbit_reuse_equals_plain_render():
    rng = np.random.default_rng(1)
    T = rng.normal(0, 1, (12, 20, 20))
    for theta, aspect in ((0.0, 2.0), (30.0, 2.0), (10.0, 3.0)):
        a = render(T, 0.5, theta_deg=theta, aspect=aspect)
        b = render(T, 0.5, theta_deg=theta, aspect=aspect, reuse=True)
        assert np.array_equal(a, b)


def working_cube(path, source, n=120, nv=40, seed=5):
    from scipy import ndimage

    from cinecube.synth import write_fits

    rng = np.random.default_rng(seed)
    T = ndimage.gaussian_filter(rng.normal(0, 1, (nv, n, n)), (0, 1.2, 1.2))
    T /= T.std()
    y, x = np.mgrid[0:n, 0:n]
    r = np.hypot(x - n / 2, y - n / 2) / (n / 2)
    if source:
        blob = np.exp(-((r / 0.35) ** 2))
        for i in range(nv // 2 - 6, nv // 2 + 6):
            T[i] += 6.0 * blob
    else:
        T *= 1.0 + 6.0 * np.clip(r - 0.7, 0, None) / 0.3
    T[:, r > 1.0] = np.nan
    v = np.arange(nv) * 0.5
    write_fits(T.astype(np.float32), v, path, 0.5)


def test_edge_noise_field_is_not_accepted(tmp_path):
    from cinecube.autoprep import qa_metrics

    p = str(tmp_path / "rim.fits")
    working_cube(p, source=False)
    q = qa_metrics(p)
    assert q["edge_excess"] > 1.4 and "edge_dominated" in q["flags"] and not q["accepted"]


def test_centred_source_is_not_called_edge_noise(tmp_path):
    from cinecube.autoprep import qa_metrics

    p = str(tmp_path / "src.fits")
    working_cube(p, source=True)
    q = qa_metrics(p)
    assert q["edge_excess"] < 1.0 and "edge_dominated" not in q["flags"] and q["accepted"]
