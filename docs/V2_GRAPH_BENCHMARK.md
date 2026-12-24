# V2 graph accuracy and renderer baseline

> Current startup policy: fast Qt raster 2D and GPU OpenGL 3D are enabled by
> default on the desktop, with Matplotlib compatibility renderers. The entries
> below are historical benchmark records and describe the policy at each milestone.


## Scope and decision

PR 16 repairs the renderer-independent sampling contract. Keep Matplotlib as
the **provisional** renderer for existing functionality. Retaining artists is
promising compared with rebuilding axes, but the measured 10-curve frame
target was not met. A final backend decision requires a PyQtGraph comparison
and native Windows measurements; no new runtime dependency is introduced here.

## Reproduction

From the project virtual environment:

```powershell
python benchmarks/graph_render.py --frames 12
```

For a headless Linux run, set `QT_QPA_PLATFORM=offscreen`. The script emits
JSON with environment details. It optionally benchmarks PyQtGraph if installed
in an isolated experimental environment; the candidate is not part of the
application dependencies. No benchmark timings are asserted by unit tests.

Measured in the source-mode Linux x86-64 sandbox (9 logical CPUs visible,
Python 3.12.16, PySide6 6.8.3, Matplotlib 3.10.3, NumPy 2.5.5;
Qt offscreen; 960 × 600 logical pixels). CPU model and native monitor DPI
are unavailable. Two warmup frames and 12 measured frames per case.
These are exploratory numbers, not Windows release measurements.

### Rendering

Identical synthetic sine curves and viewport motion for both Matplotlib
approaches. Each frame performs a synchronous draw and widget grab.
The rebuild baseline clears/replots axes; the retained prototype preserves
artists and changes the x viewport. Synthetic 10-curve/10k-point workloads are
research inputs, not currently exposed product caps.

| Curves | Points per curve | Rebuild p50 / p95 (ms) | Retained p50 / p95 (ms) |
|---:|---:|---:|---:|
| 1 | 2,000 | 41.67 / 44.14 | 26.56 / 39.17 |
| 1 | 10,000 | 41.99 / 50.95 | 31.90 / 34.50 |
| 4 | 2,000 | 53.09 / 58.79 | 40.52 / 49.65 |
| 4 | 10,000 | 59.08 / 64.91 | 31.98 / 43.83 |
| 10 | 2,000 | 56.09 / 106.99 | 40.11 / 44.51 |
| 10 | 10,000 | 70.34 / 83.34 | 51.02 / 68.00 |

The proposed p95 ≤33 ms for 10 × 2,000 is **not met** (44.51 ms).
PyQtGraph was not installed in this environment; the optional candidate
path was not executed. Do not infer a candidate's speed without a measurement.
The retained-artist prototype is not yet wired into the production graph UI.

### Sampling and source worker

Single exploratory timed calculation per case; source worker wall time includes
fresh process startup, JSON encode/decode, computation and process exit.

| Case / viewport | Local sample (ms) | Cold worker (ms) | IPC bytes | Returned points |
|---|---:|---:|---:|---:|
| sin(x), [-10,10] | 22.78 | 364.04 | 4,022 | 129 |
| sin/cos/tan/exp, [-10,10] | 513.71 | 651.90 | 20,044 | 595 total |
| sin(192*pi*x), [-1,1] | 47.64 | 344.88 | 114,753 | 3,073 |
| sin(1/x), [-3,3] | 28.61 | 378.16 | 10,889 | 266 (gaps warned) |

The V1 alias fixture returned 385 near-zero samples (maximum absolute ordinate
1.166198002332038e-13). V2 returns 3,073 samples, extrema ±1 and midpoint
interpolation error ≤0.02 for that specific fixture. This is not a universal
error bound. A much higher frequency is withheld until zoomed into range.

## Sampling contract

- Symbolically checked continuity components are retained. Never connect across
  known domain holes, invalid evaluations, or unresolved intervals.
- Affine trigonometric phases allocate at least 16 steps per period where
  the bounded budget allows. Non-affine phase derivative probes and staggered
  interior chord-error probes guide adaptive subdivision.
- Chord tolerance uses robust sampled y-range and local variation (1%), plus
  absolute/roundoff floors; it is not a screen-space proof. Maximum 12
  refinement levels, 4,096 output points, and 32,768 distinct evaluated x
  positions per curve. Four curves and 48 domain components remain the current
  product caps. IPC v5 uses a 1 MiB response bound and explicit per-curve
  underresolved flag. Existing worker memory and deadline guards remain.
- A finite sampler cannot prove that every narrow feature or pathological
  oscillation has been found. The warning means a detected interval was
  withheld; absence of a warning is not a mathematical proof of resolution.

## Next measurement gate

Before committing to a new runtime graph renderer or declaring release
performance, install the candidate only in an experimental environment and
repeat on named Windows hardware at 100% and 150% DPI, then validate the frozen
bundle. Include actual gesture frames, coalesced worker scheduling, per-row
errors, marker updates, memory, cancellation and stale-response rejection.
The 700 ms warm latest-result and 33 ms p95 gesture goals remain pending.

## GPU-02 — optional 3D surface preview

