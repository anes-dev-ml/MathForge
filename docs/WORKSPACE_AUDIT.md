# Mathematical workspace audit — first pass

Scope: desktop request capture and result invalidation, typed application
boundary, exact/numeric engines and existing tests. Not a proof of completeness
or a security audit. Graphing correctness/performance is tracked separately.

## Verified findings and first fixes

| Layer | Finding | Resolution |
|---|---|---|
| Equations | The equation editor rejected notation such as `2x=6` and `2(x+1)=6` although the algebra editor accepts implicit multiplication. | Apply the existing syntax-only adapter to each side using only declared variables; preserve the bounded QQ polynomial parser. Enforce the documented 512-character total equation budget in the direct engine as well as the worker. |
| Calculus | `d²/dx² abs(x)` returned `2*DiracDelta(x)` as an exact ordinary derivative. | Preserve an unevaluated classical derivative with a distribution-specific explanation; do not silently treat it as zero at the cusp. |
| Calculus | `integral abs(x) dx` returned a conditional Piecewise primitive without the arbitrary constant. | Keep the conditional status and add C to the closed-form primitive, with valid-interval guidance. |
| Calculus | Derivatives of simplified inputs such as `x/x` and `sqrt(x)^2` hid original restrictions in a generic note. | Expose up to four recorded original conditions; distinguish these from a complete differentiability-domain proof. |

No new dependencies, changes to the worker wire schema, or graph-renderer
modifications in this slice.

## Initial survey and follow-up priorities

| Workspace | Current design | Next review priority |
|---|---|---|
| Calculator/scientific | Bounded AST arithmetic and isolated scientific evaluation | Exact/approximate display and reusable input notation, large-number UX |
| Algebra | Rational polynomial operations, degree/term/coefficient budgets | Domain-preserving rational-expression support; richer simplification and operation-specific guidance |
| Calculus | Real single-variable operations, supervised limits and continuity checks | Domain reporting, improper integrals, classical nonsmooth behavior, real antiderivative verification, educational derivation steps |
| Equations | Polynomial roots and rational linear systems with declared variables | Structured root display, multiplicity and free-variable presentation; nonlinear/transcendental solving is a separate scope |
| Linear algebra | Rational matrix grids, exact matrix operations and bounded eigenspaces | Matrix interaction, result formats and verification of difficult eigenspaces |
| Advanced | Taylor, finite sequences/sums, vectors, exact complex arithmetic, combinatorics/statistics and numerical brackets | Per-operation examples, validation, numeric error/precision messaging and output structure |
| Storage/history | Typed versioned request/result persistence; workspace drafts | Restore consistency, export/backup and migration review |

The existing regression suite covers ordinary arithmetic, matrix operations,
free variables, exact root sets, worker cancellation, resource limits and
request round trips. No claim is made that the unaudited edge cases in these
sections are correct. Review the expanded cases in small independent slices,
with regression tests before increasing symbolic coverage.

## Performance baseline

Run in the installed project environment (no GUI required):

```powershell
python benchmarks/math_workspaces.py --frames 6
```

The benchmark checks fresh-worker responses against the local calculation.
It reports p50/p95 for calculation plus formatting in-process and for a fresh
subprocess including startup and IPC. Arithmetic is synchronous and has no
fresh-worker measurement.

Linux source diagnostic, 3 measured requests per workload, concurrent with
the tail of regression testing (not native Windows or a strict comparison):

| Workload | In-process p50 | Fresh worker p50 |
|---|---:|---:|
| Arithmetic | 0.06 ms | — |
| Scientific | 0.62 ms | 418.06 ms |
| Algebra factor | 2.56 ms | 482.44 ms |
| Calculus derivative | 1.45 ms | 549.26 ms |
| Calculus antiderivative | 15.18 ms | 528.02 ms |
| Calculus limit | 0.86 ms | 621.65 ms |
| Equations | 2.60 ms | 468.30 ms |
| Matrix determinant | 0.27 ms | 423.71 ms |
| Advanced statistics | 0.25 ms | 392.38 ms |

