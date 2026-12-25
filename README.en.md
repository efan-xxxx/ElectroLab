# ElectroLab Studio

**A Windows workstation for materials and electrochemistry data analysis and Origin template automation.**

[简体中文](README.md) · **English**

Development version: **0.5.0** · Validated portable build: **0.5.0** · Python / PySide6 / NumPy / Pandas / SciPy / PyQtGraph / originpro

[0.5.0 CV import benchmark on instrument data](tests/reports/CV-IMPORT-PERFORMANCE.md)

ElectroLab Studio connects raw-data import, column mapping, analysis, interactive previews and editable Origin project export. Existing Origin templates provide the basis for publication figures and subsequent editing in Origin.

## Available features

| Workspace | Implemented capabilities |
| --- | --- |
| XRD | TXT/CSV import, SmartLab RAS_RAW recognition, column mapping, multi-curve previews, template binding and Origin export |
| CV | Multi-sample/multi-rate organization, full cycles, leading/trailing half-cycles, partial segments, manual boundaries and unit correction, undo, overlays and cycle averaging |
| Kinetics | Peak extraction and manual correction, apparent Tafel fitting, b-value and apparent diffusion-coefficient analysis |
| Cycling | Battery tables and NDA/NDAX import, reusable column mappings and aggregation settings, activation stages, reference cycles, retention/decay, coulombic efficiency and sample comparison. Click a capacity marker in cycling or rate mode to inspect a cycle's voltage traces when individual records are available. |
| Charge and discharge | Enter up to 20 cycle numbers for one cell, e.g. `1, 500, 1000`. Compare voltage vs. capacity and export editable XY curves to `GCD_Analysis.opju` with selected records in `Raw_Data.xlsx`. Requires record-level data. |
| Rate capability | Automatic/manual stages, line and column plots of capacity by stage, stage statistics, recovery, normalization and replicate-cell mean curves |
| Templates and UI | OTP/OTPU/OPJU library, multi-layer binding, result summaries, collapsible details, layout persistence and reset |

Complete XPS, Raman, EIS, GITT and figure-assembly workspaces have not been delivered. A template category does not imply that its analysis module is implemented. Battery previews and exports do not draw error bars; standard deviation may remain in statistical tables.

<details>
<summary>Interface previews — explicitly labelled synthetic data</summary>

![CV and kinetics workspace](docs/images/cv-workspace.png)

![Battery rate-capability workspace](docs/images/battery-workspace.png)

</details>

## Windows portable application

If a portable build has been published, download `ElectroLabStudio-0.4.0-win64.zip` from this repository's **Releases** page.

1. Extract the complete archive.
2. Open the `ElectroLabStudio` folder and double-click `ElectroLabStudio.exe`.
3. Keep the adjacent `_internal` folder. Copy the entire application folder when moving it.

The portable build includes Python and Qt; no separate Python installation or virtual-environment activation is required. The target platform is 64-bit Windows 10/11. Windows 10 has been tested; Windows 11 has not been separately validated.

**Origin requirements:** real template rendering and OPJU export require a locally installed, licensed Origin application. Origin itself is not bundled. Import, local previews and scientific calculations remain available without Origin. Mock output is explicitly labelled and must not be presented as an actual Origin figure.

Configuration, logs, the template library and external plugins are stored under `%LOCALAPPDATA%\ElectroLab Studio`. Research results are exported to a user-selected destination.

## Run from source

Use **Windows x64 and Python 3.12** as the tested development setup. Run from the project root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[gui,origin,battery,test]"
.\.venv\Scripts\python.exe -m electrolab gui
```

Without Origin, install `.[gui,battery,test]`. The optional `battery` dependency provides NDA/NDAX reading interfaces. Actual instrument validation has primarily used NDA files; compatibility with every firmware and protocol is not established.

CLI examples:

```powershell
# Diagnose local Origin automation
.\.venv\Scripts\python.exe -m electrolab diagnose

# Compatibility XRD export: columns are 1-based; the output directory must be new
.\.venv\Scripts\python.exe -m electrolab export examples/synthetic_xrd.csv results --x 1 --y 2

