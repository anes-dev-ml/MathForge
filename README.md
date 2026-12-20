# MathForge

A Windows-first, fully offline mathematical workstation.

**Development status:** Real single-variable calculus (0.0.4).
The desktop workstation supports rational arithmetic, symbolic polynomial
operations, calculus and offline typeset mathematical results.

See [the project blueprint](docs/PROJECT_BLUEPRINT.md) for the architecture,
design direction, planned features, and contribution workflow.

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
  This phase deliberately rejects variables, calls, scientific notation,
  implicit multiplication and non-integer exponents; later modules will add
  richer mathematics.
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
  deployment and further resource hardening remain future work.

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
- Real functions: sin, cos, tan, asin, acos, atan, exp, log/ln, sqrt;
  pi / π and e constants; angles in radians. Use explicit multiplication.
  Fractional powers are conservatively restricted to nonnegative bases
  (positive for negative powers), general variable powers to positive bases.
- Results may be exact, unevaluated, conditional, undefined, unbounded,
  timed out or cancelled. Exact derivatives are valid where the original
  function is differentiable, not a complete symbolic domain proof. Some
  valid expressions cannot be verified in this restricted real engine.
- Output may use special functions or notation not yet accepted as input.
  No general symbolic parameter calculus, convergence analysis, complex
  calculus, numeric integration, or step-by-step solution engine yet.
- Calculus uses the same local eight-second worker deadline as algebra.
  Cancel (or Escape) terminates a pending calculation. Editing any request
  field clears outdated output. No cloud, server or external TeX.

## Run quality checks on Windows

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest
Remove-Item Env:QT_QPA_PLATFORM
```

Direct dependencies are pinned for this initial Python 3.12 baseline. A full
transitive lock, offline installer and native Windows visual validation are
future steps. Windows CI runs lint, formatting and desktop smoke tests.

## Development workflow

Create one feature branch per vertical slice. Open each PR against `main`
and leave it unmerged for review. Do not introduce empty future layers or
scientific dependencies before they are needed.
