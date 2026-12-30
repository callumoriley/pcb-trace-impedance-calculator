# PCB Trace Calculator

Preview a PCB cross-section, export a solver-ready bitmap, and estimate single-ended or differential impedance with [ATLC](https://atlc.sourceforge.net/). The desktop app supports microstrip, stripline, differential pairs, coplanar differential pairs and grounded coplanar waveguides.

![Differential pair with width and spacing annotations, material legend and ATLC results](docs/calculator.png)

## Run the app

Use Python 3.11 or later with Tk and Pillow. To use the supplied Conda environment, run

```sh
conda env create -f environment.yml
conda activate pcb-trace-viz
python pcb_trace_visualizer.py
```

With an existing Python installation, run

```sh
python -m pip install Pillow
python pcb_trace_visualizer.py
```

If `python -m tkinter` fails, install Tk support for that Python interpreter. On Debian and Ubuntu the system package is `python3-tk`.

### Enable impedance calculations

Install the **ATLC command-line program** separately. On Debian and Ubuntu, run `sudo apt install atlc`. The app looks for `atlc` on your `PATH`. You can also use **Select ATLC** to choose a local executable for this session. Preview and BMP export work without ATLC.

## Calculate a trace

1. Select a layout. Each layout keeps its own inputs until you reset it or close the app.
2. Enter the dimensions in mm or mil (1 mil = 0.0254 mm). Switching units converts the displayed lengths. Relative permittivities stay dimensionless. The preview updates as you type.
3. Click **Calculate impedance** or press Enter. The solver runs in a temporary directory. Press Escape to cancel. Editing a dimension cancels the pending calculation and clears the old result.
4. Use **Solver details** to copy the inputs, grid pitch, rendered copper and mask thicknesses, ATLC command and raw output. **Export BMP** saves the current solver input independently of calculation.

Single-ended layouts show characteristic impedance (`Zo`), effective relative permittivity, capacitance and inductance per metre. For pairs, use differential impedance (`Zdiff`, twice the odd-mode impedance). ATLC also reports odd, even and common-mode impedances.

### Geometry conventions

- **Copper thickness** applies to the traces and board ground planes. Trace spacing and ground gaps are measured edge to edge. Coplanar ground width is the width on each side.
- **Substrate height** is the dielectric thickness between the signal and the bottom plane for surface traces. For stripline it is the sum of the dielectric thicknesses above and below the trace. Top dielectric must be smaller than this sum. The preview labels the full plane separation including the embedded copper thickness.
- **Solder mask** is an optional rectangular coating over the substrate and around the copper on microstrip and differential pairs. Set its thickness to zero for a bare board. The default mask εr is 3.5. Use the laminate and mask data supplied by your fabricator.
- **Show full solver grid** reveals the simulation boundaries. The usual preview zooms in on the board. Dimension labels show requested lengths. The bitmap uses the nearest whole pixels.

### Accuracy and limitations

ATLC solves a finite, two-dimensional cross-section. Surface layouts include air (εr = 1) and a one-pixel grounded boundary three substrate heights above the trace or mask. This approximates the open region and avoids unstable open-edge results observed with ATLC 4.6.1. The boundary can affect impedance. Non-coplanar surface layouts extend the dielectric and ground by three substrate heights plus the mask thickness on each side. Stripline extends by two substrate heights on each side. Coplanar layouts end at the outer ground edges.

**Standard** targets about 110,000 square pixels. **Fine** halves the pixel pitch and takes longer. Thin copper, small gaps and coatings are sensitive to rounding. Compare both grids before relying on a value. The app rejects features that would disappear, and requires at least two pixels for trace width, gaps and dielectric separation. Runs time out after 120 seconds.

These estimates assume rectangular conductors and constant dielectric properties. Verify critical designs against a field solver and your manufacturer's stack-up and tolerance data.

## Reuse an exported BMP

The BMP is uncompressed, 24-bit RGB. Its pixel dimensions are independent of the window size. The display grid, annotations and preview colors never enter the export. ATLC uses red for positive, blue for negative, green for ground and white for air. Custom dielectric colors need `-d` arguments.

For example, to solve a microstrip exported as `trace.bmp` using the default substrate and mask, run

```sh
atlc -s -S -d C8A870=4.4 -d 1B4332=3.5 trace.bmp
```

Omit `-d 1B4332=3.5` for an uncoated layout. The flags `-s -S` suppress auxiliary field files. Use the command in **Solver details** for your actual materials.

## Tests

```sh
python -m unittest discover -v
```

The geometry and solver unit tests work without a display or solver. The integration test runs all five layouts when `atlc` is on `PATH`. GUI tests need a display. On headless Linux, run `xvfb-run -a python -m unittest discover -v` with Xvfb and xauth installed.

## License

This tool is provided as-is for educational and engineering purposes.
