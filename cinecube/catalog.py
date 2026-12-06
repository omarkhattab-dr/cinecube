import argparse
import csv
import json
import os
import random
import re
import subprocess

from .fetch import UA

FIELDS = [
    "id",
    "name",
    "group",
    "object_type",
    "tracer",
    "line",
    "survey",
    "telescope",
    "role",
    "url",
    "size_mb",
    "beam_arcsec",
    "unit",
    "center_ra",
    "center_dec",
    "fov_arcmin",
    "license",
    "citation",
    "source",
    "notes",
]

GROUPS = {
    "spiral_hi": "spiral galaxy, atomic gas",
    "dwarf_hi": "dwarf galaxy, atomic gas",
    "spiral_co": "spiral galaxy, molecular gas",
    "disk": "planet forming disk",
    "protostar": "protostar and outflow",
    "cloud": "molecular cloud region",
    "synthetic": "simulated disk (control)",
}

THINGS_DWARF = {
    "DDO53",
    "DDO154",
    "HO_I",
    "HO_II",
    "IC_2574",
    "M81_DWA",
    "M81_DWB",
    "NGC_1569",
    "NGC_2366",
    "NGC_3077",
    "NGC_4214",
    "NGC_4449",
}
THINGS_IN_LITTLE = {
    "DDO53": "ddo53",
    "DDO154": "ddo154",
    "HO_I": "ddo63",
    "HO_II": "ddo50",
    "M81_DWA": "m81dwa",
    "NGC_1569": "ngc1569",
    "NGC_2366": "ngc2366",
    "NGC_4214": "ngc4214",
}
HALOGAS_IN_THINGS = {"NGC2403": "NGC_2403", "NGC3198": "NGC_3198", "NGC0925": "NGC_925", "NGC5055": "NGC_5055"}
DSHARP = [
    "HTLup",
    "GWLup",
    "IMLup",
    "RULup",
    "Sz114",
    "Sz129",
    "MYLup",
    "HD142666",
    "HD143006",
    "AS205",
    "SR4",
    "Elias20",
    "DoAr25",
    "Elias24",
    "Elias27",
    "DoAr33",
    "WSB52",
    "WaOph6",
    "AS209",
    "HD163296",
]
REGIONS = [
    ("perseus", "L1448", 51.38, 30.72, 40),
    ("perseus", "L1455", 51.92, 30.23, 40),
    ("perseus", "NGC 1333", 52.25, 31.30, 50),
    ("perseus", "B1", 53.31, 31.12, 50),
    ("perseus", "B1-E", 54.00, 31.20, 40),
    ("perseus", "IC 348", 56.08, 32.08, 50),
    ("perseus", "B5", 56.90, 32.88, 40),
    ("ophiuchus", "L1688", 246.75, -24.50, 60),
    ("ophiuchus", "L1689", 248.04, -24.58, 50),
    ("ophiuchus", "L1709", 247.90, -23.90, 50),
]
DV = "https://dataverse.harvard.edu"
VAULT = "https://cadc-west-01.canfar.net/vault"


def curl(url, timeout=90):
    return subprocess.run(
        ["curl", "-s", "-L", "--max-time", str(timeout), "-A", UA, url], capture_output=True
    ).stdout.decode("utf8", "ignore")


def cached(cache, name, fn):
    p = os.path.join(cache, name)
    if os.path.exists(p):
        return json.load(open(p))
    out = fn()
    os.makedirs(cache, exist_ok=True)
    json.dump(out, open(p, "w"))
    return out


def dataverse_files(doi):
    r = json.loads(curl("%s/api/datasets/:persistentId/?persistentId=%s" % (DV, doi)))
    return [
        [f["dataFile"]["filename"], f["dataFile"]["filesize"], f["dataFile"]["id"]]
        for f in r["data"]["latestVersion"]["files"]
    ]