This suggests process startup is again the dominant cost for these small
representative workloads. Expensive symbolic operations still need isolation,
timeouts and memory caps. Do not move them to the GUI thread or extend the
graph worker protocol indiscriminately. Measure on native Windows before
deciding whether to generalize the retained worker to other operations.

## Calculator reference workspace — UI milestone 1

The Calculator is the reference for subsequent workspace refinements. Preserve
the existing dark/gold palette, native Qt controls, navigation and exact result
semantics. Do not replace the graph renderers or the Library.

- Place the expression and primary action first, then the result, then the
  optional keypad. Keep the keypad's existing syntax insertion and compact
  height behavior.
- Bound the Calculator content width to 1120 logical pixels. At a body width
  of 820 logical pixels or more, show recent calculations on the right; below
  that width, stack them underneath. Use the actual available workspace width,
  not the monitor resolution.
- Use the existing local history store, filtered to arithmetic and scientific
  calculations. Show at most six records, newest first. Selecting a record and
  choosing Use expression restores inputs without calculating or recording.
  The Library remains the full history manager.
- Keep the rest of the workspaces on their current layout. Their operation
  controls and mathematical behavior will be reviewed in separate slices.

Manual acceptance on Windows: check wide and compact sizes (including 760 ×
480), sidebar collapse, keyboard focus, keypad insertion, exact/decimal results,
copy and reuse, history restore, disabled recording, and switching to and back
from other workspaces. Check long expressions and high-DPI displays. This is
a layout/reference milestone, not a natural-math editor or a symbolic engine
expansion. Those changes need separate correctness and performance reviews.

## Shared mathematical editor — UI milestone 2

Keep a native, keyboard-editable expression as the source of truth. The
typeset preview is syntax-only, derived from the bounded parser, and does not
claim validity in the mathematical domain. The preview removes unnecessary
parentheses while preserving operator precedence and the grouping of powers,
unary signs, subtraction and fractions. The editor accepts the unambiguous
shorthand `²`, `³`, `√(...)` and `·` (square root still needs parentheses;
use explicit powers for longer or chained exponents). Arithmetic shorthand
is normalized before the legacy arithmetic request; symbolic workspaces
already use the syntax adapter. The equation engine also uses this adapter
for each declared polynomial side. Graph input is unchanged.

- Calculator, Algebra and Calculus share a compact insertion toolbar. It
  exposes variables and functions only where the current editor grammar
  supports them. Native undo, selection, focus and text input are preserved.
  Ctrl+Space advances to the next empty template field; Tab keeps its usual
  focus-navigation behavior.
- Preview clears immediately after an edit, debounces syntax rendering and
  displays parser errors. Its viewport grows for tall fractions within a
  bounded 144-pixel height; wide/tall formulas remain scrollable.
- Results offer a Text/Formula switch whenever typesetting is available.
  The choice is retained in the current window, does not recalculate or
  duplicate history, and resets the result height on input edits. The
  typeset result viewport can expand up to 240 logical pixels.
- MathText's bounded glyph-coverage raster is copied directly into Qt rather
  than round-tripping through a figure and PNG. No new dependency, no
  changes to calculation semantics or the wire or storage schemas.

Linux offscreen diagnostic, 60 render calls per workload, warm font setup
(same process, pre-change renderer then new renderer; not end-to-end latency):

| Workload | Previous p50 / p95 | Direct raster p50 / p95 |
|---|---:|---:|
| Four repeated formulas | 13.74 / 25.44 ms | 0.05 / 0.13 ms |
| Sixty changing fractions | 13.89 / 25.43 ms | 6.68 / 9.46 ms |

Manual Windows QA: type or paste the shorthand, select and wrap a term,
fill a fraction with Ctrl+Space, verify Algebra and Calculus context
menus, compare text and formula results, and resize to 760 × 480. Check
large results at 125% and 150% display scaling. A fully editable two-
dimensional formula tree (with cursor navigation within visual fractions,
radicals and matrices) is intentionally not introduced in this slice;
evaluate that separately if needed.