The separate Windows research prototype reported 59.86 frame swaps/s at
65 × 65 on AMD Radeon Graphics; the production Matplotlib canvas delivered
3.20 draws/s in a subsequent 15.3-second run. Those are different completion
metrics and visual feature sets, not a strict renderer-to-renderer speedup.
The research prototype also showed smooth movement at 513 × 513. These are
user-reported measurements, not measurements of this new canvas.

This slice adds a GPU canvas that consumes the existing domain-masked
SurfaceMesh from the production sampler. The normal desktop still uses
Matplotlib, including all existing z limits, style controls and release
dependencies. The optional `gpu` extra is source-only for now; frozen GPU
packaging and fallback are later integration gates.

Install the development and preview dependencies in the existing venv:

```powershell
python -m pip install -e ".[dev,gpu]"
python -m pytest tests/test_surface_geometry.py tests/unit/test_gpu_surface_canvas.py
python benchmarks/gpu_surface_preview.py
python benchmarks/gpu_surface_preview.py --expression "sqrt(9-x^2-y^2)" --interactive
python benchmarks/gpu_surface_preview.py --expression "1/(x^2+y^2-1)" --wireframe --interactive
```

The first preview automatically rotates for 15 seconds after a 1.5-second
warmup and reports completed frame swaps. The interactive preview stays
open for manual orbit and zoom. It checks for a valid OpenGL context and
reports the active OpenGL renderer. Test with hardware acceleration, check
the hemisphere boundary and reciprocal surface gaps, and confirm motion
is smooth. The benchmark still uses the production 65 × 65 sample budget.

Display coordinates are normalized into a 10 × 10 × 8 box before conversion
to float32; mathematical vertices retain float64 values. No triangles are
generated for invalid cells. The GPU preview has a reference grid and axes,
height-based colors, and triangle wireframe (including diagonals). Scientific
tick labels, world-coordinate z clipping, production controls and renderer
selection/fallback are deliberately not implemented in this slice. Do not
interpret the preview reference grid as labeled mathematical units.

Headless tests check geometry and item lifecycle without a real GL context.
A Windows hardware run is required to validate rendering and performance
of the new canvas. No Windows CI or frozen package rebuild is required for
this source-only preview.

## GPU-03 — surface workspace renderer contract

`SurfaceWorkspace` now consumes the `SurfaceRenderer` protocol rather than
calling a Matplotlib axes object. The protocol is limited to a QWidget,
the current SurfaceMesh, mesh installation/clearing, style, world-coordinate
Z limits, fit, zoom and reset. The existing Matplotlib implementation lives
in `ui/surface_canvas.py`; its old import through `surface_workspace.py`
remains available. The workspace still defaults to Matplotlib.

Style updates now reuse the existing polygon collection and cached face
colors rather than rebuilding geometry and resetting the viewport. Camera,
mesh identity, clipping limits and the original domain mask are preserved.
The Matplotlib adapter derives grid dimensions from the mesh payload rather
than from a fixed sampling constant. The sampling engine is unchanged.

The renderer seam is covered by a workspace test with an ordinary QWidget
and a recording renderer (no axes object), plus a retained-artist test using
the real Matplotlib canvas. Existing worker, plotting, cancellation and
local-history tests continue to exercise the default renderer.

The optional GPU preview is unchanged and is **not** yet a complete
implementation of the workspace contract: world-coordinate Z clipping,
scientific labels, and a verified fallback still need implementation.
No runtime dependencies or frozen-release packaging changed in GPU-03.

## GPU-04 — explicitly opt-in desktop integration

The normal desktop still uses Matplotlib. With the optional GPU extra
installed, launch the source desktop from PowerShell with:

```powershell
python -m pip install -e ".[dev,gpu]"
$env:MATHFORGE_SURFACE_RENDERER = "gpu"
python -m mathforge
```

Open the Surface workspace and plot the wave, hemisphere, and
`1/(x^2+y^2-1)`. Rotate, zoom, reset, switch styles, change world Z limits
(including a range containing no complete cells), and Fit Z. Record the
renderer status and benchmark the standalone preview if needed. To return
to the default renderer for subsequent sessions:

```powershell
Remove-Item Env:MATHFORGE_SURFACE_RENDERER
python -m mathforge
```

The GPU backend now implements the workspace contract. Z clipping filters
both triangles of each quad together: a cell is visible only when every
corner lies within the inclusive world Z limits, matching the existing
Matplotlib whole-polygon rule. Domain masks remain authoritative. Changing
Z limits reprojects cached data and does not evaluate the expression again;
style, fit and clipping retain the camera and source mesh. GPU colors use
the fitted range rather than the current clipping range.

If optional imports or initialization fail, or the visible widget has no
valid OpenGL context, the workspace uses Matplotlib and displays the reason.
Python exceptions from mesh painting are also reported to the workspace
rather than only logged by PyQtGraph. Runtime fallback retains the current
mesh, world Z limits, style and outstanding calculation, but resets the
camera. Native driver/process crashes cannot be recovered by a Python
fallback; remove the opt-in environment setting if that occurs.