def slug(s):
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def row(**kw):
    r = {k: "" for k in FIELDS}
    r.update(kw)
    r["role"] = r["role"] or "primary"
    r["object_type"] = GROUPS[r["group"]]
    return r


def things(cache):
    def get():
        h = curl("https://www2.mpia-hd.mpg.de/THINGS/Data.html")
        out = []
        for link in sorted(set(re.findall(r'href="(Data_files/[A-Z0-9_]+_NA_CUBE_THINGS\.FITS)"', h))):
            out.append(link)
        return out

    rows = []
    for link in cached(cache, "things.json", get):
        key = re.sub(r"_NA_CUBE_THINGS\.FITS$", "", link.split("/")[-1])
        dwarf = key in THINGS_DWARF
        rep = key in THINGS_IN_LITTLE
        rows.append(
            row(
                id="things_" + slug(key),
                name=re.sub(
                    r"^(DDO)(\d)",
                    r"\1 \2",
                    key.replace("_", " ").replace("HO ", "Holmberg ").replace("DWA", "dwA").replace("DWB", "dwB"),
                ),
                group="dwarf_hi" if dwarf else "spiral_hi",
                tracer="HI",
                line="HI",
                survey="THINGS",
                telescope="VLA",
                role="repeat" if rep else "primary",
                url="https://www2.mpia-hd.mpg.de/THINGS/" + link,
                license="public, cite the survey",
                citation="Walter et al. 2008, AJ 136, 2563",
                source="mpia.de/THINGS",
                notes=("same galaxy as little_%s" % THINGS_IN_LITTLE[key]) if rep else "natural weighted cube",
            )
        )
    return rows


def little_things(cache):
    def get():
        idx = curl("https://science.nrao.edu/science/surveys/littlethings/data")
        out = {}
        for p in sorted(
            set(re.findall(r'href="(https://science.nrao.edu/science/surveys/littlethings/data/[a-z0-9]+\.html)"', idx))
        ):
            h = curl(p)
            m = re.search(r'href="https?://things\.cv\.nrao\.edu/littlethings/([^"/]+)/HI/?"', h)
            if not m:
                continue
            d = m.group(1)
            ls = curl("https://bulk.cv.nrao.edu/littlethings/%s/HI/" % d)
            f = re.findall(r'href="([^"]+_NA_(?:ICL001\.FITS|cube\.fits))".*?(\d+(?:\.\d+)?)([MG])', ls, flags=re.S)
            if f:
                out[d] = dict(file=f[0][0], size_mb=float(f[0][1]) * (1000 if f[0][2] == "G" else 1))
        return out

    names = {
        "cvnidwa": "CVnIdwA",
        "f564v3": "F564-V3",
        "sagdig": "SagDIG",
        "wlm": "WLM",
        "lgs3": "LGS 3",
        "m81dwa": "M81 dwA",
        "viizw403": "VII Zw 403",
        "mrk178": "Mrk 178",
        "haro29": "Haro 29",
        "haro36": "Haro 36",
        "ic10": "IC 10",
        "ic1613": "IC 1613",
    }
    rows = []
    for d, v in sorted(cached(cache, "little_things.json", get).items()):
        nm = names.get(d) or re.sub(r"^([a-z]+)(\d+)$", lambda m: "%s %s" % (m.group(1).upper(), m.group(2)), d)
        rows.append(
            row(
                id="little_" + slug(d),
                name=nm,
                group="dwarf_hi",
                tracer="HI",
                line="HI",
                survey="LITTLE THINGS",
                telescope="VLA",
                url="https://bulk.cv.nrao.edu/littlethings/%s/HI/%s" % (d, v["file"]),
                size_mb=round(v["size_mb"]),
                license="public, cite the survey",
                citation="Hunter et al. 2012, AJ 144, 134",
                source="science.nrao.edu/science/surveys/littlethings",
                notes="natural weighted cube",
            )
        )
    return rows