## Algebra dedicated workspace — UI milestone 3

Algebra now has a compact operation selector, operation-specific guidance and
explicit examples, shared math input tools, a bounded workspace width, and
exact result reuse. Substitution exposes a variable and rational value only
when selected; changing any input invalidates output. Result reuse is disabled
for conditional rational results because loading the simplified expression
alone would discard its original domain. Copy and Copy LaTeX copy the expression
only, with explicit tooltip guidance; domain conditions are separately selectable
and retained in history.

Existing Simplify, Expand and Factor preserve bounded polynomial semantics
over rational coefficients. Rational simplify is a separate operation. It
uses bounded numerator/denominator polynomials, exact GCD cancellation, and
records nonzero requirements for each divisor and nonpositive power before
cancellation. Thus x/x is 1 only where x is nonzero; 0/x is still undefined at
x=0; nested divisions retain all inner restrictions. Conditions are expressed
as polynomial nonzero tests, not solved root sets. If their representation
exceeds its budget, the operation reports a limit rather than truncating them.
Substitute accepts one exact rational numeric expression and leaves other
variables intact. No arbitrary symbolic parsing or general transcendental
simplification is added. Both operations run in the existing isolated worker.

The worker protocol advances to v16 for the two new operation identifiers.
Saved requests for these operations use document v8 with no new database
columns; legacy and v1–v7 readers remain frozen. All earlier saved requests
retain their versions. Current preview databases can save and restore the
new requests; older builds cannot decode those particular v8 documents.
No new dependencies or graph renderer changes.

Manual Windows QA: switch all five operations, load an example without
automatically calculating, test (x^2-1)/(x-1), x/x, 1/(1/x), 1/(x-x), and
substitute x=1/2 into x^2+y. Verify the conditional result note, copy
tooltips, exact-result reuse, presets and history restore, and compact
window behavior.

## Calculus dedicated workspace — UI milestone 4

Calculus exposes seven operation buttons, contextual examples and controls,
shared math input and a bounded workspace. The selected operation determines
required inputs; changing inputs invalidates the previous result. Limits at
infinity hide the direction control. The Add to graph action transfers the
original expression (renaming the selected variable to x), preserves existing
curves, and honors the graph's Live setting. It does not transfer derivative
or integral results automatically.

Derivative at a point checks the original function's real domain and finite
value, both real approaches, and equality of finite difference-quotient
limits. It supports first order only; cusps and excluded points cannot be
reported as ordinary derivatives. Symbolic derivatives containing sign terms
are conditional, since sign(0) need not be a valid classical derivative.

Numerical definite integration uses shared strict SymPy quadrature, only on
a verified continuous finite closed interval. It is explicitly approximate
and the 20-digit working result is not a certified error bound. Improper
integration and general step-by-step derivations remain outside this slice.
No new dependencies or renderer changes.

Worker protocol v17 and saved-request document v9 introduce the two new
operation identifiers. Earlier readers and request versions are preserved;
older builds cannot restore the new v9 requests.

Manual QA: load each operation's example, differentiate x^3 at 2, test abs(x)
and x/x at 0, evaluate the numerical integral exp(-x^2) on [0,1], reverse
the bounds, and test 1/x on [-1,1]. Check history/preset restore, zoomed
Windows display and narrow windows, and transfer sin(t)+t^2 into an existing
graph without replacing other curves.

## Equations dedicated workspace — UI milestone 5

Equations now offers visible Polynomial, Rational and Linear system choices
with explicit examples, contextual variables and solution domain, shared
syntax preview for single equations, and a multiline system editor with
equation count. Single-equation and system variable drafts stay separate;
a new system defaults to x,y. Invalid variable declarations disable Solve
with guidance. Result headings distinguish no solutions, identities, and
unique or infinitely-many linear solutions. System tuples retain their
declared variable order, list free parameters, and verify exact substitution.

