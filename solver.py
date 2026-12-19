"""Run the optional ATLC command-line solver without writing into the project."""

import re
import shutil
import subprocess
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic

from cross_section import COLORS, CrossSection


class SolverError(Exception):
    """An actionable solver diagnostic for display in the application."""


@dataclass(frozen=True)
class Result:
    impedance: float
    values: dict[str, float]
    output: str


def parse_output(output: str, differential: bool) -> Result:
    """Take the final ATLC result line, never confusing Zo with Zdiff."""
    key = "Zdiff" if differential else "Zo"
    line = next(
        (line for line in reversed(output.splitlines()) if re.search(rf"\b{key}\s*=", line)), ""
    )
    values = {}
    for name, token in re.findall(r"\b(\w+)\s*=\s*(\S+)", line):
        try:
            number = float(token)
        except ValueError:
            continue
        if isfinite(number):
            values[name] = number
    if values.get(key, 0) <= 0:
        raise SolverError(f"ATLC returned no valid {key} value.\n{output}")
    return Result(values[key], values, output)


def dielectric_args(section: CrossSection) -> list[str]:
    args = ["-d", f"{COLORS['substrate'][1:]}={section.substrate_er}"]
    if section.mask_er is not None:
        args.extend(["-d", f"{COLORS['mask'][1:]}={section.mask_er}"])
    return args


def solve(
    section: CrossSection, executable="atlc", *, cancel: Event | None = None, timeout: float = 120
) -> Result | None:
    """Return None on cancellation. All Tk operations stay on the caller's thread."""
    path = shutil.which(executable)
    if not path:
        raise SolverError("ATLC not found. Install atlc or select the executable.")
    with TemporaryDirectory(prefix="pcb-") as folder:
        section.save_bmp(Path(folder) / "trace.bmp")
        cmd = [str(Path(path).absolute()), "-s", "-S", *dielectric_args(section), "trace.bmp"]
        with subprocess.Popen(
            cmd,
            cwd=folder,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
        ) as process:
            deadline = monotonic() + timeout
            while True:
                if cancel is not None and cancel.is_set():
                    process.kill()
                    process.communicate()
                    return None
                remaining = deadline - monotonic()
                if remaining <= 0:
                    process.kill()
                    process.communicate()
                    raise SolverError(f"ATLC timed out after {timeout:g} s. Try the standard grid.")
                try:
                    stdout, stderr = process.communicate(timeout=min(0.15, remaining))
                    break
                except subprocess.TimeoutExpired:
                    continue
    output = "\n".join(part.strip() for part in (stdout, stderr) if part.strip())
    if process.returncode:
        raise SolverError(f"ATLC exited with status {process.returncode}.\n{output}")
    return parse_output(output, section.differential)