The reference grid is normalized, **not** yet a scientific tick/label grid,
and wireframe shows triangulation diagonals. These visual differences remain
for GPU-05. Native Windows GPU visual/performance validation is required
before making the GPU backend default. No dependency pins, frozen release
packaging, sampling budget or 2D renderer changed in this slice.

## GPU-05 — scientific axes and original quad wireframe

GPU surfaces now display three world-coordinate axes with bounded nice
ticks, grid lines at those tick positions and camera-projected labels.
Ticks are generated using Decimal arithmetic (at most six per axis) so
nearby coordinates at large offsets remain distinct. The grid is still
drawn in normalized display coordinates with a 10 × 10 × 8 box, but the
labels report the actual mathematical bounds. Axis names take precedence
when projected labels overlap; labels outside the viewport are omitted.
All labels are drawn in one Qt painter per frame rather than one OpenGL
item/painter per label. Grid and tick geometry is rebuilt only when bounds
or Z limits change, not during orbit or zoom.

Wireframe is now a distinct indexed-cell edge representation. Shared edges
are deduplicated and the triangulation diagonal is excluded; clipping still
removes both triangles of an invalid/out-of-range cell. Switching styles
changes item visibility rather than rebuilding mesh buffers; solid mode
retains height colors without wireframe lines. The mathematical sampler,
default-renderer choice, fallback and dependency pins are unchanged.

On Windows, opt in as described in GPU-04. Verify ticks against asymmetric
X/Y bounds, a constant surface, extremely large Z offsets with narrow
Z bounds, and manual Z clipping/fit. Orbit through different angles, zoom,
and compare wireframe cells with Matplotlib. Check both the appearance and
a new 15-second GPU preview benchmark. Headless tests validate geometry,
label projection and Qt raster text drawing, not actual OpenGL compositing,
DPI, readability at all camera angles or GPU frame rates. The GPU path
remains opt-in pending that validation.

## GPU-06 — surface correctness and stability

The GPU geometry regression suite now checks every rendered triangle
against the original sampled grid, including asymmetrical bounds, poles,
removable discontinuities, restricted domains and large world offsets.
Clipping is verified against whole cells, and the wireframe against their
original edges. Separate analytic checks ensure triangles cannot bridge the
tested mathematical domain boundaries. Narrow X/Y ranges near ±10000 and
Z values near 1e12 exercise float64-to-float32 normalization.

The GPU canvas is exercised through 24 successive mesh installations,
including empty clipping ranges, style switching, fitting, clearing and
camera changes. Tests check that only the current mesh items remain,
that fitting restores all faces and that camera/style/Z changes do not
retriangulate the source mesh. These are object and geometry checks, not a
native GPU memory-leak measurement.

Mouse wheel and toolbar zoom now share the bounded camera distance of
8–36 display units. Ctrl+wheel retains field-of-view adjustment, bounded
to 30–90 degrees, and Reset restores the initial 60-degree projection.
Pixel-delta scrolling is supported when an angle delta is unavailable.
The default renderer and optional dependency pins are unchanged.

Run the focused tests after installing the GPU extra:

```powershell
python -m pytest -q tests/test_surface_geometry.py tests/unit/test_gpu_surface_canvas.py tests/unit/test_surface_axes.py
```

Windows validation remains necessary: repeat the GPU-04 manual checks
with these expressions, including `(x-y)/(x-y)`, `tan(x)`,
`log(x)` and `10^12`; repeatedly alternate solid/wireframe and
clip/fit, scroll to both zoom limits, try Ctrl+wheel, and reset.
Check native GPU memory and completed frame rates before considering a
default-renderer change. No frozen-build or CI workflow change was made.

## 2D-01 — remove redundant axis work and cache trace overlays

The actual production GraphCanvas was added to the benchmark, rather than
relying solely on a generic retained-artist prototype. It pans four
2,000-point sine curves and moves a pin along a sampled curve; each
measured frame ends with a synchronous widget grab.

```powershell
python benchmarks/graph_render.py --production-only --frames 30
```

On the Linux Qt offscreen source-mode environment (Python 3.12,
Matplotlib 3.10.3, PySide6 6.8.3, NumPy 2.2.6; 960 × 600 logical pixels,
two warmups and 30 measured frames), the matched before/after run gave:

| Interaction | Before p50 / p95 (ms) | After p50 / p95 (ms) |
|---|---:|---:|
| Pan | 45.47 / 77.48 | 25.30 / 27.72 |
| Trace | 23.08 / 25.38 | 2.09 / 3.69 |

These are exploratory measurements, not native display frame rates.
A second 60-frame run while the full test suite was starting also showed
improvement, but shared CPU load makes those measurements unsuitable for
a precise speedup claim.

Two renderer changes explain the improvement:

- A spine position change resets Matplotlib ticks. Keep the current
  spine position unless the viewport crosses zero; skip identical axis
  limit updates. Real viewport changes still redraw all labels and grid
  lines and notify the workspace as before.
- Keep a single clean full-figure raster background after a normal draw.
  Trace and pin updates restore that background and draw only the marker
  and annotation. Full-figure repaint avoids clipping a label that
  extends beyond the axes. The cache is refreshed after scene/viewport
  changes and invalidated on resize or saving; pending redraws take
  precedence. The tradeoff is one additional RGBA buffer at current
  physical-pixel resolution.