# Explicit mock output without Origin
.\.venv\Scripts\python.exe -m electrolab export examples/synthetic_xrd.csv mock-results --x 1 --y 2 --backend mock
```

See the [plugin development guide](docs/PLUGINS.md) for Python API examples and extension interfaces.

## Analysis and export

Typical workflow: **Import → confirm mappings and units → select objects/analysis ranges → choose an Origin template → analyze and preview → export**.

Local PyQtGraph previews and actual Origin images are labelled separately. Final figures use Origin's output. Templates control typography, line styles, layers and page layout; axis ranges are recalculated only when explicitly selected. Original templates are instantiated from binary copies.

CV and battery workspaces publish three formal files by default:

| Module | Origin project | Raw data | Analysis results |
| --- | --- | --- | --- |
| CV / Tafel | `CV_Analysis.opju` | `Raw_Data.xlsx` | `Tafel_Fitting.xlsx` |
| Cycling | `Cycling_Analysis.opju` | `Raw_Data.xlsx` | `Cycling_Results.xlsx` |
| Rate capability | `Rate_Analysis.opju` | `Raw_Data.xlsx` | `Rate_Results.xlsx` |

The compatibility XRD CLI and some older export paths still produce OPJU/PNG/CSV/JSON bundles; the three-file convention has not been applied to every XRD path. Origin calls run serially in tool-owned instances, with actual stage progress, cancellation and error reporting.

## Data integrity and scientific assumptions

- Experimental source files are read-only. Removing a dataset removes project references while preserving source files and previous exports.
- Source SHA-256, mappings, units, processing parameters and manual corrections are recorded. Experimental values are not silently filled, sorted or deleted.
- Unknown electron numbers, electrode areas, concentrations, temperatures, masses and 1 C references require explicit input. Absolute diffusion coefficients and C-rates are not inferred from filenames.
- CV-derived fits are labelled **Apparent Tafel Slope**. Diffusion analysis records its model and units. Fit ranges are not automatically chosen for the smallest slope or highest R².
- Layout persistence saves UI arrangement and pages; it is not cross-session restoration of a research project or scientific parameters.

## Tests and builds

```powershell
# Default regression; real-Origin tests are skipped unless enabled
.\.venv\Scripts\python.exe -m pytest

# Enable integration tests against a licensed local Origin
$env:ELECTROLAB_TEST_ORIGIN = '1'
.\.venv\Scripts\python.exe -m pytest -p no:faulthandler

# Build the EXE and ZIP with pinned build dependencies
.\build.ps1 -InstallDependencies

# Verify the portable build outside the workspace, including actual Origin
.\tests\verify-release.ps1 -Zip release/ElectroLabStudio-0.5.0-win64.zip -Origin
```

PyInstaller configuration is in `ElectroLabStudio.spec`; pinned build dependencies are in `packaging/requirements-win64.txt`. Generated files go to `dist/<version>/` and `release/`, which are excluded from the source repository.

Complete instrument regression requires the corresponding `tests/fixtures/` files and configured local test paths. A public checkout that omits private experimental samples cannot directly reproduce real-data acceptance tests. Synthetic data must not be substituted and described as real measurements. Test scripts, screenshots and reports belong under `tests/`; generated artifacts go to `tests/artifacts/`.

The latest full local regression completed with **105 tests passed**, including real-Origin cases, on Windows 10, Python 3.12, Origin 2024 and originpro 1.1.15. Portable-build checks also covered independent launch, editable OPJU reopening, layout restoration and operation without Origin. See the [validation record and boundaries](tests/reports/WORKSPACE-STABILITY-2026-12-08.md). This does not certify every instrument, template or Windows release.

## Current limitations

- The XRD and CV workspaces support a manual start line for generic TXT/CSV files. Cycling and rate-capability workspaces also support this for generic text. Start-line editing for other instrument formats, a shared property editor and multi-peak management remain open.
- Large-file reading and automatic segmentation may block the UI; not all processing and import tasks run in the background.
- Real rate-capability and replicate-cell workflows still need more instrument-data validation. Their calculations and UI have primarily been tested with synthetic data of known results.
- Native dual-axis and standalone inset graphs have been verified separately. Combined three-layer dual-axis/inset layouts and independent cross-file inset editing have not been fully validated.
- No new installer was generated for the current iteration; distribution uses the verified portable package.

See the [roadmap](ROADMAP.md) and [analysis-workspace audit](tests/reports/ANALYSIS-UI-AUDIT-2026-12-07.md) for remaining work.

## Repository layout and documentation

```text
electrolab/       Application, GUI, analysis and Origin adapters
docs/             User guides, architecture notes and interface images
examples/         Synthetic demonstrations and a minimal plugin
packaging/        Desktop entry point, dependencies and build helpers
tests/            Tests, fixtures and acceptance reports
```

[Specification](PROJECT_SPEC.md) · [Architecture](ARCHITECTURE.md) · [Template workflow](docs/TEMPLATE-WORKSTATION.md) · [Data management](docs/DATA-MANAGEMENT.md) · [CV guide](docs/CV-USER-GUIDE.md) · [Battery analysis](docs/BATTERY-CORE.md) · [Plugin development](docs/PLUGINS.md)

The linked detailed guides are currently primarily in Chinese.

## License

The project currently uses **CC BY-NC 4.0**, as specified in [LICENSE](LICENSE). Third-party dependencies and resources remain subject to their respective licenses.
