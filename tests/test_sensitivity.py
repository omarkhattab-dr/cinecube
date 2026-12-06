import csv
import os

HERE = os.path.dirname(os.path.abspath(__file__))
TABLES = os.path.join(os.path.dirname(HERE), "results", "frozen", "v2", "tables")


def test_baseline_rows_equal_the_frozen_defaults():
    objects = {r["id"]: r for r in csv.DictReader(open(os.path.join(TABLES, "objects.csv")))}
    rows = [
        r
        for r in csv.DictReader(open(os.path.join(TABLES, "sensitivity_scores.csv")))
        if r["score"] == "spearman" and abs(float(r["jnd"]) - 2.9) < 1e-9
    ]
    assert len(rows) == 260
    for r in rows:
        o = objects[r["id"]]
        assert float(r["ref"]) == float(o["ceiling"]) and float(r["blur"]) == float(o["beam_blur"])
        for k in r:
            if k.startswith("d_"):
                assert float(r[k]) == float(o[k])
    blur = [
        r
        for r in csv.DictReader(open(os.path.join(TABLES, "sensitivity_blur.csv")))
        if abs(float(r["width"]) - 2.0) < 1e-9
    ]
    assert len(blur) == 260 and all(float(r["rho_blur"]) == float(objects[r["id"]]["beam_blur"]) for r in blur)


def test_default_settings_are_on_the_grid():
    from cinecube.sensitivity import default_params

    cwd = os.getcwd()
    os.chdir(os.path.dirname(HERE))
    try:
        d = default_params()
    finally:
        os.chdir(cwd)
    assert (
        d["grade_nonmonotone"] == {"mix": 0.75}
        and d["orbit"] == {"theta": 30, "aspect": 1}
        and d["absorb"] == {"tau": 0.35}
    )
