"""Run under a regular desktop or xvfb-run. No external solver is needed."""

import time
import tkinter as tk
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from PIL import Image

from cross_section import TYPES
from pcb_trace_visualizer import PCBTraceVisualizer
from solver import parse_output


class GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root = tk.Tk()
        except tk.TclError as error:
            raise unittest.SkipTest(f"Tk display unavailable: {error}")
        cls.app = PCBTraceVisualizer(cls.root)
        cls.root.update()

    @classmethod
    def tearDownClass(cls):
        cls.app.close()

    def setUp(self):
        self.app.kind.set("microstrip")
        self.app.unit.set("mm")
        self.app.reset()

    def test_units_preserve_exact_geometry_and_materials(self):
        self.app.inputs["width"].set("0.123456789")
        section = self.app.section
        self.app.unit.set("mil")
        self.app._change_unit()
        self.assertAlmostEqual(
            float(self.app.inputs["width"].get()), 0.123456789 / 0.0254, places=6
        )
        self.assertEqual(self.app.inputs["dielectric_er"].get(), "4.4")
        self.assertEqual(self.app.section, section)
        self.app.unit.set("mm")
        self.app._change_unit()
        self.assertEqual(self.app.dimensions["microstrip"]["width"], 0.123456789)
        self.assertEqual(self.app.section, section)

    def test_each_layout_retains_edits_and_redraws_immediately(self):
        self.app.inputs["width"].set("0.73")
        self.root.geometry("950x700")
        for kind in TYPES:
            self.app.kind.set(kind)
            self.app._select_type()
            self.root.update()
            self.assertIsNotNone(self.app.section)
            self.assertIs(self.app.preview.section, self.app.section)
            self.assertTrue(self.app.save_button.winfo_ismapped())
        self.app.kind.set("microstrip")
        self.app._select_type()
        self.assertEqual(self.app.inputs["width"].get(), "0.73")

    def test_invalid_edit_blocks_export_without_stale_preview(self):
        self.app.inputs["width"].set("nan")
        self.assertIsNone(self.app.preview.section)
        self.assertTrue(self.app.save_button.instate(["disabled"]))
        self.assertTrue(self.app.run_button.instate(["disabled"]))

    def test_export_after_edit_needs_no_solver_or_generate_step(self):
        with patch.object(self.app, "executable", None), TemporaryDirectory() as folder:
            self.app.inputs["mask_thickness"].set("0")
            self.app.inputs["width"].set("0.8")
            self.assertTrue(self.app.entries["mask_er"].instate(["disabled"]))
            self.assertTrue(self.app.run_button.instate(["disabled"]))
            path = Path(folder) / "my board.bmp"
            with patch("pcb_trace_visualizer.filedialog.asksaveasfilename", return_value=str(path)):
                self.app.save_button.invoke()
            with Image.open(path) as image:
                self.assertEqual(image.tobytes(), self.app.section.image().tobytes())

    def test_edit_during_solve_discards_late_results(self):
        started = Event()

        def delayed(section, executable, cancel):
            started.set()
            cancel.wait(2)
            return parse_output("Zo= 111.111", False)

        with (
            patch.object(self.app, "executable", "atlc"),
            patch("pcb_trace_visualizer.solve", delayed),
        ):
            self.app.calculate()
            self.assertTrue(started.wait(1))
            self.app.inputs["width"].set("0.9")
            self.assertTrue(self.app.cancel.is_set())
            deadline = time.monotonic() + 3
            while self.app.future and time.monotonic() < deadline:
                self.root.update()
                time.sleep(0.01)
            self.assertIsNone(self.app.future)
            self.assertNotIn("111", self.app.value.cget("text"))
            self.assertEqual(self.app.output, "")