Tests verify pixel-for-pixel agreement between the cached and full draw
paths, removal of the overlay at a discontinuity, and cache refresh on
curve recolor, viewport changes and resize. They also verify that
spines move only when their origin visibility changes.

Sampling, worker scheduling, region/endpoint geometry and the 3D
renderer are unchanged. The 33 ms p95 pan goal was met in the initial
offscreen run, but still requires native Windows measurement, including
multiple DPI settings and sustained viewport/worker interaction. The
next step is measuring the remaining sampler/worker cost separately
from rendering before selecting a different 2D backend.

## 2D-02 — checked-domain sampling and expanded Analyze

The user-reported Windows 11 2D-01 production benchmark at device pixel
ratio 1.25 (60 measured frames, 4 × 2,000 points) recorded pan p50/p95
30.35/32.69 ms and trace 6.28/7.40 ms. Pan met the prior 33 ms p95 target,
but these widget-grab timings are not equivalent to the 60 Hz 3D frame
swap measurement or the eventual 16.7 ms 2D frame target.

Profiling five real functions (sin, cos, tan, exp and a rational function
with a removable hole) in the engine showed repeated symbolic continuity
set computation and intersection dominating sampling. Deduplicate
symbolically identical guards and avoid intersecting a set with itself or
its original base domain. Also deduplicate scalar evaluators without
changing which expression supplies the final ordinate. This does not
remove original domain restrictions or reduce the adaptive sampling budget.

A matched warm Linux source-mode benchmark (seven executions after warmup,
Python 3.12.16, NumPy 2.2.6) of those five curves over [-10, 10] measured
219.53 ms before and 77.81 ms after (median); output point counts remained
129, 129, 208, 129, 131, with identical serialized geometry SHA-256.
Use `python benchmarks/graph_render.py --sampling-only --frames 7` to
repeat the engine-only benchmark, which also reports the geometry digest.
These are calculation-only measurements, not
end-to-end worker/IPC or interaction timings. No renderer change in this
slice.

Analyze now retains its exact symbolic path and falls back for supported
explicit functions to a bounded numerical crossing search. It evaluates
the actual equation after sampling, refines sign-changing brackets, checks
the original domain over the bracket and rejects large residuals.
Approximate roots, intersections and smooth derivative sign-changing
extrema carry a boolean estimate flag through worker protocol v15 and
are marked ≈ in the selector and graph annotation. Separate budgets for
individual and pairwise numerical searches avoid consuming the entire
intersection allowance on per-curve analysis. Numerical analysis remains
partial: tangencies, unresolved features, nonsmooth extrema and general
implicit/piecewise/parametric/polar analysis are not guaranteed/supported.
The existing 24-solution-per-equation and 128-landmark result limits remain.

Viewport-dependent implicit relations still require both x/y resampling.
Explicit y=f(x) is now correctly treated like f(x); y-only viewport
changes retain its curve and Analyze result rather than clearing them.

## 2D-03 — interaction scheduling and persistent analysis

Analyze is now a toggle rather than a one-shot overlay. Mathematical
landmarks remain valid when only viewport bounds change. Complete
analysis is cached for its original x interval; subranges filter the
existing landmarks, while expansion and changes to partial-analysis
ranges queue a refresh. Existing valid markers remain visible while
a refresh is pending. Input edits invalidate the cache and the next
successful plot resumes analysis. With Live off, unchanged plotted
expressions can still refresh analysis after viewport movement. Animation
defers analysis until playback stops to avoid an extra job per frame.

Sampling and analysis share the existing debounce timer and one worker
slot. A superseded in-flight job receives at most one cancellation
request; the latest viewport is sampled after cancellation completion
and settling. Repeated inputs reuse bounded normalized expression
cache entries. Parameter changes only remove the affected curve artists;
unrelated curves remain visible. The worker still samples the full set
of visible expressions for a replacement job.

Parameter state now separates shared and optional per-expression
values/settings. Sliders and direct numerical entry use the same integer
tenths as animation. Defaults are a=1, b=1, c=0; reset also restores the
default range and animation settings. A local parameter set begins as a
copy of the shared set. Rejoining shared values discards the local copy.
Plot, Analyze, visual calculus, local animation and preset capture all
use the same resolved row values. Presets intentionally remain evaluated
snapshots, not editable parameter recipes.

New integration tests verify exact-range reuse, partial refresh, manual
mode, stale-input invalidation, shared/local values, independent
animation, and one cancellation/latest viewport under a burst of
gestures. No renderer, sampling budget, worker transport or dependency
change. This removes redundant scheduling and normalization work, but
does not establish native frame-rate improvement; a dedicated renderer
comparison remains the next milestone.

## 2D-04 — persistent visual calculus and renderer comparison

An applied calculus operation now retains its source row selection and
valid geometry while panning or zooming. The exact mathematical output
is kept while curved samples or region shading refresh after viewport
settling; a complete tangent reuses its covered x range. Tangent anchors
may be outside the current viewport but must still pass the original
real-domain, differentiability and numeric coordinate checks. The source
list remains selectable for unchanged plotted expressions, even in
manual mode. Empty but valid explicit curves remain eligible as sources.

