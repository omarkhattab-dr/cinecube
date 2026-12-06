PY ?= python3
V2 ?= results/v2
JOBS ?= 2
DEVICE ?= CPU

.PHONY: help test smoke disk sweep index envelope figures all vdb td-specs td-score td-twins clean
.PHONY: catalog v2 v2-acquire v2-sweep v2-gate v2-report v2-status sensitivity tables paper-figures docs-figures pdf

help:
	@echo "Pilot study on the cubes in data/ (minutes)"
	@echo "  make test           run the test suite"
	@echo "  make smoke          short sweep on the three observed cubes"
	@echo "  make all            synthetic disks, full pilot sweep, index, limits and figures"
	@echo "Catalog run (209 GB of downloads, about three hours on two cores)"
	@echo "  make v2             download and cut the cubes, score the frames, write tables and report"
	@echo "  make v2-gate        path tracer check in Blender Cycles (DEVICE=CPU or GPU)"
	@echo "  make v2-status      progress of a run"
	@echo "  make sensitivity    default frames under other constants and scores"
	@echo "Paper"
	@echo "  make tables         LaTeX tables from the frozen result tables"
	@echo "  make paper-figures  figures of the paper (needs the working cubes of a run)"
	@echo "  make pdf            build paper/main.pdf with latexmk"
	@echo "Second renderer"
	@echo "  make td-specs td-score td-twins   TouchDesigner sweep, see docs/touchdesigner.md"

test:
	$(PY) -m pytest -q tests

smoke:
	$(PY) -m cinecube.sweep sweeps/smoke.yaml

disk:
	$(PY) -m cinecube.synth --out data/synthetic_disk --inc 45
	$(PY) -m cinecube.synth --out data/synthetic_disk_inc30 --inc 30
	$(PY) -m cinecube.synth --out data/synthetic_disk_inc60 --inc 60

sweep: disk
	$(PY) -m cinecube.sweep sweeps/v1.yaml

index: disk
	mkdir -p results/v1
	$(PY) -m cinecube.index --disk data/synthetic_disk.fits --truth data/synthetic_disk_truth.npz --out results/v1/index_inc45.json
	$(PY) -m cinecube.index --disk data/synthetic_disk_inc30.fits --truth data/synthetic_disk_inc30_truth.npz --out results/v1/index_inc30.json
	$(PY) -m cinecube.index --disk data/synthetic_disk_inc60.fits --truth data/synthetic_disk_inc60_truth.npz --out results/v1/index_inc60.json
	$(PY) -m cinecube.index --path results/v1/index_inc45.json --frames 240 --out results/v1/safe_path_inc45.json

envelope:
	$(PY) -m cinecube.envelope results/v1

figures:
	$(PY) -m cinecube.figures results/v1 results/v1/figures

all: test sweep index envelope figures

vdb:
	$(PY) -m cinecube.houdini.export_vdb

td-specs: vdb
	$(PY) -m cinecube.td.sweep_td specs sweeps/td_v1.yaml

td-score:
	$(PY) -m cinecube.td.sweep_td score sweeps/td_v1.yaml

td-twins:
	$(PY) -m cinecube.td.sweep_td twins sweeps/td_v1.yaml

clean:
	rm -rf results/smoke results/v1

catalog:
	$(PY) -m cinecube.catalog

v2-acquire: disk
	$(PY) -m cinecube.pipeline acquire --root $(V2) --role primary control

v2-sweep:
	$(PY) -m cinecube.pipeline sweep --root $(V2) --jobs $(JOBS)

v2-gate:
	$(PY) -m cinecube.pipeline gate --root $(V2) --device $(DEVICE)

v2-report:
	$(PY) -m cinecube.report --root $(V2)

v2-status:
	$(PY) -m cinecube.pipeline status --root $(V2)

v2: v2-acquire v2-sweep v2-report

sensitivity:
	$(PY) -m cinecube.sensitivity --root $(V2) --tables results/frozen/v2/tables --jobs $(JOBS)

tables:
	$(PY) -m cinecube.textables results/frozen/v2/tables paper/tables

paper-figures:
	$(PY) -m cinecube.paperfig all --tables results/frozen/v2/tables --work $(V2)/work --out paper/figures

docs-figures:
	$(PY) -m cinecube.docfig --tables results/frozen/v2/tables --work $(V2)/work --out docs/figures

pdf:
	cd paper && latexmk -pdf -interaction=nonstopmode -halt-on-error main.tex
