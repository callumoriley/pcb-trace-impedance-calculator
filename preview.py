"""Annotated Tk preview. Decorations and display colors never enter the BMP."""

import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

from cross_section import CrossSection

NAVY = "#102538"
PALETTE = {
    "signal": "#ffad55",
    "negative": "#f58089",
    "ground": "#75bfff",
    "mask": "#50dc9b",
    "substrate": "#27645f",
}
MATERIALS = {
    "signal": "Signal",
    "negative": "Signal -",
    "ground": "Ground",
    "substrate": "Substrate",
    "mask": "Mask",
}


def type_icon(kind):
    """Small cross-section symbol for each geometry selector."""
    image = Image.new("RGBA", (56, 26))
    draw = ImageDraw.Draw(image)
    draw.rectangle((1, 9, 54, 21), "#b4d8d1")
    draw.rectangle((1, 22, 54, 24), "#487aa2")
    if kind == "stripline":
        draw.rectangle((1, 1, 54, 3), "#487aa2")
        draw.rectangle((1, 4, 54, 9), "#b4d8d1")
        draw.rectangle((20, 11, 35, 14), "#e27a22")
    elif "differential" in kind:
        draw.rectangle((15, 4, 25, 8), "#e27a22")
        draw.rectangle((30, 4, 40, 8), "#d45365")
    else:
        draw.rectangle((20, 4, 35, 8), "#e27a22")
    if kind.startswith("coplanar"):
        draw.rectangle((1, 4, 10, 8), "#487aa2")
        draw.rectangle((45, 4, 54, 8), "#487aa2")
    return ImageTk.PhotoImage(image)


class Preview(tk.Canvas):
    def __init__(self, parent, font):
        super().__init__(parent, bg=NAVY, highlightthickness=0, width=1, height=1)
        self.font = font
        self.section = None
        self.bind("<Configure>", self.draw)

    def show(
        self,
        section: CrossSection | None,
        width_label="",
        height_label="",
        full=False,
        spacing_label="",
    ):
        self.section = section
        self.width_label = width_label
        self.height_label = height_label
        self.spacing_label = spacing_label
        self.full = full
        self.draw()

    def draw(self, event=None):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 150 or h < 100:
            return
        for x in range(w // 2 % 24, w, 24):
            self.create_line(x, 0, x, h, fill="#1a3246")
        for y in range(h // 2 % 24, h, 24):
            self.create_line(0, y, w, y, fill="#1a3246")
        s = self.section
        if not s:
            self.create_text(
                w / 2,
                h / 2,
                text="Check the dimensions to preview the trace.",
                font=self.font,
                fill="#c1d3e1",
            )
            return

        substrate = next(r.box for r in s.regions if r.material == "substrate")
        trace = next(r.box for r in s.regions if r.material == "signal")
        strip = substrate[1] < trace[1]
        if self.full:
            scale = min((w - 48) / s.width, (h - 48) / s.height)
            left, top = (w - s.width * scale) / 2, (h - s.height * scale) / 2
        else:
            # Enlarge the board while preserving the solver's square pixels.
            # The outer edges of wide planes can extend beyond the viewport.
            board_top = 0 if strip else min(r.box[1] for r in s.regions if r.box[1])
            extent = s.width - 2 * trace[0]
            scale = min((h - 98) / (s.height - board_top), (w - 180) / (extent * 1.5))
            if scale <= 0:
                return
            left = (w - 90 - s.width * scale) / 2
            top = (h + 26 - (s.height + board_top) * scale) / 2

        def project(box):
            x0, y0, x1, y1 = box
            return left + x0 * scale, top + y0 * scale, left + x1 * scale, top + y1 * scale

        if self.full:
            self.create_rectangle(*project((0, 0, s.width, s.height)), outline="#547385")
        for region in s.regions:
            x0, y0, x1, y1 = project(region.box)
            if not self.full:
                if not strip and region.box[1] == 0:
                    continue
                x0, x1 = max(x0, 28), min(x1, w - 116)
                if x0 >= x1:
                    continue
            color = PALETTE[region.material]
            self.create_rectangle(x0, y0, x1, max(y0 + 1, y1), fill=color, outline="")
            if region.material == "substrate":
                # A light hatch distinguishes dielectric from solid conductors.
                for x in range(round(x0), round(x1 + y1 - y0), 12):
                    start, end = max(x0, x - (y1 - y0)), min(x1, x)
                    self.create_line(start, y0 + x - start, end, y0 + x - end, fill="#35726d")

        if self.full:
            return
        x0, y0, x1, _ = project(trace)
        _, sy, right, bottom = project(substrate)
        right = min(w - 116, right)
        color = "#dcebf3"
        guide = "#87a6b9"
        line_y = max(26, (sy if strip else top + board_top * scale) - 24)
        for x in (x0, x1):
            self.create_line(x, line_y - 4, x, y0 - 3, fill=guide, dash=(3, 2))
        self.create_line(x0, line_y, x1, line_y, fill=color, arrow="both", arrowshape=(5, 6, 2))
        label = self.create_text(
            (x0 + x1) / 2, line_y - 15, text=self.width_label, fill=color, font=self.font
        )
        if s.differential:
            other = next(r.box for r in s.regions if r.material == "negative")
            x2 = project(other)[0]
            second = self.create_text(
                (x1 + x2) / 2, line_y - 15, text=self.spacing_label, fill=color, font=self.font
            )
            if self.bbox(label)[2] + 10 < self.bbox(second)[0]:
                self.create_line(x2, line_y - 4, x2, y0 - 3, fill=guide, dash=(3, 2))
                self.create_line(
                    x1, line_y, x2, line_y, fill=color, arrow="both", arrowshape=(5, 6, 2)
                )
            else:
                self.delete(second)
        for y in (sy, bottom):
            self.create_line(right + 4, y, right + 24, y, fill=guide)
        self.create_line(
            right + 18, sy, right + 18, bottom, fill=color, arrow="both", arrowshape=(5, 6, 2)
        )
        self.create_text(
            right + 28,
            (sy + bottom) / 2,
            anchor="w",
            text=self.height_label,
            fill=color,
            font=self.font,
        )
