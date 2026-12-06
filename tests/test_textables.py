import os

from cinecube import textables

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)


def test_tables_from_frozen(tmp_path):
    out = str(tmp_path / "tables")
    textables.main(
        [os.path.join(REPO, "results/frozen/v2/tables"), out, "--sweep", os.path.join(REPO, "sweeps/v2.yaml")]
    )
    data = open(os.path.join(out, "data.tex")).read()
    assert r"\textbf{Total} & \textbf{403} & \textbf{260} & \textbf{232}" in data
    assert r"\textbf{Protostars and outflows} & \textbf{181} & \textbf{64} & \textbf{61}" in data
    assert r"MASSES~\cite{stephens2018masses} & 61 & 58 & 55" in data
    assert data.count(r"\cite{") == 11 and data.count(r"\addlinespace") == 6
    ops = open(os.path.join(out, "operators.tex")).read()
    assert ops.count(r"\\") == 1 + 17
    assert r"0.25, 0.5, \textbf{0.75}, 1" in ops and r"\textbf{30}" in ops and r"\textbf{nearest}" in ops
    val = open(os.path.join(out, "validation.tex")).read()
    assert "-0.000" not in val and "277 & 275" in val and "27{,}146 & 0" in val and "13 to 17 of 17" in val
    sens = open(os.path.join(out, "sensitivity.tex")).read()
    assert r"Baseline & 232 & -- & 100 & 89 & 43 & 47 & 25 & 4 \\" in sens
    assert sens.count(r"\\") == 2 + 9
    for name in ("data", "operators", "validation", "sensitivity"):
        assert (
            open(os.path.join(out, name + ".tex")).read()
            == open(os.path.join(REPO, "paper/tables", name + ".tex")).read()
        )