Rational equation solving uses the existing bounded rational parser with
structured nonzero polynomial guards, not stringified conditions. The
numerator of the reduced difference is solved exactly after removing every
factor shared with a guard (using squarefree parts and polynomial GCD).
Identities return the real/complex universe minus all excluded roots.
Variable powers of zero preserve the rational parser's original nonzero
base requirement. Polynomial mode keeps its previous grammar; it does not
silently switch to rational or transcendental solving.

After a successful exact solve, real polynomial equations can transfer their
left-minus-right residual to 2D graphing; roots are the zero crossings or
touches. Real linear systems with declared x,y can transfer each original
relation. The graph transfer preflights capacity, preserves existing rows,
and honors Live. Complex, rational, and three-variable systems stay in the
solver to avoid giving a misleading visualization. Graph geometry remains
approximate and is not a substitute for exact solving.

The worker protocol advances to v18 and only new rational equation requests
use saved document v10; earlier request formats remain unchanged. No new
dependencies or renderer changes. General transcendental, nonlinear system,
inequality and step-by-step proof support remain future work.

Manual Windows QA: select modes and examples, solve x^2+1=0 in both domains,
test 1/x=2, x/x=1, (x^2-1)/(x-1)=2, an inconsistent system and one with a
free variable. Verify syntax preview, saved history and presets, domain edits,
narrow window layout, and graph transfer without replacing existing curves.

## Linear algebra workbench — UI milestone 6

Operations are grouped into Arithmetic, Properties, Spaces / spectrum and
Solve / factor. Visible contextual controls, examples and live dimension
checks prevent incompatible operations before launching a worker. Matrix
editors retain overlapping cells when resized, expose dimensions, support
exact TSV/CSV/whitespace clipboard import (atomic validation), clipboard
export, zero and identity fills, input transpose and A/B swap. Editors stack
at narrow widths. The existing 6 × 6 input and 4 × 4 eigen operation limits
remain in place.

New exact operations: trace, positive integer matrix powers 1–10,
characteristic polynomial, null/column/row-space bases, rectangular AX=B
with multiple right-hand sides, and pivoted square LU decomposition. Basis
vectors are columns for null/column space and rows for row space; an empty
basis represents dimension zero. AX=B distinguishes unique, inconsistent
and parametric families, with exact residual verification for consistent
results. LU verifies PA=LU, and inverse verifies A times its inverse equals
identity. Matrix powers use true matrix multiplication, not entrywise powers.

An explicit, bounded rational-cell payload in worker protocol v19 provides
a read-only matrix grid, TSV copy and exact input reuse without parsing
SymPy's rendered text. Only nonempty rational matrices can transfer; cells
must also meet the original literal, per-cell and rational bit budgets.
Oversized, symbolic, scalar and multi-matrix outputs remain readable and
copyable as text/LaTeX but cannot silently replace input cells. Result
selection is cleared when any relevant input changes. History and presets
continue to store inputs and results as before; only new matrix operations
use document v11, and earlier request versions remain frozen. No new
dependencies or graph renderer changes.

Windows QA: test rectangular multiplication and invalid dimensions, import
a tab-separated fractional matrix, copy and reuse an inverse then multiply
to recover identity, solve AX=B for unique/parametric/inconsistent systems,
verify trace/power/RREF/subspace bases, use LU with a zero leading pivot,
restore power history/presets, and resize with 6 × 6 editors.

## Advanced mathematics workbench — UI milestone 7

Advanced operations are grouped into Series, Numerical, Vectors, Complex and
Statistics. Operation-specific input labels, examples, help and required-field
validation replace the generic dropdown workflow. Paired vector/data inputs
use two fields while preserving the existing semicolon-separated storage
format. Function-based operations use the shared mathematical input preview.
Exact named results distinguish sample/population variance, regression
coefficients and complex polar components. Taylor and interpolation can send
supported real expressions to 2D graphing without replacing existing curves.

