# CV Mapping (feature branch prototype)

Open the CV workstation, import data as usual and check the objects to compare, then click **CV Mapping**. Existing scan direction, cycle ID, manual correction and units are respected. The main CV and kinetic analyses are not changed.

- **Multi-scan-rate:** two or more distinct scan rates per sample. Select one object per sample/rate, or explicitly enable averaging of selected objects at each rate. Rates retain their actual spacing in mV/s.
- **Multi-cycle:** two or more distinct cycle numbers per sample, at one common scan rate. The same numbered objects require explicit averaging.
- Anodic and cathodic sweeps are separate filled contour plots. Signed current or absolute magnitude is selectable; every sample and sweep shares a single color range. Actual measurements use canonical A, A/cm² or A/g without silently mixing units.
- Branchwise linear interpolation aligns potential grids for comparison. Gaps between disjoint scanning segments and locations outside measured ranges remain NaN. Repeated potential readings in a segment are averaged, overlapping segments within one object are averaged, and explicitly selected repeat objects are averaged per finite grid point. Contour rendering interpolates visually between measured axis rows; it does not invent new experimental scan rates/cycles in the output matrix.
- Excel export includes signed matrices, per-grid-point object counts, source file SHA-256 and object IDs, processing method and color limits. Baseline subtraction and smoothing are not applied. Original data are untouched.

The initial implementation provides filled contour preview and Origin-importable matrices, **not native OPJU contour template export or a new portable release**. These require a separate Origin validation. The maps are visualizations, not proof of catalytic synergy or a new kinetic model.

Development references: [Electrochemical Analyzer](https://github.com/shahirAhmed06/electrochemical-analyzer) demonstrates direction-aware FSCV color plots (MIT); [D-ConToUR](https://github.com/SchoetzLaboratory/D-ConToUR) demonstrates a separate CV analysis and UI layer (its charge density is model-derived). [batplot](https://github.com/chem-plot/batplot) demonstrates interactive matrix plots and session/style organization. The implementation is independent and reuses ElectroLab's existing branch API. No outside project source is copied.
