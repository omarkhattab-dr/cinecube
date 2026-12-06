import os

import matplotlib

BANDS = ["preserving", "conditional", "distorting"]
BAND_COLOR = {"preserving": "#2b6f9e", "conditional": "#f0b23e", "distorting": "#b5364a"}
INK, MUTED, RULE = "#1b1f2a", "#6b7280", "#d9dce1"
TYPES = [
    ("spiral_hi", "Spirals, H I"),
    ("dwarf_hi", "Dwarfs, H I"),
    ("spiral_co", "Spirals, CO"),
    ("disk", "Disks"),
    ("protostar", "Protostars"),
    ("cloud", "Clouds"),
    ("synthetic", "Simulated"),
]
TYPE_COLOR = {
    "spiral_hi": "#0072B2",
    "dwarf_hi": "#56B4E9",
    "spiral_co": "#CC79A7",
    "disk": "#E69F00",
    "protostar": "#D55E00",
    "cloud": "#009E73",
    "synthetic": "#7f7f7f",
}
TYPE_MARKER = {
    "spiral_hi": "o",
    "dwarf_hi": "s",
    "spiral_co": "D",
    "disk": "^",
    "protostar": "v",
    "cloud": "P",
    "synthetic": "X",
}
OP_NAME = {
    "clip": "Clip at zero",
    "log": "Log stretch",
    "asinh": "Asinh stretch",
    "threshold": "Noise threshold",
    "absorb": "Absorption",
    "mip": "Maximum intensity",
    "colormap": "Colormap",
    "grade_teal_orange": "Teal-orange grade",
    "grade_nonmonotone": "Non-monotone grade",
    "orbit": "Orbit",
    "dof": "Depth of field",
    "shading": "Lambert shading",
    "bloom": "Bloom",
    "vignette": "Vignette",
    "grain": "Film grain",
    "spectral_bin": "Spectral binning",
    "sky_resample": "Sky resampling",
}
NO_METADATA = {
    ".pdf": {"Creator": None, "Producer": None, "CreationDate": None},
    ".png": {"Software": None},
}


def style(base=7.0):
    small = base * 0.9
    matplotlib.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Liberation Sans", "Arial", "Helvetica", "DejaVu Sans"],
            "font.size": base,
            "mathtext.fontset": "custom",
            "mathtext.rm": "sans",
            "mathtext.it": "sans:italic",
            "mathtext.bf": "sans:bold",
            "mathtext.cal": "sans:italic",
            "axes.linewidth": 0.6,
            "pdf.fonttype": 42,
            "xtick.major.width": 0.5,
            "ytick.major.width": 0.5,
            "xtick.major.size": 2,
            "ytick.major.size": 2,
            "xtick.major.pad": 2,
            "ytick.major.pad": 2,
            "axes.labelsize": base,
            "xtick.labelsize": small,
            "ytick.labelsize": small,
            "legend.fontsize": small,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.labelpad": 2,
            "hatch.linewidth": 0.4,
        }
    )


def save_figure(fig, path, **kwargs):
    extension = os.path.splitext(str(path))[1].lower()
    if extension in NO_METADATA:
        kwargs.setdefault("metadata", NO_METADATA[extension])
    if extension == ".png":
        kwargs.setdefault("dpi", 300)
    fig.savefig(path, **kwargs)