New operations: vector normalization/projection/angle, complex conjugate and
polar form, sample statistics, linear least-squares regression, binomial PMF
and CDF, and exact polynomial interpolation. Explicit domain and size budgets
bound expensive requests. Regression requires nonconstant x; R² is undefined
for constant y. Zero vectors have no direction, and zero has no polar angle.
Bisection remains an approximate root procedure, not a certificate. General
distribution support and step-by-step explanations are out of scope. New
operation IDs use worker protocol v20 and saved document v12; historical
operation tables remain frozen. No additional dependencies or renderer changes.

Matrix editing now uses a dedicated item delegate with centered text, compact
vertical padding and 44 logical-pixel rows rather than inheriting large
expression-field padding. Tests exercise the actual editor geometry and commit.

Windows QA: edit fractional and signed matrix cells at 125% scaling; test
Enter/Tab/focus changes and 6 × 6 tables. Exercise examples in each Advanced
group, paired inputs, invalid domains and exact results. Compare sample and
population variance; test constant-data regression; save/restore a paired
operation; transfer a Taylor approximation or interpolating polynomial and
check the existing graph remains intact.

## 3D graphing — milestone 8A.1: shared scene and multiple surfaces

The workspace supports up to four explicit z=f(x,y) surfaces with independent
color, visibility, wireframe and opacity. The expression panel is scrollable
and collapsible; X/Y bounds are collapsible and shared by the entire scene.
Editing a surface invalidates only that row; changing bounds invalidates
all rows. The first expression remains a permanent input slot; other rows
can be removed. Plot samples missing meshes sequentially through the existing
bounded isolated worker. Invalid rows do not suppress successful rows and
cancelling stops the remaining queue. No history entry is made by scene plots.

Both GPU and Matplotlib backends consume keyed SurfaceLayer objects and
retain unchanged artists. Layers share world X/Y bounds and Z range rather
than independently normalizing heights. Fit Z uses visible sampled layers;
manually applied Z limits survive edits and subsequent plots. Camera remains
unchanged except on explicit reset or GPU fallback. Fallback restores all
layer settings and meshes. GPU and raster transparency use approximate
compositing, not exact depth-sorted transparency for intersecting surfaces.

The existing 65x65 domain-masked sampler and v20 worker protocol are unchanged.
Four surfaces have at most 16,900 sampled vertices. No dependency or schema
changes. Live plotting, adjustable resolution and persisted scene presets
remain subsequent slices, along with analysis, parameter animation and general
3D geometry.

Windows QA: plot x^2+y^2 and 4; set colors, opacity and wireframe independently
while rotating. Add sqrt(9-x^2-y^2) and invalid x^y; confirm valid surfaces
remain. Hide/remove a layer, fit Z, apply manual Z, edit another expression
and cancel a multi-row plot. Confirm remaining geometry and camera survive.
At 125% scaling, verify the expression list and collapsible bounds panel.

Measure GPU frame swaps with the same 15-second camera orbit:
```powershell
python benchmarks/gpu_surface_preview.py
python benchmarks/gpu_surface_preview.py --extra-expression "x^2+y^2" --extra-expression "4" --extra-expression "sqrt(9-x^2-y^2)"
```
Local sampling and CPU-side scene setup are reported separately from frame swaps.
The benchmark excludes application worker IPC latency.

## 3D graphing — milestone 8A.2: quality, live updates and scene presets

The maintainer measured 60.02 FPS (one surface) and 59.98 FPS (four surfaces)
at 65×65 on AMD Radeon graphics, with 3.27/8.07 ms sampling and 10.41/31.21 ms
CPU-side scene setup respectively. These are preview frame swaps, not full
application latency. The default stays 65×65; selectable 129 and 257 grids
have respectively 16,641 and 66,049 vertices per surface. Protocol v21
validates the three permitted sizes and existing byte limit; no unbounded
resolution input. Both renderers receive the same numeric geometry.

The existing bounded reusable graph process now accepts explicit surface
sampling requests. Live is opt-in, activates after a 250 ms quiet period,
samples missing meshes only, and stops when leaving the workspace. Editing
is locked during a sampling batch; this is not continuous parameter animation.
The normal Plot and Cancel actions remain available.