Edits to an applied operation's source expression or scoped parameters
invalidate only its obsolete overlay and retain the operation to repeat
after plotting. Changing calculus controls cancels an obsolete in-flight
calculus job and clears the applied operation; the new settings require
Apply. Closing the panel disables the operation. Analysis and calculus
share the same single-worker scheduling, with plot refresh first,
then calculus and then Analyze when both overlays need refresh. Valid
calculus operations use independent coefficients on each source row,
including the two-curve Area operation. One applied calculus operation
is supported at a time; these overlays are still not stored in history.

### Candidate benchmark

```powershell
python -m pip install -e ".[dev,gpu]"
python benchmarks/graph_render.py --compare-renderers --frames 60
python benchmarks/graph_render.py --candidate-preview
```

The candidate is a standalone Qt raster scene built with PyQtGraph
0.14.0 (OpenGL explicitly disabled). It retains curve items, represents
disconnected runs using nonfinite breaks, preserves isolated points
and open/closed endpoint markers, renders region paths including holes,
and traces explicit sampled functions without bridging gaps. It is
not yet a GraphWorkspace backend. The standalone preview uses its
fast one-pixel mode and standard PyQtGraph pan/zoom controls.

The comparison uses the same four 2,000-point sine curves and pin
motions in both renderers, plus a second workload with identical
sampled inequality, reciprocal and piecewise geometry. Each measured
operation includes synchronous widget grab; 30 measured frames after
two warmups, 960 × 600 logical pixels, DPR 1.0, Linux Qt offscreen,
Python 3.12.16, PySide6 6.8.3, Matplotlib 3.10.3, NumPy 2.2.6.

| Workload | Renderer | Pan p50 / p95 (ms) | Trace p50 / p95 (ms) |
|---|---|---:|---:|
| Four curves | Production Matplotlib | 21.37 / 26.67 | 3.37 / 3.74 |
| Four curves | PyQtGraph 1.9 px antialiased | 40.88 / 45.44 | 34.82 / 39.52 |
| Four curves | PyQtGraph 1 px non-antialiased | 13.70 / 14.19 | 12.47 / 19.24 |
| With overlays | Production Matplotlib | 23.42 / 25.54 | 2.90 / 3.32 |
| With overlays | PyQtGraph 1.9 px antialiased | 35.56 / 37.61 | 39.39 / 43.53 |
| With overlays | PyQtGraph 1 px non-antialiased | 18.81 / 21.09 | 16.54 / 20.74 |

The thinner non-antialiased candidate improves pan time in this test,
but sacrifices line appearance and loses the optimized Matplotlib trace
blit advantage. The candidate does not match the production axes layout,
all inspection interactions, landmarks or workspace integration, and
the benchmark is not a native frame rate measurement. These differences
are deliberately reported rather than presented as a like-for-like
speedup. The production backend stays Matplotlib; repeat on Windows
at actual DPI before choosing integration or further optimizing the
candidate. No new dependency pins or frozen build changes.

## 2D-05 — opt-in fast renderer integration

Windows QA of 2D-04 (60 frames, 960 × 600 logical pixels, DPR 1.25,
Qt 6.8.3, Matplotlib 3.10.3, NumPy 2.2.6, PyQtGraph 0.14.0) reported:

| Workload | Matplotlib pan p95 | Fast pan p95 | Matplotlib trace p95 | Fast trace p95 |
|---|---:|---:|---:|---:|
| Four curves | 37.96 ms | 14.26 ms | 8.93 ms | 11.78 ms |
| With overlays | 38.75 ms | 17.15 ms | 7.49 ms | 12.11 ms |

The user also reported smooth interaction in the standalone preview. The
fast mode is consequently available inside the actual GraphWorkspace as
an opt-in startup option, rather than replacing the default.

```powershell
$env:MATHFORGE_GRAPH_RENDERER = "fast"
python -m mathforge
# Close the app before switching back:
Remove-Item Env:MATHFORGE_GRAPH_RENDERER -ErrorAction SilentlyContinue
python -m mathforge
```

Both backends now use the same viewport and calculus-style operations
from the workspace, and share bounded viewport and nearest-run projection
math. The fast renderer supports native widget mouse events for pan, zoom,
click-to-pin and trace, viewport/bounds controls, relation and parametric
inspection, analyzed landmarks and calculus line styles/region shading.
All mathematical sampling, parameter scope, request cancellation, overlay
persistence and preset semantics still live in the existing workspace/worker.
No new dependency pins. Missing optional imports or initialization runtime
errors fall back to Matplotlib; errors during subsequent rendering do not
hot-swap the backend. The 3D selection remains independent.

The original comparison command now measures the same fast canvas class as
the real workspace, including zero axes and inspection support. It still
excludes worker scheduling and native presentation timing: rerun it and
manually test the real workspace. Do not compare its render latency directly
to GPU 3D presentation FPS.

Remaining work: native Windows workspace QA and visual parity (axis tick
placement and thin non-antialiased curve appearance), reducing trace redraw
cost, and evaluating a default switch only if those gates are satisfied.

Post-integration Linux Qt offscreen comparison (60 frames, 960 × 600,
DPR 1, pinned Qt/Matplotlib/NumPy/PyQtGraph versions):

