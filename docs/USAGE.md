# Using MathForge

See the [README](../README.md) for installation. Open the relevant workspace from the sidebar.

## Calculator

Choose Scientific, Complex or Programmer mode.

- In Scientific mode, try `1/3+1/6` (exact result 1/2), `sqrt(2)` or `2sin(pi/6)`. Use parentheses for functions, `^` for powers and `pi` or `π` for pi. Use explicit multiplication where the input editor requires it; ambiguous concatenation such as `xy` is rejected.
- Choose RAD, DEG or GRAD for circular trigonometry. For example, `sin(30)` in DEG gives 1/2. Calculus and graphing use radians.
- Exact/Decimal changes the representation, not the exact stored value. The decimal view supports 6, 12, 20 or 30 significant digits and automatic, scientific or engineering notation.
- Ans reuses the last successful exact answer. MC/MR/MS/M+/M- operate on a separate memory register. These registers are session-local and isolated by calculator mode (and programmer word size/signedness).
- Complex mode supports `i`, principal square roots/logarithms, trigonometric and hyperbolic functions, conjugate, magnitude and argument. Integer powers are bounded to ±32.
- Programmer mode accepts decimal integers, `0b`, `0o` and `0x` prefixes, 8/16/32/64-bit words, signed or unsigned interpretation, and bitwise operations. Arithmetic wraps modulo the word size. Division truncates toward zero; `^` means XOR, not exponentiation. Shift counts must be less than the word width.

Enter or Ctrl+Enter calculates; Ctrl+L refocuses the input. Exact rational arithmetic is bounded (including length, exponent size and numerator/denominator size). Unsupported syntax or resource limits produce an error rather than arbitrary code execution.

## Algebra and equations

| Operation | Example |
| --- | --- |
| Simplify | `2*x+3*x` |
| Expand | `(x+2)^2` |
| Factor | `x^2-1` |
| Substitute | `x^2+y`, variable x, value 2 |
| Rational cancellation | `(x^2-1)/(x-1)` (x ≠ 1) |
| Polynomial equation | `x^2-4=0` |
| Rational equation | `(x^2-1)/(x-1)=2` (no solution) |
| Linear system | Variables `x,y`; lines `x+y=5` and `2*x-y=1` |

Polynomial operations are over bounded rational coefficients (up to three variables, degree 12 and 64 terms). Use the dedicated rational operations for variable denominators. They retain original nonzero conditions rather than silently extending the domain after cancellation.

Equation solving supports real or complex polynomial roots, supported rational equations and rational linear systems (up to three declared variables and six equations). Higher-degree roots may appear as symbolic root objects. General nonlinear systems and transcendental equations are outside this scope.

## Calculus and solution steps

| Operation | Example |
| --- | --- |
| Derivative | `sin(x)` → cos(x) |
| Indefinite integral | `x*exp(x^2)` → exp(x²)/2 + C |
| Definite integral | `x^2`, bounds 0 and 1 → 1/3 |
| Limit | `sin(x)/x`, point 0 → 1 |
| L'Hôpital limit | `(exp(x)-1-x)/x^2`, point 0 → 1/2 |
| Infinite limit | `log(x)/x`, point `oo` → 0 |

The calculus workspace handles a selected real variable, derivative orders 1–10, left/right/two-sided limits and supported finite integrals. Use `oo` and `-oo` for infinite limit targets. Logarithms, roots, division and powers retain domain conditions. Definite integrals require verified continuity on the entire interval; improper integration and general complex calculus are not supported. Not every mathematically valid input can be verified.

Use **Show steps** after a supported result. Concise and Detailed views display checked derivations, with a text fallback for long formulas. Supported rules include differentiation, elementary integration, substitution, parts, selected cyclic integrals, L'Hôpital, algebraic transformations, selected equation solving, row operations, matrix and advanced mathematics. Unsupported or over-budget explanations are reported as unavailable without changing the original answer. A checked derivation is not a proof of the full domain.

## Linear algebra and advanced mathematics

Enter exact rational values in matrix grids (1–6 rows and columns). Binary operations use A and B; unary operations use A. Operations include addition, subtraction, multiplication, transpose, trace, determinant, inverse, rank, RREF, integer powers, characteristic polynomial, eigenvalues and eigenspaces, row/column/nullspace bases, AX = B and LU. Eigen problems are limited to square matrices of order at most four. Singular inverses and incompatible dimensions are rejected.

The Advanced workspace includes Taylor polynomials, finite sequences and sums, vector operations, complex arithmetic, combinations and permutations, descriptive and sample statistics, linear regression, binomial probabilities, polynomial interpolation, numerical integration and root finding.

Examples:

- Taylor: `exp(x)`, center 0, degree 5.
- Summation: `n^2`, variable n, start 1, end 10.
- Dot product: vectors `1,2,3` and `4,5,6`.
- Numerical root: `cos(x)-x`, bracket [0, 1].
- Numerical integral: `exp(-x^2)`, bounds [0, 1].

Numerical methods require appropriate real domains and return approximate results, not certified error bounds or all roots.