def halogas(cache):
    def get():
        r = json.loads(curl("https://zenodo.org/api/records/3715549"))
        return [[f["key"], f["size"]] for f in r["files"]]

    rows = []
    for key, size in cached(cache, "halogas.json", get):
        if not key.endswith("-LR-cube.fits"):
            continue
        g = key.split("-")[0]
        rep = g in HALOGAS_IN_THINGS
        nm = re.sub(r"^([A-Z]+)0*(\d+)$", r"\1 \2", g)
        rows.append(
            row(
                id="halogas_" + slug(g),
                name=nm,
                group="spiral_hi",
                tracer="HI",
                line="HI",
                survey="HALOGAS",
                telescope="WSRT",
                role="repeat" if rep else "primary",
                url="https://zenodo.org/api/records/3715549/files/%s/content" % key,
                size_mb=round(size / 1e6),
                license="CC BY 4.0",
                citation="Heald et al. 2011, A&A 526, A118",
                source="zenodo.org/records/3715549",
                notes=("same galaxy as things_%s" % slug(HALOGAS_IN_THINGS[g])) if rep else "low resolution cube",
            )
        )
    return rows


def phangs(cache):
    def get():
        h = curl("%s/nodes/phangs/RELEASES/PHANGS-ALMA/by_product/cubes/nativeres?limit=3000&detail=max" % VAULT, 180)
        out = []
        for name, body in re.findall(
            r'<vos:node[^>]*uri="vos://[^"]*?/nativeres/([^"]+)"(.*?)</vos:node>', h, flags=re.S
        ):
            m = re.search(r'core#length"[^>]*>(\d+)<', body)
            out.append([name, int(m.group(1)) if m else 0])
        return out

    files = dict(cached(cache, "phangs.json", get))
    gal = sorted(set(n.split("_")[0] for n in files))
    rows = []
    for g in gal:
        full = "%s_12m+7m+tp_co21.fits" % g
        f = full if full in files else "%s_7m+tp_co21.fits" % g
        if f not in files:
            continue
        nm = re.sub(r"^([a-z]+)0*(\d+)$", lambda m: "%s %s" % (m.group(1).upper(), m.group(2)), g)
        rows.append(
            row(
                id="phangs_" + slug(g),
                name=nm,
                group="spiral_co",
                tracer="CO",
                line="12CO21",
                survey="PHANGS-ALMA",
                telescope="ALMA",
                url="%s/files/phangs/RELEASES/PHANGS-ALMA/by_product/cubes/nativeres/%s" % (VAULT, f),
                size_mb=round(files[f] / 1e6),
                license="public release v4, cite the survey",
                citation="Leroy et al. 2021, ApJS 257, 43",
                source="canfar.net phangs/RELEASES/PHANGS-ALMA",
                notes="12m+7m+tp" if f == full else "7m+tp only, lower resolution",
            )
        )
    return rows


def exoalma(cache):
    rows = []
    for name, size, fid in cached(cache, "exoalma.json", lambda: dataverse_files("doi:10.7910/DVN/CFHWNH")):
        m = re.match(r"(.+)_12CO_fiducial\.image\.fits$", name)
        if not m:
            continue
        rows.append(
            row(
                id="exoalma_" + slug(m.group(1)),
                name=m.group(1).replace("_", " "),
                group="disk",
                tracer="CO",
                line="12CO32",
                survey="exoALMA",
                telescope="ALMA",
                url="%s/api/access/datafile/%d" % (DV, fid),
                size_mb=round(size / 1e6),
                license="CC0 1.0",
                citation="Teague et al. 2025, ApJL 984, L6",
                source="doi:10.7910/DVN/CFHWNH",
                notes="fiducial 12CO image",
            )
        )
    return rows


