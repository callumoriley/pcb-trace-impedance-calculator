import shutil
import subprocess
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

from cross_section import TYPES, build_section, defaults
from solver import SolverError, dielectric_args, parse_output, solve


class SolverTests(unittest.TestCase):
    def setUp(self):
        self.section = build_section("microstrip", defaults("microstrip"))

    def test_dielectric_arguments_match_materials(self):
        self.assertEqual(dielectric_args(self.section), ["-d", "C8A870=4.4", "-d", "1B4332=3.5"])
        dims = defaults("microstrip") | {"mask_thickness": 0, "dielectric_er": 3.9}
        self.assertEqual(dielectric_args(build_section("microstrip", dims)), ["-d", "C8A870=3.9"])

    def test_differential_result_uses_final_zdiff(self):
        raw = (
            "trace.bmp 3 Zodd= 47.000 Zeven= ?????? Zo= ?????? Zdiff= 94.00\n"
            "trace.bmp 3 Zodd= 45.554 Zeven= 58.533 Zo= 51.637 Zdiff= 91.108 Zcomm= 29.267 Ohms"
        )
        result = parse_output(raw, True)
        self.assertEqual(result.impedance, 91.108)
        self.assertEqual(result.values["Zodd"], 45.554)
        self.assertEqual(result.output, raw)

    def test_invalid_output_is_not_a_result(self):
        for text in ("", "Zo= 0", "Zo= nan", "Zo= -5", "Zo= inf", "Zo= ??????"):
            with self.subTest(text=text), self.assertRaises(SolverError):
                parse_output(text, False)
        with self.assertRaisesRegex(SolverError, "Zdiff"):
            parse_output("Zo= 51", True)

    @patch("solver.shutil.which", return_value=None)
    def test_missing_executable(self, which):
        with self.assertRaisesRegex(SolverError, "ATLC not found"):
            solve(self.section)

    @patch("solver.shutil.which", return_value="/usr/bin/atlc")
    @patch("solver.subprocess.Popen")
    def test_solver_isolation_and_failure_diagnostics(self, popen, which):
        process = popen.return_value.__enter__.return_value
        process.returncode = 2
        process.communicate.return_value = ("bad bitmap", "unknown color")
        with self.assertRaises(SolverError) as error:
            solve(self.section)
        self.assertIn("bad bitmap", str(error.exception))
        self.assertIn("unknown color", str(error.exception))
        cmd = popen.call_args.args[0]
        self.assertEqual(cmd[1:], ["-s", "-S", *dielectric_args(self.section), "trace.bmp"])
        self.assertFalse(Path(popen.call_args.kwargs["cwd"]).exists())

    @patch("solver.shutil.which", return_value="/usr/bin/atlc")
    @patch("solver.subprocess.Popen")
    def test_timeout_and_cancellation_reap_process(self, popen, which):
        process = popen.return_value.__enter__.return_value
        with self.assertRaisesRegex(SolverError, "timed out"):
            solve(self.section, timeout=0)
        process.kill.assert_called_once()
        process.communicate.assert_called_once()
        process.reset_mock()
        cancel = Event()

        def interrupt(**kwargs):
            if "timeout" in kwargs:
                cancel.set()
                raise subprocess.TimeoutExpired("atlc", 0.15)
            return "", ""

        process.communicate.side_effect = interrupt
        self.assertIsNone(solve(self.section, cancel=cancel))
        process.kill.assert_called_once()

    @unittest.skipUnless(shutil.which("atlc"), "ATLC is optional")
    def test_real_atlc_on_all_five_layouts(self):
        for kind in TYPES:
            with self.subTest(kind=kind):
                s = build_section(kind, defaults(kind))
                result = solve(s)
                self.assertTrue(20 < result.impedance < 200, result.output)
                if s.differential:
                    self.assertAlmostEqual(result.impedance, 2 * result.values["Zodd"], delta=0.01)
                else:
                    self.assertTrue(1 <= result.values["Er"] <= s.substrate_er)