## 2D graphing

Add up to ten expressions with individual colors and visibility.

| Graph type | Input |
| --- | --- |
| Explicit | `sin(x)`, `y=2x+1` |
| Implicit / inequality | `x^2+y^2=25`, `y>2x+1` |
| Parametric | `param(cos(t),sin(t),0,2*pi)` |
| Polar | `polar(3*cos(5*theta),0,2*pi)` |
| Piecewise | `piece(x^2,x<0;x+1,x>=0)` |

Drag to pan, scroll to zoom, and use Fit Y, 1:1 or Bounds to change the view. Enable Live for automatic resampling. Plot now records history; Refresh and live updates do not. Trace follows sampled curves and reports approximate coordinates.

- **Analyze:** persistent roots, intersections and strict interior extrema, with exact/estimated markers and visible partial-result notices. General implicit, inequality, piecewise and parameter-path analysis is limited.
- **Calculus:** select a plotted explicit function and apply derivatives, tangents, definite integrals or area between two functions. Finite integrals and areas require verified continuity; area uses absolute difference across verified intersections.
- **Parameters:** shared or independent a/b/c values, editable ranges and animation. Each frame waits for sampling. View changes or manual edits can stop playback.
- **Piecewise:** up to eight nonoverlapping branches, with comparisons or chained intervals in x. Gaps stay undefined; explicit branch boundaries have open or filled markers. Polar and parametric paths share Cartesian coordinates and do not support the full symbolic analysis/calculus tools.

The sampler separates known discontinuities and can omit unresolved intervals. It cannot guarantee that every narrow feature, oscillation or isolated point is detected. Implicit relations are bounded polynomial contours; general non-polynomial implicit relations and chained graph inequalities are unsupported. The fast Qt raster renderer is the default; buffered Live navigation can still expose unsampled space during large jumps or slow calculations.

## 3D graphing

Plot up to four surfaces or spatial curves together. Set shared X/Y sampling bounds in View & quality and plot. Drag to rotate and scroll to zoom.

| Geometry | Input |
| --- | --- |
| Height surface | `sin(x)*cos(y)` or `z=x^2-y^2` |
| Implicit sphere | `x^2+y^2+z^2=4` |
| Parametric surface | `param(v*cos(u),v*sin(u),u/2,-2*pi,2*pi,-2,2)` |
| Spatial curve | `curve(cos(t),sin(t),t/2,0,4*pi)` |

Height quality presets use 65², 129² or 257² points. Implicit geometry uses independent Z sampling bounds and 33³, 49³ or 65³ resolution. Parametric geometry has its own finite parameter ranges. Higher quality costs more memory and computation.

Change styles and camera without resampling. Use Parameters for shared/independent values and Live for sampling changes. Analyze supports sections, selected sampled intersections and point probes on height surfaces; parametric measurement reports approximate resolved mesh area or curve length. Calculus supports exact partial derivatives, gradient, Hessian, tangent plane and normal for supported explicit height functions, not general implicit or parametric calculus.

Sampling, transparency, clipping and geometric measurements are approximate. Unresolved cells, tangencies or degenerate pieces may be omitted. OpenGL is the desktop default when available; Matplotlib is the compatibility renderer.

## Renderer compatibility

If the default renderer fails or performs poorly, close the application and set the relevant variable before launching from PowerShell:

```powershell
$env:MATHFORGE_GRAPH_RENDERER = "matplotlib"
$env:MATHFORGE_SURFACE_RENDERER = "matplotlib"
.\.venv\Scripts\python.exe -m mathforge
```

For an installed build, launch its executable from the same shell instead. Remove the corresponding environment variable to restore default behavior.

## Local library and recovery

History, favorites, presets and settings are stored in a per-user SQLite database named `mathforge.sqlite3`. Find its path in Library → Preferences. It is not encrypted or synchronized. The portable Windows build uses the same local data location rather than storing history next to its executable.

- Search and restore inputs, copy results or disable automatic history. Restoring requests does not automatically calculate them.
- Normal history keeps 500 unstarred entries; up to 200 favorites and 200 presets are retained separately. Clear history does not remove favorites.
- Graph presets do not store sampled geometry or the entire unsaved session. Saved 3D scenes retain expressions, styles, bounds, quality and parameter bindings, but not meshes or camera orientation.
- Close all MathForge instances before copying the database to back it up. V2 uses a separate schema and data directory from V1; it does not automatically import or modify V1 data. Downgrading after saving new operations is not supported.
- If database initialization fails, MathForge visibly falls back to a temporary in-memory library without overwriting the original database.

## Computation limits

MathForge intentionally bounds inputs, intermediate symbolic expressions, response sizes and worker time/memory. Calculations can time out, be cancelled or remain unevaluated. The usual worker deadline is eight seconds; selected operations have 20 seconds. The parent monitors a 384 MiB worker memory threshold on a best-effort basis. This is responsiveness-oriented process isolation, not a security sandbox or operating-system memory quota. No arbitrary Python code is accepted as mathematical input.
