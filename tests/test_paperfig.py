import os

import pytest

from cinecube import paperfig

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
DISK = os.path.join(REPO, "data", "synthetic_disk.fits")
TABLES = os.path.join(REPO, "results", "frozen", "v2", "tables")


@pytest.mark.skipif(not os.path.exists(DISK), reason="make disk first")
def test_pipeline_figure(tmp_path):
    out = str(tmp_path / "fig_pipeline.pdf")
    r = paperfig.pipeline(DISK, out)
    assert os.path.getsize(out) > 10000
    assert r["levels"] == 26 and r["shown"] == 1.0
    assert r["reference"] > r["blur"] > 0
    assert set(r["scores"]) == {"0.1", "0.25", "0.35", "0.5", "1.0", "1.5", "2.0"}


def test_figures_from_frozen_tables(tmp_path):
    cwd = os.getcwd()
    os.chdir(REPO)
    try:
        v = paperfig.verdicts(TABLES, str(tmp_path / "v.pdf"))
        lim = paperfig.limits(TABLES, str(tmp_path / "l.pdf"))
        e = paperfig.explain(TABLES, str(tmp_path / "e.pdf"))
    finally:
        os.chdir(cwd)
    assert v["n"] == 232 and v["order"][0] == "colormap" and v["order"][-1] == "orbit"
    assert abs(v["share"]["orbit"][2] - 1.0) < 1e-12 and round(100 * v["share"]["mip"][2]) == 89
    assert (
        round(lim["orbit_aspect1"][4]) == 77
        and round(lim["orbit_aspect2"][4]) == 29
        and round(lim["absorb"][1.0]) == 61
    )
    assert e["same"] == [13, 14, 14, 15, 15, 15, 16, 17] and e["other"] == [4, 4, 4, 5, 6, 6, 6]
    for f in ("v.pdf", "l.pdf", "e.pdf"):
        assert os.path.getsize(str(tmp_path / f)) > 5000


WORK = os.environ.get("CINECUBE_WORK", os.path.join(REPO, "results", "v2", "work"))


@pytest.mark.skipif(not os.path.exists(os.path.join(WORK, "phangs_ngc0628.fits")), reason="needs the working cubes")
def test_teaser(tmp_path):
    cwd = os.getcwd()
    os.chdir(REPO)
    try:
        r = paperfig.teaser(TABLES, WORK, str(tmp_path / "t.pdf"))
    finally:
        os.chdir(cwd)
    assert os.path.getsize(str(tmp_path / "t.pdf")) > 50000 and 1.5 < r["height"] < 2.5
