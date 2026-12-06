import argparse
import csv
import json
import os

KEYS = ("data_recovered", "structure_kept", "flux_visible")


def compare(root_a, root_b, tables):
    ids = [
        r["id"]
        for r in csv.DictReader(open(os.path.join(tables, "objects.csv")))
        if r["scored"] == "True" and r["accepted"] == "True"
    ]
    n = same = verdicts = differ = 0
    worst = 0.0
    for oid in ids:
        a = json.load(open(os.path.join(root_a, "objects", oid, "scorecard.json")))
        b = json.load(open(os.path.join(root_b, "objects", oid, "scorecard.json")))
        for ra, rb in zip(a["rows"], b["rows"]):
            for k in KEYS:
                n += 1
                same += ra[k] == rb[k]
                worst = max(worst, abs(ra[k] - rb[k]))
            verdicts += 1
            differ += ra["band"] != rb["band"]
    return dict(
        cubes=len(ids),
        scores_compared=n,
        scores_identical=same,
        max_abs_difference=worst,
        verdicts_compared=verdicts,
        verdicts_different=differ,
        scores="data recovered, structure kept and flux visible of the 98 frames of every cube that passes the quality check",
    )


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Compare the scorecards of two complete runs and write reproducibility.json."
    )
    ap.add_argument("root_a")
    ap.add_argument("root_b")
    ap.add_argument("--tables", default="results/frozen/v2/tables")
    ap.add_argument("--machines", nargs=2, default=["a", "b"])
    a = ap.parse_args(argv)
    r = compare(a.root_a, a.root_b, a.tables)
    r["machines"] = list(a.machines)
    json.dump(r, open(os.path.join(a.tables, "reproducibility.json"), "w"), indent=1)
    print(
        "%d cubes, %d scores, %d identical, largest difference %.1e, %d of %d verdicts differ"
        % (
            r["cubes"],
            r["scores_compared"],
            r["scores_identical"],
            r["max_abs_difference"],
            r["verdicts_different"],
            r["verdicts_compared"],
        )
    )


if __name__ == "__main__":
    main()