| Workload | Renderer | Pan p50 / p95 | Trace p50 / p95 |
|---|---|---:|---:|
| Four curves | Matplotlib | 21.40 / 26.77 ms | 2.13 / 3.66 ms |
| Four curves | Fast raster | 14.08 / 15.53 ms | 12.16 / 13.31 ms |
| With overlays | Matplotlib | 25.29 / 28.94 ms | 2.92 / 3.19 ms |
| With overlays | Fast raster | 14.50 / 15.94 ms | 12.50 / 13.50 ms |

The fast renderer retains its pan advantage after interaction support
was integrated, but the Matplotlib trace blit remains substantially faster.
The automated suite passed 808 tests, including real mouse interaction and
an isolated worker round trip in the opt-in backend.

## 2D-06 — buffered navigation (fast raster, Live mode)

The user reported a smooth 2D renderer but visible blank strips during
panning, because the previous sampling range stopped at the viewport edge
and the 280 ms settling timer restarted on every movement.

For the opt-in fast renderer with Live on, sample 25% of the visible span
beyond each x edge, clamped to the existing coordinate limits. For grid
relations/inequalities, pad y as well. Reuse the last completed buffer while
the visible span remains covered and the sample span is no more than twice
the visible span (a bounded zoom-refinement rule). Begin refilling with a
90 ms non-resetting timer when less than 5% of the visible span remains
before an unclamped buffer edge, or when zoom/coverage requires it. This
lets a request start during sustained movement instead of requiring a pause.

Keep previous valid geometry, including region paths, until a replacement
is ready. A graph request can finish during navigation when the inputs and
coverage still match; stale input revisions are discarded/cancelled. If
the viewport has moved beyond the in-flight coverage, discard that result
and schedule against the latest viewport. There is still just one isolated
worker. The sampler and IPC limits are unchanged; padded results that fail,
contain row errors, or flag underresolution retry once on the actual current
viewport. Existing valid geometry remains visible while waiting. No
extrapolation or artificial connection across discontinuities.

History and presets retain the visible request bounds, not padded worker
bounds. Analyze and calculus continue to refresh on actual viewport ranges
with the existing exact/numerical semantics. Matplotlib, Live-off plotting
and parameter animation retain existing sampling behavior.

The modest buffer trades some resolution for interaction (the implicit
fixed grid covers a wider area, not a denser grid); the existing domain
checks and warnings still apply. Fast panning beyond the coverage, a large
jump, a computation slower than the remaining buffer, or extreme zoom may
still expose blank areas temporarily. Native Windows QA is needed; this
is not a claim of unlimited precomputation or constant FPS.

```powershell
python benchmarks/graph_render.py --navigation-buffer --frames 12
```

This reports exact vs padded in-process engine timing, sample/region
counts, and a deterministic idealized 100-step pan coverage model that
assumes immediate refills; it is not a real-time interaction benchmark.

Linux in-process results (Python 3.12.16, NumPy 2.2.6, 12 measured
iterations, no worker startup or rendering):

| Workload | Visible p50 / p95 | Buffered p50 / p95 | Visible / buffered sample points |
|---|---:|---:|---:|
| Four explicit curves | 14.40 / 16.37 ms | 14.71 / 18.62 ms | 547 / 547 |
| Two explicit curves and inequality | 13.25 / 16.67 ms | 11.80 / 15.93 ms | 422 / 374 |

The inequality polygon used 133 vs 85 vertices, illustrating the grid
resolution tradeoff rather than a quality-equivalent speedup. The idealized
coverage model gave 95 reused steps and five refills after the initial
plot. All 812 tests passed (including optional PyQtGraph tests), as did
Ruff lint and formatting.

## 2D-07 — QA follow-up: calculus coverage and mixed intersections

The Windows recording showed ordinary navigation improved but large jumps
still exposed missing geometry, and the derivative overlay arrived after the
source curves. Fast Live derivative/tangent jobs now use the same bounded x
coverage rule as source curves, retaining valid prior geometry and accepting
in-flight results that still cover the current view. Underresolved padded
overlays retry once at exact bounds. Definite integral and between-curve area
shading retain actual viewport bounds; analysis also stays exact-view.
Derivative drawing uses a dashed mint line to distinguish it from solid
source curves even if a source uses the same color.

Polynomial equalities with a constant nonzero y coefficient (e.g. x-y=2)
are normalized into explicit functions for rendering, analysis and calculus.
No variable denominator or multivalued equation is silently inverted.
For remaining bounded polynomial equalities, Analyze can find exact x-axis
crossings where the solver supports them and intersections with explicit
functions by substituting y=f(x) into the polynomial. Numerical crossings
reuse bounded search and original domain guards. The original row identities
are preserved. General implicit/implicit pairs, implicit extrema, inequalities,
polar/parametric and piecewise analysis remain partial.

The previous sampling benchmark excluded process startup and IPC. Measure those
costs for the actual QA workload using:

```powershell
python benchmarks/graph_render.py --navigation-latency --frames 12
```

Linux source-mode diagnostic (3 measured iterations, not a Windows claim):