def dsharp(cache):
    rows = []
    for n in DSHARP:
        rep = n == "HD143006"
        nm = re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[A-Z])(?=\d)", " ", n)
        rows.append(
            row(
                id="dsharp_" + slug(n),
                name=nm,
                group="disk",
                tracer="CO",
                line="12CO21",
                survey="DSHARP",
                telescope="ALMA",
                role="repeat" if rep else "primary",
                url="https://almascience.eso.org/almadata/lp/DSHARP/images/%s_CO.fits" % n,
                license="public, cite the survey",
                citation="Andrews et al. 2018, ApJL 869, L41",
                source="almascience.eso.org/almadata/lp/DSHARP",
                notes="same disk as exoalma_hd143006" if rep else "",
            )
        )
    return rows


def vandam(cache, n=120, seed=701):
    files = cached(cache, "vandam.json", lambda: dataverse_files("doi:10.7910/DVN/CWTUCI"))
    files = sorted(f for f in files if f[0].endswith("_12CO_image_taper500k.pbcor.fits"))
    rng = random.Random(seed)
    pick = sorted(rng.sample(range(len(files)), min(n, len(files))))
    rows = []
    for order, i in enumerate(rng.sample(pick, len(pick))):
        name, size, fid = files[i]
        src = name.split("_12CO")[0]
        rows.append(
            row(
                id="vandam_" + slug(src),
                name=src,
                group="protostar",
                tracer="CO",
                line="12CO32",
                survey="VANDAM Orion",
                telescope="ALMA",
                url="%s/api/access/datafile/%d" % (DV, fid),
                size_mb=round(size / 1e6),
                license="CC0 1.0",
                citation="Tobin et al. 2020, ApJ 890, 130",
                source="doi:10.7910/DVN/CWTUCI",
                notes="random draw %d of %d from the 330 cubes, seed %d" % (order + 1, len(pick), seed),
            )
        )
    return rows


def masses(cache):
    def listing():
        out, start = [], 0
        while True:
            d = json.loads(curl("%s/api/search?q=*&subtree=MASSES&type=dataset&per_page=100&start=%d" % (DV, start)))[
                "data"
            ]
            out += [[it["name"], it["global_id"]] for it in d["items"]]
            start += len(d["items"])
            if not d["items"] or start >= d["total_count"]:
                return out

    rows = []
    for title, doi in sorted(cached(cache, "masses_sets.json", listing)):
        if "image data" not in title:
            continue
        files = cached(cache, "masses_%s.json" % slug(doi.split("/")[-1]), lambda d=doi: dataverse_files(d))
        cube = [f for f in files if f[0].endswith(".12CO21.cube.fits")]
        if not cube:
            continue
        name = title.split(", image data")[0].strip()
        fname, size, fid = cube[0]
        rows.append(
            row(
                id="masses_" + slug(name),
                name=name,
                group="protostar",
                tracer="CO",
                line="12CO21",
                survey="MASSES",
                telescope="SMA",
                url="%s/api/access/datafile/%d" % (DV, fid),
                size_mb=round(size / 1e6),
                license="CC0 1.0",
                citation="Stephens et al. 2018, ApJS 237, 22",
                source=doi,
                notes="subcompact data release, cube without the primary beam correction",
            )
        )
    return rows


