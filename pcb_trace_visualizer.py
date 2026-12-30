"""Interactive PCB trace cross-sections and ATLC impedance calculations."""

import shutil
import tkinter as tk
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from tkinter import filedialog, font, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from cross_section import LABELS, MM_PER_MIL, TYPES, build_section, defaults
from preview import MATERIALS, PALETTE, Preview, type_icon
from solver import SolverError, dielectric_args, solve

BG = "#eff3f6"
INK = "#122b3c"
MUTED = "#516679"
ACCENT = "#006f65"
LINE = "#d4dfe5"
ERROR = "#b43936"


class PCBTraceVisualizer:
    def __init__(self, root):
        self.root = root
        root.title("PCB Trace Calculator")
        root.configure(bg=BG)
        root.geometry("1100x750")
        root.minsize(950, 700)
        self.family = font.nametofont("TkDefaultFont").actual("family")
        # Some X11 Tk builds map Greek letters to unrelated symbol-font glyphs.
        symbol_font = root.tk.call("font", "actual", "TkDefaultFont", "-family", "--", "Ω")
        self.ohm = "ohm" if symbol_font == "standard symbols l" else "Ω"
        self.er = "Er" if self.ohm == "ohm" else "εr"
        self._styles()
        self.kind = tk.StringVar(value="microstrip")
        self.unit = tk.StringVar(value="mm")
        self.full = tk.BooleanVar()
        self.mesh = tk.StringVar(value="Standard")
        self.executable = shutil.which("atlc")
        self.dimensions = {kind: defaults(kind) for kind in TYPES}
        self.section = None
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.cancel = Event()
        self.output = ""
        self._header()
        self._type_bar()
        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=20, pady=(0, 20))
        self._controls(body)
        right = tk.Frame(body, bg=BG)
        right.pack(side="right", fill="both", expand=True)
        self._results(right)
        self._preview(right)
        self._select_type()
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Return>", lambda _: self.calculate() if self.future is None else None)
        root.bind("<Escape>", lambda _: self._cancel())

    def _styles(self):
        style = ttk.Style(self.root)
        style.theme_use("clam")
        normal = (self.family, 10)
        style.configure(".", font=normal, foreground=INK, background="white")
        style.configure("TLabel", background="white")
        style.configure("Heading.TLabel", font=(self.family, 12, "bold"))
        style.configure("Muted.TLabel", foreground=MUTED, font=(self.family, 9))
        style.configure(
            "TButton",
            background="white",
            bordercolor=LINE,
            lightcolor="white",
            darkcolor="white",
            padding=(12, 8),
        )
        style.map("TButton", background=[("active", "#eaf5f4")])
        style.configure("Link.TButton", borderwidth=0, foreground=ACCENT, padding=(6, 4))
        style.configure(
            "Primary.TButton",
            background=ACCENT,
            foreground="white",
            font=(self.family, 11, "bold"),
            borderwidth=0,
            padding=11,
        )
        style.map("Primary.TButton", background=[("disabled", "#94aaa9"), ("active", "#005a51")])
        style.configure(
            "Tab.Toolbutton",
            padding=(3, 8),
            font=(self.family, 10, "bold"),
            borderwidth=1,
            relief="flat",
            bordercolor=LINE,
            background="white",
        )
        style.map(
            "Tab.Toolbutton",
            background=[("selected", "#dcf3ef"), ("active", "#f7fffe")],
            foreground=[("selected", ACCENT)],
            bordercolor=[("selected", ACCENT)],
            relief=[("selected", "solid")],
        )
        style.configure(
            "Unit.Toolbutton", padding=(8, 4), bordercolor=LINE, background=BG, relief="flat"
        )
        style.map(
            "Unit.Toolbutton", background=[("selected", ACCENT)], foreground=[("selected", "white")]
        )
        style.configure("TCheckbutton", background="white", foreground=MUTED)
        style.configure(
            "TEntry", padding=(6, 4), bordercolor=LINE, lightcolor="white", darkcolor="white"
        )
        style.map("TEntry", bordercolor=[("focus", ACCENT)])
        style.configure("TCombobox", arrowsize=13, padding=4)
        style.map("TCombobox", fieldbackground=[("readonly", "white")])

    def _header(self):
        header = tk.Frame(self.root, bg="white", padx=20, pady=12)
        header.pack(fill="x")
        logo = tk.Canvas(header, width=36, height=36, highlightthickness=0, bg=ACCENT)
        logo.pack(side="left", padx=(0, 12))
        for y in (10, 20):
            logo.create_line(7, y + 5, 14, y + 5, 19, y, 28, y, width=2, fill="white")
            logo.create_oval(25, y - 3, 31, y + 3, outline="white", width=2, fill=ACCENT)
        ttk.Label(header, text="PCB Trace Calculator", font=(self.family, 16, "bold")).pack(
            side="left"
        )
        ttk.Button(
            header, text="Select ATLC...", command=self.select_solver, style="Link.TButton"
        ).pack(side="right")
        self.solver_status = ttk.Label(header, style="Muted.TLabel")
        self.solver_status.pack(side="right", padx=10)
        self._solver_status()

    def _solver_status(self):
        if self.executable:
            self.solver_status.configure(text="●  ATLC available", foreground=ACCENT)
        else:
            self.solver_status.configure(text="●  ATLC not found", foreground=ERROR)

    def select_solver(self):
        path = filedialog.askopenfilename(title="Select the ATLC executable")
        if path:
            if not shutil.which(path):
                messagebox.showerror("ATLC", "Select an executable file.")
                return
            self.executable = path
            self._solver_status()
            self.refresh()

    def _type_bar(self):
        bar = tk.Frame(self.root, bg=BG)
        bar.pack(fill="x", padx=20, pady=15)
        self.icons = {}
        for column, (kind, name) in enumerate(TYPES.items()):
            bar.columnconfigure(column, weight=1, uniform="type")
            self.icons[kind] = type_icon(kind)
            ttk.Radiobutton(
                bar,
                text=name,
                image=self.icons[kind],
                compound="top",
                variable=self.kind,
                value=kind,
                command=self._select_type,
                style="Tab.Toolbutton",
            ).grid(row=0, column=column, sticky="ew")

    def _controls(self, parent):
        panel = tk.Frame(parent, bg="white", padx=18, pady=14)
        panel.pack(side="left", fill="y", padx=(0, 16))
        title = tk.Frame(panel, bg="white")
        title.pack(fill="x", pady=(0, 8))
        ttk.Label(title, text="Dimensions", style="Heading.TLabel").pack(side="left")
        for unit in ("mil", "mm"):
            ttk.Radiobutton(
                title,
                text=unit,
                value=unit,
                style="Unit.Toolbutton",
                variable=self.unit,
                command=self._change_unit,
            ).pack(side="right")
        self.fields = tk.Frame(panel, bg="white")
        self.fields.pack(fill="x")
        self.fields.columnconfigure(0, minsize=153)
        self.fields.columnconfigure(1, minsize=110, weight=1)
        self.fields.columnconfigure(2, minsize=36)
        ttk.Separator(panel).pack(fill="x", pady=10)
        row = tk.Frame(panel, bg="white")
        row.pack(fill="x")
        ttk.Label(row, text="Solver grid").pack(side="left")
        combo = ttk.Combobox(
            row,
            textvariable=self.mesh,
            state="readonly",
            values=("Standard", "Fine"),
            width=11,
            font=(self.family, 10),
        )
        combo.pack(side="right")
        combo.bind("<<ComboboxSelected>>", self.refresh)
        self.notice = ttk.Label(panel, wraplength=290, style="Muted.TLabel")
        self.notice.pack(fill="x", pady=(10, 0))
        buttons = tk.Frame(panel, bg="white")
        buttons.pack(side="bottom", fill="x")
        self.run_button = ttk.Button(
            buttons, text="Calculate impedance", command=self.calculate, style="Primary.TButton"
        )
        self.run_button.pack(fill="x", pady=(0, 10))
        self.save_button = ttk.Button(buttons, text="Export BMP...", command=self.save_bmp)
        self.save_button.pack(side="left")
        ttk.Button(buttons, text="Reset defaults", command=self.reset, style="Link.TButton").pack(
            side="right"
        )

    def _preview(self, parent):
        card = tk.Frame(parent, bg="white")
        card.pack(fill="both", expand=True)
        bar = tk.Frame(card, bg="white")
        bar.pack(fill="x", padx=18, pady=12)
        ttk.Label(bar, text="Cross-section", style="Heading.TLabel").pack(side="left")
        ttk.Checkbutton(
            bar, text="Show full solver grid", variable=self.full, command=self._draw
        ).pack(side="right")
        self.preview = Preview(card, (self.family, 10))
        self.preview.pack(fill="both", expand=True)
        self.legend = tk.Frame(card, bg="white")
        self.legend.pack(fill="x", padx=18, pady=13)

    def _results(self, parent):
        card = tk.Frame(parent, bg="white", padx=18, pady=14)
        card.pack(side="bottom", fill="x", pady=(16, 0))
        bar = tk.Frame(card, bg="white")
        bar.pack(fill="x")
        self.result_title = ttk.Label(bar, style="Heading.TLabel")
        self.result_title.pack(side="left")
        self.details_button = ttk.Button(
            bar, text="Solver details", style="Link.TButton", command=self.show_output
        )
        self.details_button.pack(side="right")
        self.metrics = tk.Frame(card, bg="white", height=72)
        self.metrics.pack(fill="x", pady=(6, 0))
        self.metrics.pack_propagate(False)
        self.value = ttk.Label(self.metrics, font=(self.family, 24, "bold"), foreground=ACCENT)
        self.value.pack(side="left", padx=(0, 22))
        self.summary = ttk.Label(self.metrics, style="Muted.TLabel", wraplength=350)
        self.summary.pack(side="left")
        self.readings = tk.Frame(self.metrics, bg="white")

    def _select_type(self):
        self._fields()
        self.refresh()

    def _change_unit(self):
        # Redraw from the original dimensions without rounding the solver inputs.
        self._fields()
        self._draw()

    def _fields(self):
        for widget in self.fields.winfo_children():
            widget.destroy()
        self.inputs = {}
        self.entries = {}
        for i, (key, value) in enumerate(self.dimensions[self.kind.get()].items()):
            ttk.Label(self.fields, text=LABELS[key].replace("εr", self.er)).grid(
                row=i, column=0, sticky="w"
            )
            if isinstance(value, float):
                value = f"{value / self._factor(key):.8g}"
            var = self.inputs[key] = tk.StringVar(value=value)
            var.trace_add("write", lambda *_, k=key: self._edit(k))
            entry = self.entries[key] = ttk.Entry(
                self.fields, textvariable=var, width=10, justify="right", font=(self.family, 10)
            )
            entry.grid(row=i, column=1, sticky="ew", pady=3)
            if not key.endswith("_er"):
                ttk.Label(self.fields, text=self.unit.get(), style="Muted.TLabel").grid(
                    row=i, column=2, padx=(6, 0), sticky="w"
                )
        self._mask_state()

    def _factor(self, key):
        return MM_PER_MIL if self.unit.get() == "mil" and not key.endswith("_er") else 1

    def _mask_state(self):
        if "mask_er" in self.entries:
            thickness = self.dimensions[self.kind.get()]["mask_thickness"]
            self.entries["mask_er"].configure(state="disabled" if thickness == 0 else "normal")

    def _edit(self, key):
        text = self.inputs[key].get()
        values = self.dimensions[self.kind.get()]
        try:
            values[key] = float(text) * self._factor(key)
        except ValueError:
            values[key] = text
        self._mask_state()
        self.refresh()

    def reset(self):
        self.dimensions[self.kind.get()] = defaults(self.kind.get())
        self._select_type()

    def refresh(self, *_):
        if self.future is not None:
            self.cancel.set()
        self.output = ""
        self.section = None
        self.readings.pack_forget()
        self.summary.pack(side="left")
        self.value.configure(text=f"- {self.ohm}")
        kind = self.kind.get()
        pair = "differential" in kind
        self.result_title.configure(
            text="Differential impedance" if pair else "Characteristic impedance"
        )
        values = self.dimensions[kind]
        try:
            self.section = build_section(kind, values, fine=self.mesh.get() == "Fine")
        except ValueError as error:
            self.notice.configure(text=str(error), foreground=ERROR)
            self.summary.configure(
                text="Check the dimensions before calculating.", foreground=MUTED
            )
        else:
            s = self.section
            info = f"{s.width} × {s.height} px   ·   {1000 / s.pixels_per_mm:.2f} µm per pixel"
            if 1 in s.layer_pixels.values():
                info += "\nThin layer (1 px). See Solver details."
            self.notice.configure(text=info, foreground=MUTED)
            if self.executable:
                msg = "Calculate impedance to see ATLC results for this cross-section."
            else:
                msg = "Select the ATLC executable to calculate impedance. BMP export is available."
            self.summary.configure(text=msg, foreground=MUTED)
        self._draw()
        self._buttons()

    def _draw(self):
        for widget in self.legend.winfo_children():
            widget.destroy()
        s = self.section
        if not s:
            self.preview.show(None)
            return
        fields = self.inputs
        unit = self.unit.get()
        width = float(fields["width"].get())
        height = float(fields["substrate_h"].get())
        if self.kind.get() == "stripline":
            height += float(fields["thickness"].get())
        spacing = f"{float(fields['spacing'].get()):.5g} {unit}" if s.differential else ""
        self.preview.show(
            s, f"{width:.5g} {unit}", f"{height:.5g} {unit}", self.full.get(), spacing
        )
        for material, name in MATERIALS.items():
            if any(r.material == material for r in s.regions):
                if material == "signal" and s.differential:
                    name = "Signal +"
                tk.Frame(self.legend, width=11, height=11, bg=PALETTE[material]).pack(side="left")
                ttk.Label(self.legend, text=name, style="Muted.TLabel").pack(
                    side="left", padx=(5, 16)
                )

    def _buttons(self):
        self.save_button.configure(state="normal" if self.section else "disabled")
        self.details_button.configure(state="normal" if self.section else "disabled")
        if self.future is not None:
            self.run_button.configure(text="Cancel calculation", state="normal")
        else:
            self.run_button.configure(
                text="Calculate impedance",
                state="normal" if self.section and self.executable else "disabled",
            )

    def save_bmp(self):
        if not self.section:
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".bmp",
            filetypes=[("BMP", "*.bmp")],
            initialfile=f"pcb_{self.kind.get()}.bmp",
        )
        if path:
            try:
                self.section.save_bmp(path)
            except OSError as error:
                messagebox.showerror("Export failed", str(error))
                return
            self.notice.configure(text=f"Saved {Path(path).name}", foreground=ACCENT)

    def _cancel(self):
        if self.future is not None:
            self.cancel.set()
            self.summary.configure(text="Calculation canceled.", foreground=MUTED)

    def calculate(self):
        if self.future is not None:
            self._cancel()
            return
        if not self.section or not self.executable:
            return
        self.cancel = Event()
        self.readings.pack_forget()
        self.summary.pack(side="left")
        self.output = ""
        self.value.configure(text=f"- {self.ohm}")
        self.summary.configure(text="Running ATLC...", foreground=ACCENT)
        self.future = self.worker.submit(solve, self.section, self.executable, cancel=self.cancel)
        self._buttons()
        self.root.after(100, self._poll)

    def _poll(self):
        if not self.future.done():
            self.root.after(100, self._poll)
            return
        future, self.future = self.future, None
        self._buttons()
        if self.cancel.is_set():
            return
        try:
            result = future.result()
        except (OSError, SolverError) as error:
            self.output = str(error)
            self.summary.configure(text=self.output.splitlines()[0], foreground=ERROR)
        else:
            self.output = result.output
            self.value.configure(text=f"{result.impedance:.2f} {self.ohm}")
            self._show_readings(result)

    def _show_readings(self, result):
        self.summary.pack_forget()
        self.readings.pack(side="left", fill="x", expand=True)
        for widget in self.readings.winfo_children():
            widget.destroy()
        metrics = (
            [
                ("Zodd", "Odd mode", self.ohm),
                ("Zeven", "Even mode", self.ohm),
                ("Zcomm", "Common", self.ohm),
            ]
            if self.section.differential
            else [
                ("Er", f"Effective {self.er}", ""),
                ("C", "Capacitance", "pF/m"),
                ("L", "Inductance", "nH/m"),
            ]
        )
        for key, label, unit in metrics:
            if key in result.values:
                cell = tk.Frame(self.readings, bg="white")
                cell.pack(side="left", expand=True)
                ttk.Label(cell, text=label, style="Muted.TLabel").pack(anchor="w")
                ttk.Label(
                    cell, text=f"{result.values[key]:.5g} {unit}", font=(self.family, 10, "bold")
                ).pack(anchor="w", pady=(2, 0))

    def show_output(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("ATLC solver details")
        dialog.transient(self.root)
        dialog.configure(bg=BG)
        box = ScrolledText(dialog, wrap="word", width=80, height=20, padx=16, pady=16)
        box.pack(fill="both", expand=True)
        args = " ".join(dielectric_args(self.section))
        dimensions = self.dimensions[self.kind.get()]
        s = self.section
        lines = [
            TYPES[self.kind.get()],
            (
                f"{self.mesh.get()} grid, {s.width} × {s.height} px, "
                f"{1000 / s.pixels_per_mm:.3f} µm per pixel"
            ),
            "",
        ]
        for key, value in dimensions.items():
            if key == "mask_er" and self.section.mask_er is None:
                continue
            unit = "" if key.endswith("_er") else " mm"
            lines.append(f"{LABELS[key].replace('εr', self.er)} = {value:.10g}{unit}")
        lines.extend(["", "Rendered layer thicknesses"])
        for name, pixels in s.layer_pixels.items():
            lines.append(f"{name} = {pixels} px ({1000 * pixels / s.pixels_per_mm:.3f} µm)")
        lines.extend(
            ["", "For a BMP exported as trace.bmp", f"atlc -s -S {args} trace.bmp", "", self.output]
        )
        text = "\n".join(lines)
        box.insert("1.0", text)
        box.configure(state="disabled")

        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            copy_button.configure(text="Copied")

        copy_button = ttk.Button(dialog, text="Copy details", command=copy)
        copy_button.pack(side="left", padx=8, pady=8)
        ttk.Button(dialog, text="Close", command=dialog.destroy).pack(side="right", padx=8, pady=8)

    def close(self):
        self.cancel.set()
        self.worker.shutdown(wait=False)
        self.root.destroy()


def main():
    root = tk.Tk()
    PCBTraceVisualizer(root)
    root.mainloop()


if __name__ == "__main__":
    main()