| Operation | In-process p50 | Fresh worker + IPC p50 |
|---|---:|---:|
| Plot | 9.19 ms | 589.04 ms |
| Derivative | 4.33 ms | 373.12 ms |
| Analyze | 130.67 ms | 638.13 ms |

This confirms that substantially reducing request latency requires reducing
fresh-process/import overhead, not merely improving drawing or widening the
buffer. The current isolated process, time/memory limits, and protocol remain
unchanged. A bounded reusable graph worker needs its own design, lifecycle,
fault isolation and cancellation tests. Large viewport jumps may still expose
blank areas while fresh data is computed; no fabricated extrapolation is used.

## 2D-08 — bounded reusable graph worker

Windows QA on 2D-07 (12 measured iterations) confirmed the startup bottleneck:
plot 9.23 ms in-process versus 803.33 ms fresh worker p50, derivative 5.20
versus 678.07 ms, Analyze 154.58 versus 876.10 ms.

The desktop now uses a single sequential, reusable isolated process for 2D
graph, Analyze and visual-calculus requests. The first request still incurs
process startup. Each subsequent request carries a process-local sequence and
a bounded, newline-framed versioned JSON payload; the supervisor verifies
the sequence and framing before publishing any result. This is process reuse,
not result caching or moving mathematical computation onto the GUI thread.

The existing 8/20-second request deadlines, 384 MiB memory limit, output
budgets and process-kill cancellation still apply. Idle does not mean busy.
The child is retired after 64 requests, 30 seconds idle, an invalid frame,
resource/communication failure, cancellation, leaving graphing, or shutdown.
Only graph operations are accepted by the reusable worker. Other workspaces,
including 3D, retain the single-request process mode. The frozen worker uses
the same executable with a separate command-line mode, with release smoke
coverage for two requests on one child.

Run the extended benchmark in the project environment:

```powershell
python benchmarks/graph_render.py --navigation-latency --frames 12
```

The output preserves the original in-process and fresh subprocess timing,
and adds first-request and subsequent-request timings through the actual Qt
supervisor. Warm results include mandatory recycling if the run reaches its
limit. Neither path includes painting or viewport debounce. The fresh
subprocess path excludes Qt dispatch, whereas the reusable path includes it.

Linux diagnostic (6 measured iterations, Python 3.12.16; not Windows QA):

| Operation | Fresh p50 | Warm Qt p50 / p95 | First Qt request |
|---|---:|---:|---:|
| Plot | 438.36 ms | 14.73 / 33.09 ms | 383.57 ms |
| Derivative | 446.72 ms | 5.56 / 7.29 ms | 317.86 ms |
| Analyze | 575.49 ms | 125.90 / 163.70 ms | 447.39 ms |

One retained worker PID was observed for each workload. A cold first request,
recycling or cancellation can still expose temporary gaps during large jumps.
Repeated workload measurements are not equivalent to full interactive FPS;
the 90 ms navigation refill scheduling, render cost, actual changing-function
sampling, and symbolic analysis time remain separate. Native Windows and
frozen-build validation remain required before making release claims.

A second run added actual changing viewports (each request shifts x by 0.75
world units and compares the result with the local calculation). The moving
plot median was 11.77 ms and p95 was 27.11 ms on one retained PID. The repeated
plot/derivative/Analyze warm medians were 10.42 / 4.58 / 104.61 ms,
respectively. All 831 automated tests passed, including sequence mismatch,
worker recycling, idle crash, second-request cancellation and timeout,
resource limits, and mixed fresh/reusable execution. Ruff passed as well.

### 2D-09 — Analysis inspector and navigation coordination

Windows user verification of the reusable worker (12 measured iterations):

| Operation | Fresh p50 | Retained Qt worker p50 / p95 |
|---|---:|---:|
| Plot | 798.92 ms | 10.75 / 12.87 ms |
| Derivative | 640.08 ms | 4.97 / 5.55 ms |
| Analyze | 843.61 ms | 101.56 / 102.86 ms |

Changing-view plots had a retained-worker p50 of 10.62 ms and p95 of
10.81 ms, with one PID and zero retirements. This is worker latency, not
end-to-end rendering time; the first request still takes approximately
0.6–0.8 seconds.

The new analysis inspector separates expression/pair scope, landmark kind,
and precision. Filtering the existing results also filters the markers and
does not submit another worker request. Stable row keys maintain scope
through row renumbering or unrelated visibility changes. Clicking a marker
selects its result; selecting a result reveals and pins the point. The
read-only detail field makes the full coordinate label selectable.

The inspector reports filtered counts, pending refreshes, partial results
and failures. A camera-only change no longer cancels an in-flight analysis
in the buffered fast renderer. The completed response is cropped to the
current x range, then refreshed if its coverage is insufficient. Source
edits still invalidate old results. Filters are a display operation, not
targeted mathematical computation: existing numerical, unsupported-input
and result-budget limitations still apply. No new numerical algorithm,
protocol change, or dependency is introduced by this slice.

Regression coverage exercises local filters, stable source identities,
marker selection and moving the viewport while analysis is active. Native
Windows interaction QA remains required.

### 2D-10 / 2D-11 — Exact landmark coverage and viewport fitting