def clouds(cache):
    rows = []
    per = cached(cache, "complete_perseus13.json", lambda: dataverse_files("doi:10.7910/DVN/ENSIH5"))
    oph = cached(cache, "complete_oph13.json", lambda: dataverse_files("doi:10.7910/DVN/T967TF"))
    cube = {
        "perseus": [f for f in per if f[0].endswith("xyv.fits.gz")],
        "ophiuchus": [f for f in oph if f[0].endswith("xyv.fits.gz")],
    }
    doi = {"perseus": "doi:10.7910/DVN/ENSIH5", "ophiuchus": "doi:10.7910/DVN/T967TF"}
    for cloud, name, ra, dec, fov in REGIONS:
        if not cube[cloud]:
            continue
        f = cube[cloud][0]
        rows.append(
            row(
                id="complete_" + slug(name),
                name=name,
                group="cloud",
                tracer="13CO",
                line="13CO10",
                survey="COMPLETE",
                telescope="FCRAO 14 m",
                url="%s/api/access/datafile/%d" % (DV, f[2]),
                size_mb=round(f[1] / 1e6),
                beam_arcsec=46,
                unit="K",
                center_ra=ra,
                center_dec=dec,
                fov_arcmin=fov,
                license="CC0 1.0",
                citation="Ridge et al. 2006, AJ 131, 2921",
                source=doi[cloud],
                notes="field cut from the %s map, %s" % (cloud, f[0]),
            )
        )
    for tag, name, d in (
        ("b18", "B18", "doi:10.7910/DVN/LN8YFU"),
        ("oriona", "Orion A North", "doi:10.7910/DVN/ZOEGAY"),
        ("ngc1333", "NGC 1333", "doi:10.7910/DVN/IP1ZZL"),
        ("l1688", "L1688", "doi:10.7910/DVN/MTZA3N"),
    ):
        fs = [
            f
            for f in cached(cache, "gas_%s.json" % tag, lambda d=d: dataverse_files(d))
            if "NH3_11" in f[0] and f[0].endswith("_trim.fits") and "mom0" not in f[0] and "rms" not in f[0]
        ]
        if not fs:
            continue
        rep = tag in ("ngc1333", "l1688")
        rows.append(
            row(
                id="gas_" + tag,
                name=name,
                group="cloud",
                tracer="NH3",
                line="NH3_11",
                survey="GAS",
                telescope="GBT 100 m",
                role="repeat" if rep else "primary",
                url="%s/api/access/datafile/%d" % (DV, fs[0][2]),
                size_mb=round(fs[0][1] / 1e6),
                beam_arcsec=32,
                license="CC0 1.0",
                citation="Friesen, Pineda et al. 2017, ApJ 843, 63",
                source=d,
                notes=("same region as complete_%s, dense gas tracer" % tag) if rep else fs[0][0],
            )
        )
    return rows


def synthetic(cache):
    return [
        row(
            id="synth_disk_inc%d" % i,
            name="synthetic disk, inclination %d" % i,
            group="synthetic",
            tracer="model",
            line="",
            survey="cinecube.synth",
            telescope="none",
            role="control",
            url="local:data/synthetic_disk%s.fits" % ("" if i == 45 else "_inc%d" % i),
            license="MIT",
            citation="this work",
            source="make disk",
            notes="true 3D shape known",
        )
        for i in (30, 45, 60)
    ]


BUILDERS = [things, little_things, halogas, phangs, exoalma, dsharp, vandam, masses, clouds, synthetic]


def interleave(rows):
    by = {}
    for r in rows:
        by.setdefault(r["group"], []).append(r)
    out = []
    while any(by.values()):
        for g in list(GROUPS):
            if by.get(g):
                out.append(by[g].pop(0))
    return out


def build(out="catalog/objects.csv", cache="catalog/cache"):
    rows = []
    for b in BUILDERS:
        try:
            got = b(cache)
        except Exception as e:
            print("catalog: %s failed: %s" % (b.__name__, e))
            got = []
        print("%-14s %d" % (b.__name__, len(got)))
        rows += got
    rows = [r for r in rows if r["role"] != "repeat"] + [r for r in rows if r["role"] == "repeat"]
    prim = interleave([r for r in rows if r["role"] != "repeat"])
    rows = prim + [r for r in rows if r["role"] == "repeat"]
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print("wrote %s: %d cubes, %d primary" % (out, len(rows), sum(r["role"] != "repeat" for r in rows)))
    return rows


def load(path="catalog/objects.csv"):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the object catalog from the survey listings.")
    ap.add_argument("--out", default="catalog/objects.csv")
    ap.add_argument("--cache", default="catalog/cache")
    a = ap.parse_args(argv)
    build(a.out, a.cache)


if __name__ == "__main__":
    main()