V2 document v13 stores a validated scene: up to four expressions with styles,
visibility, opacity, shared bounds, quality and manual Z limits. No database
schema migration is necessary. Older document encodings are unchanged.
Restoration clears sampled geometry and disables Live; users explicitly plot
again. Geometry, camera orientation and automatic history are not persisted.

Windows QA: run the app with the GPU environment flag and repeat on raster.
Enable Live, edit one row, change quality, navigate away before the debounce,
then return. Save a scene with distinct styles, a hidden layer and manual Z
limits; reopen from Library and plot. Confirm cancellation, invalid input,
camera interaction and other saved workspaces still work. At larger resolutions
measure native frame swaps and memory; do not assume 60 FPS for High quality.

```powershell
python benchmarks/gpu_surface_preview.py --size 129 --extra-expression "x^2+y^2" --extra-expression "4"
python benchmarks/gpu_surface_preview.py --size 257 --extra-expression "x^2+y^2" --extra-expression "4"
```

Next: parameter bindings and surface analysis, with independent correctness
tests and rendering overlays. General implicit/parametric geometry remains
separate.

## 3D graphing — milestone 8B: parameter bindings and sampled analysis

On the maintainer's AMD Radeon GPU, three explicit surfaces maintained
59.97 FPS at 129×129 (49,923 vertices) and 59.96 FPS at 257×257 (198,147
vertices). CPU-side scene setup increased from 118.30 ms to 534.05 ms.
Camera frame swaps therefore must not be equated with animated geometry FPS.

Protocol v22 carries a bounded tuple of three integer tenths, interpreted as
numeric constants in the original AST. Shared values default to (1,1,0);
each row can copy shared values into independent bindings. Only dependent
rows are invalidated. The new v14 scene format saves non-default shared
values and independent bindings; default scenes retain the v13 shape.
Playback reuses the 2D animation settings dialog and schedules the next frame
only after the previous sampling batch completes. Pause, navigation, cancelled
or invalid sampling stop playback. Playback settings are session-local.

Analyze operates exclusively on validated sampled geometry. A point probe
interpolates the same diagonal used for rendered triangles. X/Y/Z plane
sections and pairwise explicit surface intersections use edge crossings of
valid triangles; shared-grid intersection requires both cell masks. Entire
coincident triangles and isolated point contacts are not reported as curves.
These are approximate, bounded, resolution-dependent results, not certified
symbolic solutions. Overlays are refreshed after each sampling batch; camera
changes do not resample. No analytic derivative or implicit surface support
is claimed. Manual analysis may include geometry outside the current Z range;
renderers apply their existing view clipping policy.

Windows acceptance:
- Plot a*x^2+b*y^2+c and a*sin(x)*cos(y)+c, enable Live, change a; make the
  second row independent, change its a, save and restore. Reset and play.
- Probe x=1,y=2 on x^2+y^2 (approx. 5); section at x=1 and z=4.
- Intersect x^2+y^2 and 4 (approx. circle of radius 2); compare 65/129/257.
- Check 1/x vs 0 never crosses the omitted pole, coincident surfaces report
  omitted patches, and overlays disappear on invalidation or hiding a row.
- Verify camera and Z clipping on both renderers, and pause during playback.

```powershell
python benchmarks/gpu_surface_preview.py --size 129 --expression "x^2+y^2" --extra-expression "4" --intersection
python benchmarks/gpu_surface_preview.py --size 257 --expression "x^2+y^2" --extra-expression "4" --intersection
```

## 3D graphing — milestone 8C: focused panels and symbolic calculus

The maintainer measured 59.98/60.03 FPS for two surfaces with intersection
overlays at 129/257, respectively. Intersection setup took 17.08/27.24 ms;
scene setup took 87.06/363.95 ms. These are camera frame rates, not live mesh
rebuild rates.

The workspace now has five dedicated control pages. The selected page scrolls
independently, while Live, Plot and Save stay in the footer. Analyze is also
accessible from the canvas toolbar. Parameters and view options no longer
consume expression-list height. Existing scene persistence is unchanged.

