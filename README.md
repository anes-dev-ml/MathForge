# MathForge

A Windows-first, fully offline mathematical workstation.

Licensed under the [GNU General Public License v3.0 only](LICENSE) (GPL-3.0-only).
Copyright (C) 2026–2027 MathForge contributors.

See the [changelog](CHANGELOG.md) for version-specific changes.

The desktop workstation supports rational arithmetic, symbolic polynomial
operations, calculus, equation solving, linear algebra, interactive graphs, advanced mathematics and offline typeset results.

See [the project blueprint](docs/PROJECT_BLUEPRINT.md) for the architecture,
design direction, planned features, and contribution workflow.

## Install MathForge on Windows (64-bit)

Download the latest published Windows installer or portable ZIP from
[Releases](https://github.com/anes-dev-ml/MathForge/releases). The repository
may contain newer features than the latest published build.

- **Installer:** `MathForge-<version>-windows-x64-setup.exe`. Installs for the current
  user without administrator rights and adds a Start menu shortcut.
- **Portable:** extract the entire ZIP, then run `MathForge.exe`. Keep the
  `_internal` and `worker` directories together with the executable.
- Both include the Python runtime, Qt, mathematical engine, fonts and worker.
  No Python installation or internet connection is required to run the app.
- This release is unsigned. Check the origin and SHA-256 checksums before running
  it; Windows may display a reputation warning.
- History/preferences remain in the per-user local data directory, including
  when using the portable distribution; uninstall does not delete these files.

See [Windows release instructions](packaging/RELEASE.md) for building,
verification, publishing and known limits.

## Run locally on Windows

Install Python 3.12 (64-bit). From the repository root, open PowerShell:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m mathforge
```

This uses the virtual environment directly, so PowerShell activation is
not required. Installation needs internet access to retrieve dependencies.
The installed app does not use network services.

### Exact arithmetic

- Type an expression and press **Enter**, **Ctrl+Enter** or **Calculate**.
- Copy the exact result, clear the field, or use **Ctrl+L** to refocus it.
- Supports integer and ordinary decimal literals, parentheses, unary signs,
  addition, subtraction, multiplication, division, and integer powers
  (`^` or `**`). Unicode multiplication, division and minus are accepted.
- Examples: `1/3 + 1/6` → `1/2`, `0.1 + 0.2` → `3/10`,
  `(2/3)^-2` → `9/4`.
- Invalid syntax, division by zero, and resource limits produce a visible error.
  The exact rational arithmetic engine rejects unsupported syntax; the
  Scientific calculator routes supported functions, implicit multiplication
  and non-integer powers to the symbolic worker.
- Arithmetic limits: 512 input characters, 128 AST nodes, depth 32,
  64 literal digits, absolute integer exponent 128, and 4096-bit rational
  numerator/denominator. Powers use a conservative size estimate, so some
  mathematically valid inputs are rejected. Zero to the zero or a negative
  power is reported as undefined. There is no raw-code evaluation.

### Polynomial algebra

Open **Algebra**, choose Simplify, Expand or Factor, and enter an expression.

- Simplify: `2*x + 3*x` → `5*x`.
- Expand: `(x+2)^2` → `x^2+4*x+4`.
- Factor over the rationals: `x^2-1` → `(x-1)*(x+1)`.
- Exact rational coefficients, explicit multiplication, variables a, b, c, t,
  x, y, z (maximum three per expression), degree ≤ 12, up to 64 terms and
  512-bit coefficients. Intermediate operations are also bounded.
- Simplify collects like terms and extracts common factors.
- The polynomial workspace rejects variable denominators, negative variable
  powers, roots and functions. This avoids silently discarding domain
  restrictions; rational functions and transcendental functions are future work.
- Result formatting uses bundled MathText fonts, no external TeX installation,
  with readable Unicode/plain-text fallback for long or unsupported formulas.
  Copy returns reusable expression text; Copy LaTeX exports typesetting syntax.
  A compact workspace scrolls rather than clipping the controls.
- Algebra executes in a supervised local process, with an eight-second
  deadline (including process startup), Cancel, and recovery. No server.
  Arithmetic remains synchronous because its operations are bounded.
  The worker is isolation for responsiveness, not an operating-system sandbox;
  further OS-level resource hardening remains future work.

### Calculus

Open **Calculus** and select the operation with its relevant parameters.

- Derivative: `sin(x)` → `cos(x)`; orders 1–10, including variables such
  as `t` or `y`. Exactly one selected real variable per expression.
- Indefinite integral: `x*exp(x^2)` → `exp(x^2)/2 + C`.
  The arbitrary constant is per connected valid real interval.
- Definite integral: `x^2`, bounds 0 and 1 → 1/3.
  Bounds are finite real constant expressions; reversed bounds work.
  Require continuity on the entire closed interval, including the original
  expression's domain-sensitive subexpressions. Improper or unverified
  intervals return an explicitly unevaluated integral, not a finite claim.
- Limit: `sin(x)/x`, point 0, both sides → 1. Choose left/right separately;
  mismatched sides or absent real approach domains are not labelled exact.
  Limit targets can be `oo` / `-oo` (or ∞). Infinite limits are labeled
  unbounded. Oscillatory or non-existent limits are not numerical results.
- Real functions: sin, cos, tan, asin, acos, atan, exp, log/ln, sqrt, abs, sinh, cosh, tanh;
  pi / π and e constants; angles in radians. Use explicit multiplication.
  Fractional powers are conservatively restricted to nonnegative bases
  (positive for negative powers), general variable powers to positive bases.
- Results may be exact, unevaluated, conditional, undefined, unbounded,
  timed out or cancelled. Exact derivatives are valid where the original
  function is differentiable, not a complete symbolic domain proof. Some
  valid expressions cannot be verified in this restricted real engine.
- Output may use special functions or notation not yet accepted as input.
  No general symbolic parameter calculus, convergence analysis, complex
  calculus, or improper integration. Step-by-step explanations support a bounded
  subset of operations (see below).
- Calculus uses the local worker: eight seconds normally, 20 seconds for limits.
  Cancel (or Escape) terminates a pending calculation. Editing any request
  field clears outdated output. No cloud, server or external TeX.

### Solution steps

After calculating an exact, supported conditional or supported numerical result,
click **Show steps**.
The separate, cancellable worker generates a checked explanation without changing
the answer or creating a second history entry. Use Previous/Next or the step
selector, choose Concise or Detailed, and copy the derivation. Choose **Show text**
for a selectable version of a rendered formula. Long formulas or matrices use
a readable, scrollable text fallback automatically.

Supported examples:

- Derivatives: `x^2*sin(x)`, `sin(x^2)`, `x/(1+x^2)`, including higher orders
  and derivatives at a point.
- Integrals: `x*exp(2*x)`, `2*x*cos(x^2)`, `1/(x*(x+1))`, elementary rules,
  substitutions, rewrites, parts (including checked cyclic cases such as
  `exp(x)*sin(x)`) and supported definite integrals with bound evaluations.
- Limits: direct substitution or checked L’Hôpital applications, e.g. `sin(x)/x`
  at 0 or `(exp(x)-1-x)/x^2` at 0.
- Equations: linear/quadratic roots, polynomials with linear or quadratic factors,
  real pure-power equations, and supported rational equations with original nonzero
  restrictions. Rational identities such as `(x^2-1)/(x-1)=x+1` exclude the
  cancelled denominator zero; `(x^2-1)/(x-1)=2` has no solution.
- Algebra: simplify, expand, factor, substitute and rational cancellation for
  supported expressions.
- Linear systems, RREF, rank and inverse: actual elementary row operations,
  independently checked against the existing solver.
- Matrix arithmetic, transpose, trace, powers, determinants, characteristic
  polynomials, row/column/nullspace bases, AX = B and supported LU traces.
- Eigenvalues and eigenspaces: characteristic polynomial, verified factors,
  multiplicities, and basis verification (row reduction for rational systems).
- Numerical root finding: recorded bisection brackets, midpoint signs and
  stopping condition. Numerical integration: actual quadrature setup and
  precision, without claiming access to internal quadrature nodes or a certified error bound.
- Advanced mathematics: vector operations, population/sample statistics,
  linear regression, permutations and combinations, binomial probabilities, Taylor polynomials,
  finite sequences/sums, polynomial interpolation and complex conjugate/polar form.

Derivations use normalized symbolic expressions, not the exact written syntax.
A complete explanation means the supported rules and final result passed symbolic
checks under the stated conditions; it does not prove the full real domain.
Unsupported rules, unresolved domain checks and over-budget derivations are
reported as unavailable; the original calculation remains. General irreducible
higher-degree equations beyond the supported real power case, rational identities with
unsupported restriction equations, and special-function integrals are not yet covered.
Complex spectral expressions can exceed verification budgets. Large finite sums,
complicated Taylor rules and some LU pivot patterns can exceed scope. Up to 64 bounded
steps are generated, with at most 12 nesting levels. No model, internet or new dependencies.

Benchmark step generation separately:

```powershell
python benchmarks/math_workspaces.py --steps --frames 6
```

### Equations

Choose **Equations** and a real or complex domain.

- Single polynomial: `x^2 - 4 = 0` → {-2, 2}. Without an equals sign,
  an expression is interpreted as equal to zero. Exact higher-degree roots
  can appear as SymPy root objects rather than radicals.
- Linear system: declare variables in order (e.g. `x,y`), enter one equation
  per line (`x+y=5`, then `2*x-y=1`), and calculate → {(2, 3)}.
- Identities, empty solution sets, inconsistent systems and free variables
  have distinct interpretation notes. Free variables range over the selected
  domain. Limits: three declared variables, six equations, 512 total input
  characters, and the existing rational polynomial bounds. No nonlinear
  systems, rational functions with variable denominators, or transcendental
  equations yet.

### Linear algebra

- Editable matrix grids with row/column counts from 1 to 6. New cells start
  at zero, existing overlapping entries survive resizing; removed cells are
  discarded. Enter exact rational arithmetic, such as `2/3` or `0.25`.
- Supports addition, subtraction, multiplication, transpose, determinant,
  inverse, rank, reduced row echelon form, eigenvalues and eigenvectors.
  Binary operations use A and B; others use A only. Eigen calculations are
  limited to square matrices of order at most four.
- Eigenvalue output includes algebraic multiplicity; eigenvector output
  includes the eigenspace basis. Complex eigenvalues are supported for real
  rational matrices. Entries themselves are rational only, up to 96 input
  characters and 256-bit numerators/denominators.
- Incompatible dimensions and singular inverses produce clear errors.
  Matrices and other unsupported MathText notation use selectable Unicode
  or plain-text fallback. Both new workspaces run in the same supervised
  worker and may hit the existing time, memory or output limits.

### Interactive graphing

Open **Graphing** for a dedicated canvas and a scrollable expression panel.
Add up to ten expressions, each with its own color and visibility.
Try `sin(x)`, `y=2x+1`, `x^2+y^2=25`, or `y>2x+1`.

- Equations and inequalities involving both x and y use a bounded 161×161
  polynomial contour grid in the worker. Supports rational coefficients and
  total degree up to six, with numeric-only denominators. Use `<=`, `>=`
  or their Unicode equivalents. Inequality regions are shaded, with dashed
  strict and solid inclusive boundaries; exterior shading preserves holes.
  Multiple explicit functions and relations can coexist. Both x and y viewport
  changes trigger live relation resampling. Contours are approximate and small
  features, tangencies or isolated points may be missed. Non-polynomial implicit
  relations and chained inequalities are not supported; explicit `y=f(x)`
  still uses the original adaptive sampler. Analyze supports selected exact
  implicit landmarks and reports partial results for general implicit relations.

- Live plotting coalesces edits and viewport changes; **Plot now** records a
  history entry, while **Refresh** and live updates do not. Disable Live for
  manual sampling. Invalid rows do not prevent valid rows from plotting.
- Drag to pan, scroll to zoom around the cursor, and click near a curve to
  pin an approximate coordinate on its sampled polyline. Click away to clear.
- Use Reset, Fit Y (robust percentile fit), 1:1 (equal units), and Bounds
  for explicit x/y limits. Fit Y clips connected segments at the visible x
  boundaries, including segments with no visible sampled vertex. X bounds are limited to ±10000; minimum width
  is 0.001. Collapse Expressions to maximize the canvas.
- **Analyze** toggles persistent analysis of all current visible plotted
  expressions and the x range. Zooming or panning keeps known valid
  landmarks; completed exact results are reused inside their analyzed range.
  Expanding the range or moving a partial numerical analysis schedules a
  cancellable refresh after the gesture settles. This also works with Live off
  for unchanged plotted expressions. Editing inputs clears obsolete landmarks;
  analysis resumes after the next successful plot. Click **Analyze on** to
  switch it off. Gold landmarks and a keyboard-accessible
  selector show roots, pairwise intersections and strict interior extrema.
  Filter the existing results by expression or pair, landmark type, and
  exact/estimated precision. Bounded rational-polynomial and single affine
  trigonometric, exponential and logarithmic equations retain exact solutions
  where supported. Exact zero-set reductions can also recover repeated roots
  and simple absolute-value cusps. Other supported real functions can use a bounded numerical
  crossing search with domain checks and direct equation evaluation; estimates
  are marked ≈. Numerical search may miss tangencies or unresolved intervals.
  Coincident curves, unsupported equations, unproved candidates and budget
  omissions produce a partial-analysis note. Selected conic/line and conic
  pairs have exact intersections; regular horizontal tangents of conics can
  yield branch extrema. General implicit pairs, singularities, other nonsmooth
  extrema, inequalities, piecewise and parameter-path analysis remain partial
  or unsupported. At most 24 solutions per equation and 128 landmarks overall.
- Select **+ Parametric** to insert an editable curve
  `param(cos(t), sin(t), 0, 2*pi)`. The four arguments are x(t), y(t),
  lower t and upper t. Both coordinates accept the real function grammar
  and implicit multiplication; the finite, increasing t bounds are independent
  of the x/y viewport (±10000, at least 0.001 apart). Curves can loop, cross
  themselves or be vertical, and coexist with ordinary graphs. The worker
  respects both coordinate domains and reports underresolved intervals.
  Trace follows the nearest sampled path in two dimensions; it reports x/y,
  not the parameter t. Exact landmark and visual calculus tools skip these
  curves for now. Parametric presets/history use saved document v5; V1
  remains isolated.
- Select **+ Polar** to insert `polar(3*cos(5*theta), 0, 2*pi)`.
  Enter one radial expression and two increasing angular bounds in radians;
  `theta`, `θ` and `t` are supported angle names. The worker converts
  to Cartesian coordinates using x = r cos(theta), y = r sin(theta), retaining
  radial domain restrictions and negative radii. Polar paths share the
  Cartesian canvas, trace, parameter sliders, and independent angular
  interval; they do not yet provide a polar grid or polar calculus.
  Saved document v6 stores polar paths alongside earlier graph types
  without changing V1 storage.
- Select **+ Piecewise** to insert `piece(x^2,x<0;x+1,x>=0)`.
  Use up to eight disjoint branches with one expression and one condition
  each, separated by semicolons. Conditions support direct comparisons to
  finite constants (`x<0`, `x>=1`, `x=2`) and chained intervals
  (`0<=x<1`); Unicode ≤/≥ and a/b/c slider values are supported.
  Overlaps, including shared included endpoints, are rejected. Gaps remain
  undefined; separate paths prevent false connections at jumps. Finite
  branch limits use open circles, included values use filled circles, and
  isolated values are supported. Intrinsic holes inside branches are
  sampled with gaps, but only explicit branch boundaries get markers.
  Piecewise rows use saved document v7 and are not yet included in
  symbolic graph analysis or visual calculus.
- Turn on **Trace** and drag along a curve to follow its approximate sampled
  coordinates. Trace never bridges missing segments. Ordinary drag pans.
  Analysis is session-only and never written into history or presets.
  Toggle it off to remove landmarks.
- Open **Calculus** after plotting a visible explicit function. Select its row,
  choose Derivative (orders 1–3), Tangent, Integral or Area, and select **Apply**.
  Derivatives are symbolic curves sampled on the checked interior of the
  original domain; tangents display the exact slope, point and line equation
  only when a finite two-sided derivative can be established. Click an original
  curve in tangent mode to populate the x field, or type an exact constant.
  The tangent anchor can remain outside the current viewport.
  Definite integrals require continuity over the whole interval; gold and pink
  shading indicate positive and negative integrand values, clipped to the
  viewport. Signed integrals show exact values when established, not sampled
  polygon areas. Improper integrals and unverified nonsmooth derivatives are
  refused. Reversing bounds negates the integral, not the shading. These
  separate cancellable overlays do not change the original graph or history.
  The applied operation, selected rows and result persist during panning
  and zooming. Curved geometry refreshes after the viewport settles; a
  complete tangent line is reused within its sampled x range. Edits to
  its source expressions or scoped parameters clear obsolete geometry
  and resume the saved operation after the next successful plot. Changing
  calculus controls selects a new operation to Apply; closing Calculus
  cancels its overlay. One visual calculus operation is active at a time.
- For **Area**, select two different visible explicit function rows and enter
  the x bounds. The result integrates the absolute difference by splitting at
  verified intersections (up to 32 interior roots), so crossings never cancel
  geometric area and reversed bounds return the same value. Both functions
  must be continuous throughout the whole interval. Gold shading shows the
  approximate region clipped to the view; it is omitted if the intersections
  or samples cannot be verified within the budget. If symbolic integration
  fails, the app explicitly reports that the exact area was not evaluated.
- Parameters start at a=1, b=1, c=0. Open **Parameters** for sliders and
  editable numeric inputs (0.1 increments). By default, expressions share
  one parameter set. Select an expression (f1, f2, etc.) in the scope
  selector and enable **Independent values** to copy the shared values
  and settings and edit them separately. Turning the option off rejoins
  the shared set. **Reset a, b, c** restores default values, ranges and
  playback settings for the selected editable scope only.
  Select a parameter, then **Settings** to change its range (within ±1000),
  frame step, delay (50–2000 ms) and playback mode
  (Once, Loop, Ping-pong). Play starts from the current slider value and
  moves toward its upper bound; Pause keeps the current frame, or lets an
  in-flight frame finish. Playback requires the selected parameter in a
  visible expression within the selected scope and works even when Live is off.
  Independent parameters animate only their own expression. Each frame waits for
  the previous worker result, so actual speed depends on sampling cost.
  Expression/manual slider edits, resampling, navigation, cancellation or
  worker errors stop playback. Sampling retains the last completed curve
  while the next frame is calculated; failed frames clear obsolete curves.
  Animation does not create history entries; parameter values and settings
  last for the session. Persistent analysis is refreshed after playback stops,
  not on every animation frame.
  Saved presets/history retain visible evaluated expressions, colors and
  x/y limits, not hidden rows or parameter recipes. New relation or nondefault
  y-bound presets use saved document v4; historical V1 readers stay independent.

- The original function's continuity/domain guards are checked in the
  worker. Known disconnected components are drawn separately: `1/x`,
  `tan(x)`, and `(x^2-1)/(x-1)` do not get lines across their known poles
  or holes. Finite real samples only; non-real or overflowing values and
  ordinates greater than 1e12 in magnitude are omitted.
- At most 48 continuity components, 4096 returned points and 32768 sampled
  x positions per curve. An unknown
  domain representation is rejected, rather than connecting unverified
  intervals. Known trigonometric frequencies allocate samples before refinement;
  independent interior probes detect curvature. Intervals that exceed the
  sampling budget are omitted with a visible underresolution warning.
  Narrow features and unknown oscillations may still be missed. A sampled
  plot is an approximation, not a proof of continuity or complete domain
  analysis. Use Fit Y or adjust bounds to inspect other ordinates.
- The existing Matplotlib dependency provides native Qt plotting. The
  worker returns bounded numeric coordinates in protocol v9; the UI never
  evaluates expressions. The same cancellation, deadline and resource
  monitoring apply. No web view, server, or new package is required.

### 3D graphing

Open **3D graphing** (3D in the compact sidebar). Enter up to four explicit, implicit or parametric
real surfaces / spatial curves, e.g. `sin(x)*cos(y)`, `z=x^2-y^2`, `4` or
`sqrt(9-x^2-y^2)`. Set increasing shared X/Y sampling bounds (±10000)
in **View & quality** and select **Plot surfaces**. Choose Standard (65 × 65), Fine (129 × 129)
or High (257 × 257) sampling. Standard is the default; higher quality uses
more memory and may slow the raster renderer. Enable **Live** to sample
changed inputs after a short pause. The isolated, reusable worker samples
one surface at a time and can be cancelled.

Original arithmetic and function domains are checked without symbolic
cancellation; unresolved cells are omitted. Conservative floating-point
interval estimates can omit valid boundary cells and finite sampling can
miss small or high-frequency features. This is not a proof of continuity.

Drag to rotate, scroll or use +/− to zoom, and reset the camera at any time.
Choose the control panel from **Surfaces**, **Parameters**, **View & quality**,
**Analyze** or **Calculus**. Live, Plot and Save remain available below the
selected panel. Use Controls to hide the sidebar.
Change color, opacity, visibility or wireframe without resampling.
Fit Z uses visible resolved sample heights; enter Z bounds and Apply to
change the displayed range. Transparency and clipping are approximate.
Use **Save** to save the scene to the local V2 library, including expressions,
styles, shared bounds, quality, manual Z limits and parameter bindings. Restore and plot to
regenerate the geometry. Camera orientation, live mode and meshes are not
saved; no automatic surface history is recorded. V1 storage remains separate.

Expressions may use `a`, `b` and `c` (defaults 1, 1 and 0). The Parameters
panel supports shared values or independent values for each surface, numeric
entry, sliders, reset and configurable playback. Enable Live for automatic
manual changes; playback waits for each sampling batch before advancing.
Higher meshes may update slowly even when camera rotation is fast.

Open **Analyze** to probe a point on a sampled surface, draw an X/Y
cross-section, a Z level or an intersection between two visible surfaces.
Results use piecewise-linear mesh geometry, not exact analytic solutions;
unresolved cells, isolated tangencies and coincident patches are not reported
as crossing curves. Analysis refreshes after resampling.

Open **Calculus** and select a surface and a point to obtain exact partial
derivatives, gradient, Hessian, tangent plane, normal and the local Hessian
test. A nonsingular quadratic also reports its unique stationary candidate.
Choose an optional numerical tangent-plane, gradient or normal overlay after
plotting the selected surface. Arrows are scaled for display; reduce surface
opacity if an overlay is obscured. The calculus engine conservatively rejects
singularities and potentially nonsmooth domain boundaries. It does not search
for all stationary points of general functions.

Implicit equations such as `x^2+y^2+z^2=4` (sphere), `x^2+y^2=4`
(cylinder), `x=0` (vertical plane), and
`(x^2+y^2+z^2+3)^2=16*(x^2+y^2)` (torus) use a separate volume
sampler. Height expressions and equations of the form `z=f(x,y)` keep the
existing grid sampler. In **View & quality**, choose independent implicit
sampling Z bounds (default −5 to 5) and quality (33³, 49³, or 65³). Displayed
Z limits affect the view only. Scenes containing an implicit mesh preserve
equal world-unit scale on all three axes, so spheres and tori are not distorted
by auto-fitting. Explicit-only scenes keep the previous aspect behavior.
The volume quality is deliberately lower than
the height grid quality: a volume scales cubically. Explicit and implicit
surfaces may share a scene, with independent parameters and display styles.
X/Y/Z sections work on both kinds. Point probing, pairwise intersections and
symbolic surface calculus currently require explicit height functions.

Implicit meshes use approximate sign-changing tetrahedral crossings; small
features, non-sign-changing tangencies, coincident regions and some boundary
contacts may be missed. Domain checks can omit ambiguous cubes. Mesh size
and transport budgets reject overly complex geometry rather than freezing the
app. Saving implicit scenes uses a new document version; old scenes remain
readable.

Parametric geometry has independent, per-expression parameter domains:
- `param(x(u,v),y(u,v),z(u,v),u_min,u_max,v_min,v_max)` for a surface.
- `curve(x(t),y(t),z(t),t_min,t_max)` for a spatial curve.

For example, use `param(v*cos(u),v*sin(u),u/2,-2*pi,2*pi,-2,2)` for a
helicoid, or `curve(cos(t),sin(t),t/2,0,4*pi)` for a helix. Torus, Möbius
strip and trefoil examples are available in the Surfaces panel. All coordinate
expressions support a/b/c parameters. Domains must be finite, increasing
constant expressions within ±10000; `pi` is supported. They do not use a/b/c.
The shared X/Y bounds clip complete cells/segments outside the view domain;
adjust these bounds if a parametric object is cut off. Display Z bounds are
independent. Parameter quality presets use 65²/97²/129² points for surfaces
and 257/513/1025 points for curves. Parameter grids are uniform and do not
guarantee complete or welded periodic geometry. Singular, degenerate, and
unresolved pieces can be omitted.

**Analyze → Measure geometry** reports the approximate area of all resolved
surface triangles or length of resolved curve segments, regardless of
displayed Z clipping. Overlapping parameterized patches count with
multiplicity. X/Y/Z sections of parametric surfaces are drawn as lines; curve
plane crossings are marked with crosses and counted. Tangencies and
coincident segments can be missed or omitted. Single-valued point probing,
general pairwise intersections and symbolic differential calculus remain
height-surface-only. Parametric scenes use document v16; older scene documents
remain readable. All four geometry types may coexist with shared world-unit
scaling whenever any non-height geometry is present.

Constant powers within ±128 are supported. Variable coordinate powers,
3D inequalities and general implicit/parametric symbolic calculus are deferred.
The existing 2D workspace and its history remain separate. The hardware-accelerated OpenGL renderer is the desktop default;
Matplotlib remains the compatibility fallback.

### Stronger real limits and L’Hôpital’s rule

- **Limit** uses SymPy's symbolic limit algorithms, with original denominator,
  root, logarithm, inverse-trig and power conditions checked before finding
  a limiting value. Sign analysis in a punctured one-sided neighborhood
  can confirm real approaches without solving an entire global domain.
  Unproved approaches use conservative domain checks; a false approach
  is rejected even if symbolic simplification would otherwise give a number.
- Examples: `(exp(x)-1-x)/x^2` at 0 → 1/2; `(sin(x)-x)/x^3`
  at 0 → -1/6; `(1+1/x)^x` at oo → e; `log(x)/x` at oo → 0.
- **Limit (L’Hôpital)** explicitly attempts the rule on a 0/0 or
  infinity/infinity quotient, checks the approach domain, continuous
  derivatives and eventually nonzero denominator derivative, and repeats
  differentiation up to five times. The note reports actual rule
  applications for each side. Automatic limit can fall back to the same
  checked technique when the symbolic result is unevaluated.
- This is not a full proof assistant or step-by-step algebra tutor. Not
  every indeterminate form is directly a quotient, and not every valid
  limit can be verified. Try automatic limit for 0×infinity, 1^infinity
  and other nonquotient forms. Unknown applicability stays unevaluated.
- `abs(x)`, `sinh(x)`, `cosh(x)`, `tanh(x)` are now accepted wherever
  the restricted real-function grammar is used. Existing arithmetic,
  symbolic complexity and memory bounds remain.

### Advanced mathematical tools

Open **Advanced**, select an operation and enter the expression using its
placeholder and the applicable parameters.

| Tool | Example | Limits / result semantics |
|---|---|---|
| Taylor / Maclaurin | `exp(x)`, center 0, degree 5 | Degree 1–10, checked two-sided ordinary polynomial; exact coefficients, not exact global function |
| Sequence | `n^2`, variable n, start 1, end 5 | At most 50 finite exact terms |
| Summation | `n^2`, 1 to 10 | At most 200 finite exact terms, result 385 |
| Dot product | `1,2,3;4,5,6` | Up to six rational components, exact result 32 |
| Cross product | `1,0,0;0,1,0` | Two 3D rational vectors |
| Norm | `3,4` | Exact Euclidean norm 5 |
| Complex arithmetic | `(1+2*i)/(3-i)` | Exact rational real/imaginary parts; lowercase i, integer powers ±32 |
| Combinations / permutations | `10,3` | 0 ≤ r ≤ n ≤ 200, exact count |
| Descriptive statistics | `1,2,3,4,5` | Up to 64 rational values; count, mean, median, population variance/std, min, max |
| Numerical integral | `exp(-x^2)` on [0,1] | Finite verified continuous interval; approximate quadrature |
| Numerical root | `cos(x)-x` on [0,1] | Continuous sign-changing bracket (or endpoint root), bounded bisection |

Numerical results are explicitly approximate and can be saved in history;
no guarantee of an exact error bound is made. Bisection does not establish
that all roots have been found. Improper numerical integrals are not
supported. Advanced inputs and operation parameters can be stored in the
local library. V1 saved requests remain readable via an independent legacy
decoder; the worker protocol can evolve separately.
Downgrading an installation after saving new operations is not supported.

### Local library and preferences

The desktop uses Python's built-in SQLite database, in the per-user Qt
`AppLocalDataLocation` folder, as `mathforge.sqlite3`. The exact path is
visible in Library → Preferences. Nothing is synchronized or sent to a
server. The calculation worker does not open the database.

- Completed mathematical results (exact, approximate, conditional,
  unevaluated or unbounded) are recorded with their original typed request,
  UTC creation time, result text and note. Invalid, failed, timed-out and
  cancelled calculations are not recorded. History is enabled by default
  and can be disabled in Preferences without deleting existing data.
- Open **Library** to search inputs, results and saved names, copy previously
  recorded results and restore an input draft. Restoration never runs a
  calculation automatically or displays an old result as a new calculation.
- Use **Favorite** for history entries you want to keep. Normal history retains
  the 500 most recent unstarred entries; up to 200 favorites are preserved
  separately. Unfavoriting an old item makes it eligible for history pruning.
  Clear history removes unstarred history only. Delete/clear require confirmation.
- Use **Save preset** in any mathematical workspace to name and save its inputs.
  Up to 200 presets are supported. Calculus bounds, variable and derivative
  order, equation domain/variables, matrix dimensions/entries and graph
  expressions, colors and configured x/y bounds are preserved. Graph functions
  are restored in sequence (blank slots are not stored). Graph samples,
  temporary pan/zoom state and the entire unsaved multi-page session are not
  persisted. Presets save drafts; their mathematical validity is checked
  only when explicitly calculated.
- Preferences: enable/disable automatic history, remember window size, choose
  startup mathematical workspace. Save changes explicitly. Position and
  maximized state are not stored.
- SQLite transactions protect each write and retention operation. V2
  uses schema 2 and independent saved-document versions; the original
  V1 schema 1 database is not modified. Unknown schemas and unrelated
  databases are refused rather than replaced.
- If opening the database fails, the app visibly falls back to a temporary
  in-memory library without replacing the original file. A failed history
  write does not erase a valid math result. Short SQLite lock waits avoid
  indefinite blocking. Data is plain local SQLite, **not encrypted**.
  Deletion is logical, not guaranteed secure erasure. To back up the local
  library, close all MathForge instances before copying the database file.

## Computation safety and recovery

- Symbolic calculations run in an isolated local process. Graph and surface
  requests may reuse a bounded, supervised worker with framed, sequenced
  requests and responses; unrelated symbolic work runs in a fresh process.
- The versioned JSON protocol validates the exact request/result fields,
  enums, types, encoding and size. It rejects malformed messages, duplicate
  keys, unsupported versions and unknown fields. No pickle or raw code.
- Transport budgets: 16 KiB request, 3 MiB response, 32 KiB stderr.
  The parent drains output incrementally and stops the child if it exceeds a
  budget. Error output is discarded rather than displayed or retained.
- The eight-second deadline (20 seconds for limits, Taylor polynomials, numerical
  integration and numerical roots) includes process startup. Cancel and timeout
  preserve the first stop cause; new work is accepted only after the previous
  child finishes. Closing the desktop terminates pending work and suppresses
  UI updates during shutdown.
- psutil checks worker resident memory (and Windows private bytes where
  available) at startup and every 100 ms. A 384 MiB threshold stops oversized
  workers. If memory cannot be monitored due to permissions, the job fails
  safely. This is best-effort sampling, **not** an operating-system hard memory
  quota or sandbox; brief spikes between samples and OS-level termination
  races remain possible. No promise of containing every possible resource
  exhaustion event.
- Exact arithmetic remains synchronous with its existing strict input,
  intermediate-size and exponent bounds. Optional printers cannot erase a
  correct result; long/unsupported math notation falls back to text. MathText
  checks dimensions before rasterization.
- `python -m mathforge --worker` dispatches the worker before loading Qt. Source workers use Python isolated
  mode to avoid accidental current-directory and PYTHONPATH imports.
  The Windows release gate verifies frozen GUI startup, worker communication,
  and the installer before publication.
- Regression tests exercise failed launches, crashes/nonzero exits, malformed
  responses, output floods, memory checks, cancellation, deadlines, shutdown,
  repeated jobs, UI responsiveness, and arithmetic compared with Python's
  independent Fraction implementation.

## Run quality checks on Windows

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest
Remove-Item Env:QT_QPA_PLATFORM
```

Dependencies are pinned for Python 3.12; the Windows packaging environment pins
transitive dependencies too. The release gate still requires native Windows
visual validation. CI runs lint, formatting and tests on demand.

## Development workflow

Create one feature branch per vertical slice. Open each PR against `main`
and leave it unmerged for review. Do not introduce empty future layers or
scientific dependencies before they are needed.


### GitHub Actions budget

Routine pull requests and merges do not automatically start a Windows runner.
Run the local checks above for every slice. For platform-sensitive changes or
milestones, open GitHub **Actions → Windows CI → Run workflow**, and choose the
feature branch. Use **Windows release → Run workflow** for frozen executable and
installer checks. A manual build produces artifacts but never publishes a
release. Pushing a matching version tag still triggers the release workflow.


### Scientific, complex and programmer calculator

V2 uses a separate schema-2 local database. The previous V2 data directory
is retained for compatibility with existing V2 users. The public application
name is MathForge. The V1 schema-1 database is not changed or automatically
imported; a copy-backed V1 importer remains available as a backend API.

Type a fraction or basic arithmetic as before. The calculator automatically
routes scientific syntax (e.g. `2sin(π/6)`, `sqrt(2)`, `2^(1/2)`, `ln(e)`)
to the isolated calculation worker. The input preview is syntax-only and does
not compute anything while typing. The keypad inserts editable templates.
Functions require parentheses. Calculator has **RAD, DEG and GRAD** angle
units (radians, degrees and gradians); the selected unit applies to circular
trigonometric arguments and inverse circular trigonometric results. For example,
`sin(30)` in DEG gives `1/2`, `asin(1/2)` gives `30`, and `sin(100)` in GRAD
gives `1`. Hyperbolic functions, calculus and graphing retain their usual
radian-independent or radian semantics.

The keypad's **2nd** button exposes inverse trig and hyperbolic functions,
cube root, exponential, binary logarithm and ceiling. The Functions menu
also includes secant, cosecant, cotangent, `log10`, `log2`, `factorial` (0–200),
`floor`, `ceil` and `abs`. `log` and `ln` remain natural logarithms.
Results remain exact where supported, with a separately labelled optional
numerical approximation (6, 12, 20 or 30 significant digits). Use result inserts explicit
radian function names such as `sinrad` when necessary, so exact expressions
can be reused safely regardless of the selected angle mode.
**Ans** reuses the previous exact answer (type it or insert it from the memory
controls). Failed calculations leave Ans unchanged. History and presets store
the expanded expression, not a live reference to Ans. Results outside the
existing safe input budget cannot be reused.

**MC / MR / MS / M+ / M-** clear, recall, store, add to or subtract from a
single exact memory register. An empty register starts at zero for M+ and M-.
Memory arithmetic uses the bounded worker and does not overwrite the answer,
currently displayed result or calculation history. Ans, memory and display
preferences are session-local.

Use **Decimal / Exact** to change the displayed representation without
rerunning the calculation. Decimal copy copies the displayed digits; Use result
and Ans always reuse the exact value. Precision is a display setting, not a
change to the mathematical value.

Calculator has three explicit modes. **Scientific** retains the real-only
grammar above. **Complex** shares the Advanced complex arithmetic engine with
calculator-only extensions: use `i`, `sqrt`, `exp`, `log`/`ln`, circular and
hyperbolic trig, `re`, `im`, `conj`, `abs` and `arg`. Square roots and logarithms
use principal complex values, arguments and trig are always in radians, and
powers are bounded integer exponents from −32 to 32. The result displays
rectangular form plus exact magnitude and principal argument; arg(0) is
undefined. Decimal precision applies separately to each rectangular component.
The Advanced workspace keeps its original Gaussian-rational grammar.

**Programmer** accepts decimal integers or explicit prefixes `0b`, `0o`, and
`0x`. Choose 8, 16, 32 or 64 bits and signed or unsigned interpretation.
All arithmetic and bitwise operations wrap modulo the selected word size.
A positive literal must fit the raw word. Negative literals use unary minus.
Signed values use two's complement; signed right shift sign-extends, unsigned
right shift zero-fills. Division (`/` or `//`) truncates toward zero and
remainder (`%`) has the dividend's sign. Shift counts must be nonnegative and
less than the word width. `&`, `|`, `^`, `~`, `<<`, `>>` use integer precedence
(multiplication/division before addition, then shifts, AND, XOR, OR); `^` is
XOR in programmer mode only. Powers and fractional literals are not supported.
All four base representations are shown together, including the full word's
bit pattern. Programmer history and presets restore the selected word context.

Ans and memory are isolated by calculator mode, and by programmer word size
and signedness. Switching modes preserves the last input for each mode but
invalidates the displayed result. Registers remain session-local. Scientific
and complex decimal views also offer Auto, Scientific and Engineering notation,
with a base-10 exponent divisible by three in Engineering mode. Switching
notation does not alter the stored value.

Calculator inputs remain bounded, not a universal expression evaluator.

The angle preference is saved locally in a V2-only settings table. Scientific
history and presets retain the angle unit; restoring a scientific entry restores
its unit. Existing scientific document v2 entries default to radians, while
DEG/GRAD entries use document v17. Complex/programmer entries use document v18.
The worker protocol is separate from saved
documents. No V1 database changes or new runtime dependencies are required.

Implicit multiplication is also accepted in the algebra and calculus text
editors (e.g. `2x+3x`, `3x^2`). Those editors pass canonical explicit
multiplication to the unchanged V1 engines and save the canonical request.
Input rules are specific to each workspace; ambiguous expressions are rejected.
Ambiguous concatenation such as `xy` or scientific-notation text `1e3`
is rejected; use explicit multiplication or powers of ten.

For graph renderer and sampling measurements, see [V2 graph benchmark](docs/V2_GRAPH_BENCHMARK.md).

### Graph rendering

The Qt raster renderer is the desktop startup default after the Windows
interaction and performance QA. It does not require an OpenGL context.
Install or refresh the standard project dependencies:

```powershell
python -m pip install -e ".[dev]"
Remove-Item Env:MATHFORGE_GRAPH_RENDERER -ErrorAction SilentlyContinue
python -m mathforge
```

The graph toolbar identifies the renderer. The calculation worker, sampled
geometry, parameters, analysis and visual calculus are shared with Matplotlib.
3D uses OpenGL with PyOpenGL included in the standard dependencies and
Windows distribution. If the required imports or GPU context are unavailable,
MathForge switches to the compatibility renderer without discarding sampled
geometry or displayed Z limits.

If you need either compatibility renderer, close the app and run:

```powershell
$env:MATHFORGE_GRAPH_RENDERER = "matplotlib"
$env:MATHFORGE_SURFACE_RENDERER = "matplotlib"
python -m mathforge
```

Remove either environment variable to restore its default. Missing imports or
renderer initialization runtime errors fall back to Matplotlib with an
explanatory message. The fast renderer has thinner non-antialiased lines;
Matplotlib can still be quicker for trace-only workloads. The Windows packaging gate checks both 2D backends, the bundled GPU imports,
and the 3D compatibility canvas. Native GPU interaction needs a separate
Windows visual check before release.

With the fast renderer and **Live** enabled, graph sampling now includes a
small offscreen margin. Ordinary pans reuse those samples instead of revealing
an empty strip, and the next refresh starts before the buffer is exhausted.
The isolated worker retains its original limits; if a buffered request is
underresolved or fails, the app retries the visible range once. Analysis,
calculus, history and the bounds controls continue to use actual visible
coordinates. Manual mode, parameter animation and the Matplotlib fallback
retain their existing sampling behavior. Large jumps, extreme zooms and
slow computations can still uncover unsampled space.

Sampling overhead and idealized buffer coverage can be checked with:

```powershell
python benchmarks/graph_render.py --navigation-buffer --frames 12
```