The solver now recognizes selected repeated factors, positive bounded powers,
absolute-value zero sets and single affine exponential/logarithmic equations.
This recovers some tangencies without searching for small floating-point
residuals. A constant multiple of an absolute value plus a constant also
provides strict extrema at isolated zeros in the interior of its domain.
The original function guards and full-equation checks remain active.

For small rational implicit equations, the engine can solve line/conic
systems, conic pairs whose quadratic terms eliminate to a line, and pairs
with only x², y² and constant terms. It verifies both original equations,
preserves distinct ordinates at the same x, and rejects coincident/shared
components. Regular conic horizontal tangents are classified from
y'' = -P_xx/P_y only when that derivative has a definite nonzero sign.
The implicit system budget is 16 per analysis phase, degree at most two,
with bounded rational coefficients. General conic pairs, higher-degree
systems, singularities and unresolved numerical tangencies are not guaranteed;
the analysis remains explicitly partial. No new library or wire format.

Both renderers now use the same visible-segment clipping for Fit Y. Previously
the percentile fit could ignore a segment traversing the entire visible x
range without a sampled vertex inside it. The revised fit includes actual
boundary intersections and never connects independent runs.

Linux engine diagnostic, 8 warm repetitions, x range [-5, 5] (not UI FPS or
Windows worker latency; run during regression testing):

| Workload | Prior median | Updated median | Prior / updated landmarks |
|---|---:|---:|---:|
| sin, circle, parabola, line | 126.95 ms | 141.92 ms | 21 / 23 |
| two circles and vertical line | 14.03 ms | 38.53 ms | 5 / 14 |
| squared exponential, zero, absolute value | 49.64 ms | 50.29 ms | 7 / 10 |

The extra analysis work is intentional; plotting/trace do not call the new
solver. Keep the existing worker and renderer benchmarks as separate
regression gates. The fast renderer remains opt-in pending native Windows
validation and packaging qualification.

Final Linux offscreen diagnostic (Qt 6.8.3, Python 3.12.16, NumPy 2.3.5,
Matplotlib 3.10.8; these differ from the pinned Windows numerical versions):
6 navigation iterations, 20 render iterations.

| Workload | Warm worker p50 / p95 |
|---|---:|
| Plot | 8.85 / 9.35 ms |
| Derivative | 6.39 / 22.75 ms |
| Analyze | 106.21 / 118.69 ms |
| Moving plot | 9.36 / 10.52 ms |

One retained PID and no retirements per workload.

| Rendering | Matplotlib p50 / p95 | Fast Qt p50 / p95 |
|---|---:|---:|
| Pan, no overlays | 26.14 / 28.37 ms | 18.19 / 21.34 ms |
| Pan, overlays | 28.97 / 35.10 ms | 16.07 / 18.34 ms |
| Trace, no overlays | 3.04 / 4.73 ms | 14.75 / 16.15 ms |
| Trace, overlays | 2.66 / 5.02 ms | 14.60 / 15.79 ms |

The fast canvas still has a trace disadvantage versus Matplotlib's blitted
pin, and the offscreen timings do not establish native Windows frame rates.
841 non-release tests passed, then the extra implicit-pair UI regression
and 3 separate release checks passed (845 distinct tests). The binary icon
and icon-dependent smoke checks were unavailable in the text-only checkout;
native Windows and frozen-build qualification are still required.

### 2D final acceptance — Windows source QA and production configuration

The user verified the complete graphing feature set with Windows 11, Python
3.12.10, Qt 6.8.3, NumPy 2.2.6, Matplotlib 3.10.3 and 1.25 device-pixel ratio.

| Worker operation (12 iterations) | Fresh p50 | Warm p50 / p95 |
|---|---:|---:|
| Plot | 882.91 ms | 11.02 / 11.40 ms |
| Derivative | 674.54 ms | 5.14 / 5.66 ms |
| Analyze | 1052.16 ms | 114.02 / 130.36 ms |
| Moving plot | — | 10.97 / 11.46 ms |

All workloads retained one child with no retirements.

| 60-iteration rendering workload | Matplotlib p50 / p95 | Fast Qt p50 / p95 |
|---|---:|---:|
| Pan, no overlays | 28.97 / 31.10 ms | 10.33 / 11.14 ms |
| Pan, overlays | 30.58 / 32.51 ms | 11.25 / 12.11 ms |
| Trace, no overlays | 5.37 / 9.10 ms | 8.77 / 9.09 ms |
| Trace, overlays | 5.37 / 5.97 ms | 9.20 / 9.62 ms |

The fast Qt renderer is now the normal desktop startup configuration and a
pinned runtime dependency. Matplotlib remains available via
MATHFORGE_GRAPH_RENDERER=matplotlib and on initialization failure. The Windows
packaging verifier now exercises both renderers in separate smoke processes,
rejecting silent fallback in the fast smoke run. The worker remains separate
from Qt/pyqtgraph. No 3D backend policy change.

These source results justify the default change but are not frozen-build
qualification. Both source GUI smoke paths passed all 15 checks in Linux
offscreen mode using a test-only in-memory icon (the actual binary icon was
not available in the text snapshot). The native Windows installer and
frozen bundle still require their existing release workflow before shipping.
