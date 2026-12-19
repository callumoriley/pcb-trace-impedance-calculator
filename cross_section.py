"""PCB dimensions and the square-pixel material map shared by Tk and ATLC."""

from dataclasses import dataclass
from math import isfinite, sqrt

from PIL import Image

TYPES = {
    "microstrip": "Microstrip",
    "stripline": "Stripline",
    "differential_pair": "Differential pair",
    "coplanar_differential": "Coplanar differential",
    "coplanar_waveguide": "Coplanar waveguide",
}

LABELS = {
    "width": "Trace width",
    "thickness": "Copper thickness",
    "spacing": "Trace spacing",
    "ground_gap": "Ground gap",
    "ground_width": "Ground width",
    "substrate_h": "Substrate height",
    "top_dielectric": "Top dielectric",
    "dielectric_er": "Substrate εr",
    "mask_thickness": "Solder mask",
    "mask_er": "Mask εr",
}

# Exact RGB values are part of ATLC's input format.
COLORS = {
    "air": "#FFFFFF",
    "ground": "#00FF00",
    "signal": "#FF0000",
    "negative": "#0000FF",
    "substrate": "#C8A870",
    "mask": "#1B4332",
}
MM_PER_MIL = 0.0254


def defaults(kind: str) -> dict[str, float]:
    """Return a fresh set of applicable dimensions in mm and relative permittivities."""
    if kind not in TYPES:
        raise ValueError(f"Unknown trace type: {kind}")
    pair = "differential" in kind
    values = {"width": 0.4 if pair else 0.5, "thickness": 0.035}
    if pair:
        values["spacing"] = 0.3
    if kind.startswith("coplanar"):
        values.update(ground_gap=0.2, ground_width=1.0 if pair else 1.5)
    values["substrate_h"] = 1.6
    if kind == "stripline":
        values["top_dielectric"] = 0.8
    values["dielectric_er"] = 4.4
    if kind in ("microstrip", "differential_pair"):
        values.update(mask_thickness=0.025, mask_er=3.5)
    return values


def validate(kind: str, values: dict) -> dict[str, float]:
    dims = {}
    for key in defaults(kind):
        if key == "mask_er" and dims["mask_thickness"] == 0:
            continue
        try:
            value = float(values[key])
        except (ValueError, TypeError, KeyError, OverflowError):
            raise ValueError(f"Enter a number for {LABELS[key].lower()}.") from None
        if not isfinite(value):
            raise ValueError(f"{LABELS[key]} must be finite.")
        if key.endswith("_er"):
            if value < 1:
                raise ValueError(f"{LABELS[key]} must be at least 1.")
        elif key == "mask_thickness":
            if value < 0:
                raise ValueError("Solder mask thickness cannot be negative.")
        elif value <= 0:
            raise ValueError(f"{LABELS[key]} must be positive.")
        dims[key] = value
    if dims.get("top_dielectric", 0) >= dims["substrate_h"]:
        raise ValueError("Top dielectric must be less than substrate height.")
    return dims


@dataclass(frozen=True)
class Region:
    material: str
    # Pillow box, origin at the top left, right and bottom edges excluded.
    box: tuple[int, int, int, int]


@dataclass(frozen=True)
class CrossSection:
    width: int
    height: int
    pixels_per_mm: float
    regions: tuple[Region, ...]
    substrate_er: float
    mask_er: float | None

    @property
    def differential(self):
        return any(r.material == "negative" for r in self.regions)

    @property
    def layer_pixels(self) -> dict[str, int]:
        """Thickness of the copper and any mask on the flat board surface."""
        layers = {}
        for region in self.regions:
            _, y0, _, y1 = region.box
            if region.material == "signal":
                layers["Copper"] = y1 - y0
            elif region.material == "mask" and region.box[0] == 0:
                layers["Mask"] = y1 - y0
        return layers

    def image(self) -> Image.Image:
        image = Image.new("RGB", (self.width, self.height), COLORS["air"])
        for region in self.regions:
            image.paste(COLORS[region.material], region.box)
        return image

    def save_bmp(self, filename):
        dpi = self.pixels_per_mm * 25.4
        self.image().save(filename, format="BMP", dpi=(dpi, dpi))


def build_section(kind: str, values: dict, *, fine: bool = False) -> CrossSection:
    """Quantize lengths once so symmetric features stay identical on both sides."""
    d = validate(kind, values)
    strip = kind == "stripline"
    h, t = d["substrate_h"], d["thickness"]
    mask = d.get("mask_thickness", 0)
    span = 2 * d["width"] + d["spacing"] if "spacing" in d else d["width"]
    if "ground_gap" in d:
        margin = d["ground_gap"] + d["ground_width"]
    else:
        margin = (2 if strip else 3) * h + mask

    # Target a bounded amount of solver work. Fine halves the grid pitch.
    area = (span + 2 * margin) * ((h if strip else 4 * h + mask) + 2 * t)
    if not isfinite(area) or area <= 0:
        raise ValueError("Dimensions are outside the supported range.")
    scale = sqrt(110_000 / area) * (2 if fine else 1)
    if not 0.001 <= scale <= 1_000_000:
        raise ValueError("Dimensions are outside the supported range.")

    def pixels(length, minimum=1):
        if length * scale > 10000:
            raise ValueError("The cross-section is too long and thin for this grid.")
        size = int(length * scale + 0.5)
        if size < minimum:
            hint = "Increase the smallest dimension." if fine else "Try the fine grid."
            raise ValueError(f"A feature is too small for this grid. {hint}")
        return size

    w = pixels(d["width"], 2)
    copper = pixels(t)
    gap = pixels(d["spacing"], 2) if "spacing" in d else 0
    span = 2 * w + gap if gap else w
    m = pixels(mask) if mask else 0
    if "ground_gap" in d:
        ground = pixels(d["ground_width"])
        side = ground + pixels(d["ground_gap"], 2)
    else:
        side = pixels(margin)
    width = span + 2 * side

    if strip:
        top = copper + pixels(d["top_dielectric"], 2)
        bottom = top + copper + pixels(h - d["top_dielectric"], 2)
        regions = [
            Region("ground", (0, 0, width, copper)),
            Region("substrate", (0, copper, width, bottom)),
        ]
    else:
        # ATLC 4.6.1 can give spurious fields at an open top edge. Terminate
        # the air region with a remote reference, three substrate heights away.
        top = 1 + pixels(3 * h) + m
        surface = top + copper
        bottom = surface + pixels(h, 2)
        regions = [
            Region("ground", (0, 0, width, 1)),
            Region("substrate", (0, surface, width, bottom)),
        ]
        if "ground_gap" in d:
            regions.extend(
                [
                    Region("ground", (0, top, ground, surface)),
                    Region("ground", (width - ground, top, width, surface)),
                ]
            )
        if m:
            regions.append(Region("mask", (0, surface - m, width, surface)))

    regions.append(Region("ground", (0, bottom, width, bottom + copper)))
    traces = [("signal", side)]
    if gap:
        traces.append(("negative", side + w + gap))
    # Paint all the mask before either trace, including when the coatings meet.
    if m:
        for _, x in traces:
            regions.append(Region("mask", (x - m, top - m, x + w + m, top + copper)))
    for material, x in traces:
        regions.append(Region(material, (x, top, x + w, top + copper)))

    return CrossSection(
        width,
        bottom + copper,
        scale,
        tuple(regions),
        d["dielectric_er"],
        d["mask_er"] if m else None,
    )