Protocol v23 adds a worker-based surface calculus request and typed numerical
overlay data. The symbolic parser reuses restricted AST validation and checks
original domain guards before computing derivatives. The Hessian test is
local, not a global optimization guarantee. Boundary rejection is deliberately
conservative, and only nonsingular quadratics get a stationary candidate.
Overlay geometry is numerical and bounded to the sampling and view ranges;
vectors are visually scaled. Mesh analysis and calculus overlays are mutually
exclusive. The existing renderers and optional GPU dependency are unchanged.

Windows acceptance:
- At 125% DPI and smaller windows, add four expressions and switch between
  all five pages. Check that Plot and Save remain reachable, controls can be
  hidden, and the camera stays unchanged.
- Plot x^2+y^2, calculate at (1,2): gradient (2,4), Hessian 2I,
  tangent z=2x+4y-5. Toggle tangent, gradient and normal; reduce source opacity
  if needed. Change Z bounds, hide a source and change parameters.
- At (0,0), x^2+y^2 reports a minimum, x^2-y^2 a saddle, -x^2-y^2 a maximum,
  and x^4+y^4 an inconclusive Hessian test. abs(x) at x=0 is rejected.
- Check independent parameter values, scene save/restore, and cancellation.
- Validate both raster and GPU canvases on native Windows.

## 3D graphing — milestone 8D: implicit surfaces

Separate bounded marching tetrahedra extract F(x,y,z)=0 from a shared volume
grid (33³/49³/65³), using the original restricted AST and interval domain
guards for crossing cubes. Six conforming tetrahedra per cube, canonical
edge vertices and consistent face winding allow closed sphere/torus meshes
without seam cracks. A 28,000 vertex and 50,000 triangle cap bounds complex
geometry; no new dependencies. Samples and JSON transport run in the existing
cancellable worker (protocol v24). Existing explicit height geometry retains
the old resolution and rendering path.

The raster and GPU adapters accept triangle meshes alongside height quads.
The GPU clips individual triangles rather than paired height triangles.
Mixed or implicit scenes use equal world-unit scaling for meshes, axes and
overlays in both renderers; explicit-only aspect behavior is unchanged.
X/Y/Z sections use the rendered mesh; single-valued probes, general surface
intersections and explicit symbolic derivatives are not claimed for implicit
geometry. Sign-change sampling can miss small features, isolated tangencies,
non-sign-changing level sets, coincident regions and exact boundary contacts.
This is an approximation, not global continuity certification.

Independent sampling Z bounds default to −5..5; displayed Z remains a camera
range. Scene documents v15 preserve implicit expressions and their volume
bounds. Older explicit documents v13/v14 are unchanged.

Local source-only sphere sampling and protocol smoke (one run, not a native
GPU performance claim):
- 33³: 2,234 vertices / 4,464 triangles; 25 ms sampling.
- 49³: 5,210 vertices / 10,416 triangles; 34 ms sampling.
- 65³: 9,206 vertices / 18,408 triangles; 70 ms sampling, 95 ms encode,
  30 ms decode, 698 KB response.
Topology oracles verify Euler characteristics 2 and 0 for closed sphere
and torus respectively, with exactly two incident triangles per edge.

Windows acceptance:
- Plot x^2+y^2+z^2=4 (closed sphere), x^2+y^2=4 (vertical cylinder),
  x=0 (plane), and (x^2+y^2+z^2+3)^2=16*(x^2+y^2) (torus).
- Combine a sphere and explicit height function 1; change styles, zoom and
  rotate. Select Analyze > Z level, and check unsupported tools explain
  why they require explicit heights.
- Plot x^2+y^2+z^2=a^2, adjust parameter a, set independent values, save and
  restore. Change sampling Z bounds; compare with displayed Z limits.
- 1/x=0 must not create a plane at the pole. Try a complex high-frequency
  equation at High quality; a bounded error is acceptable.
- Run native GPU previews at different qualities:
  python benchmarks/gpu_surface_preview.py --size 129 --expression "x^2+y^2+z^2=4" --section-z 0
  python benchmarks/gpu_surface_preview.py --size 257 --expression "(x^2+y^2+z^2+3)^2=16*(x^2+y^2)" --extra-expression "1"

## 3D graphing — milestone 8E: parametric geometry and measurement

Native AMD Radeon Windows preview from milestone 8D maintained 60.00 FPS
(49³ sphere), 59.54 FPS (65³ sphere), and 59.99 FPS (65³ torus + 257²
height plane). Sampling / scene setup were 38.81/23.59 ms, 64.88/48.39 ms,
and 109.62/245.15 ms respectively. These camera frame rates are not live
geometry rebuilding rates.

3D parametric expressions use a row-local domain:
- param(x(u,v),y(u,v),z(u,v),u_min,u_max,v_min,v_max)
- curve(x(t),y(t),z(t),t_min,t_max)

The restricted math input and interval evaluator validate all three coordinates
on a uniform parameter grid. Domain guards reject cells crossing unresolved
arithmetic/function domains. X/Y clipping omits entire cells/segments with
out-of-bounds points; Z clipping remains a view operation. Resolutions are
65²/97²/129² for surfaces and 257/513/1025 for curves. Indexed geometry is
bounded, transported by protocol v25 and rendered using the shared triangle
or line adapter. Scene v16 marks parametric rows without changing older
scene formats. Per-row parameter ranges are embedded in expressions; a/b/c
apply to coordinate expressions, not domain bounds. No new dependencies.

Measure geometry sums resolved triangle areas or segment lengths. Area counts
overlapping parameterizations with multiplicity and includes geometric pieces
hidden only by display Z clipping. Cross-sections of parametric surfaces and
plane-crossing markers for paths reuse the existing overlay architecture.
Sampling is approximate: parameter seams are not welded, high-frequency
features, tangencies and singular boundary domains may be missed. General
implicit/parametric pairwise intersections and symbolic parametric calculus
remain outside V2. The existing implicit and height samplers remain separate.

Windows acceptance:
- Select Möbius strip, helicoid and parametric torus examples. Rotate and
  toggle wireframe. Plot helix and trefoil; use color, opacity, visibility.
- Test curve(a*cos(t),sin(t),t/2,0,4*pi), change a, and restore a mixed scene.
- Measure a helix (length ≈ 14.05 for the default helix); measure a parametric
  torus (area ≈ 78.96). Try Z level = 1 on helix for one point crossing.
- Plot curve(t,1/t,0,-2,2); the pole must not be joined across t=0.
- Test native GPU preview on Windows:
  python benchmarks/gpu_surface_preview.py --size 257 --expression "param((2+cos(v))*cos(u),(2+cos(v))*sin(u),sin(v),0,2*pi,0,2*pi)" --extra-expression "curve(cos(t),sin(t),t/2,0,4*pi)"
  python benchmarks/gpu_surface_preview.py --size 129 --expression "param(v*cos(u),v*sin(u),u/2,-2*pi,2*pi,-2,2)" --section-z 0

Next: feature freeze for V2, application-wide verification, accessibility,
performance regression and release packaging.


## Milestone 9 — first educational vertical slices

The transient explanation flag and structured result use worker protocol v26.
The saved-document schema is deliberately unchanged. The UI requests derivations
only after a successful calculation; it keeps the original answer on failure,
timeout or cancellation and caches the returned explanation in the current
workspace draft. The step viewer renders only the selected formula.

Adapters cover recursive differentiation, a whitelist of SymPy 1.14 manual
integration rules, checked finite direct-substitution and L’Hôpital limits,
linear/quadratic polynomial and rational equations, and exact Gauss–Jordan row
operations for systems/RREF/rank/inverses. Rational identities and unsupported
branches are declined. Symbolic equivalence is checked under original domain
conditions, not a complete domain proof. Additional algebra, integration
techniques, matrix operations and advanced adapters remain follow-up work.

Quality checks include rule examples, unsupported fallback, transport budgets,
legacy persistence compatibility and an actual Qt worker/viewer round trip.
Native Windows manual QA and benchmark are required before promotion.
