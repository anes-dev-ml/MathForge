# MathForge — project blueprint

**Status:** Proposed, awaiting review. No implementation in this PR.

## Product direction

MathForge is a Windows-first, fully offline computer algebra workstation for daily mathematics. Use mature scientific libraries rather than invent a CAS. Prioritize correctness, predictable behavior, fast keyboard-driven workflows, clear results and maintainability. No accounts, telemetry, hosted APIs, web server, remote database, or AI dependency. Installation/build may require internet to obtain dependencies; installed app must not.

## Technical decisions

- Python 3.12 x64 as initial compatibility baseline; validate chosen versions together and lock dependencies.
- PySide6 Qt Widgets for the desktop shell; Qt layouts and reusable controls rather than fixed positioning. Central QSS theme and design tokens. Qt signals/slots at the UI boundary.
- SymPy as the initial symbolic engine (integer/rational arithmetic, algebra, calculus, solvers, matrices). NumPy/SciPy and mpmath only when numerical modules require them.
- Use a documented, restricted math input grammar and construct supported symbolic expressions without executing arbitrary Python. Never evaluate user or imported text via eval, exec, or unsanitized SymPy parsing. Bound input size, expression depth, literal magnitude, and computation resources.
- Mathematical rendering: start with plain structured output and local MathText rendering; validate coverage of fractions, roots, matrices and calculus notation, then assess an offline bundled richer renderer if required. No CDN.
- PyQtGraph for interactive 2D plots; evaluate 3D later.
- QSettings for basic preferences. Optional embedded sqlite3 for local history and bookmarks; keep persistence out of the mathematical engine. Use a user-local Windows application data directory resolved by QStandardPaths, migrations and explicit history deletion/export. No service or shared database.
- Pytest and Ruff; Windows CI. PyInstaller one-folder package first; assess Qt's pyside6-deploy if needed. Verify clean-machine launch before installer release. Bundle fonts/assets, record licenses and review Qt LGPL obligations before distribution.

## Architecture (modular monolith)

```
UI (widgets, operation pages, expression/result views)
  -> application (typed requests, use cases, result/status model)
     -> mathematical engine facade (restricted parser, SymPy adapter,
                                    numerical adapters as required)
     -> local storage (history, settings)
     -> execution boundary (supervised local worker process)
```

The execution boundary dispatches pure computation requests to a worker; there is no network service. Keep widgets out of the engine and storage modules; all UI updates stay on the GUI thread. For long symbolic operations, supervise a process with a deadline and cancel/terminate/restart behavior; a thread alone cannot reliably stop a stuck symbolic computation. Preserve exact mathematical objects internally where practical, but use explicit safe serializable contracts across process/storage boundaries (never unpickle untrusted data). Each request specifies operation, expression, variable(s), assumptions/domain and optional precision or bounds. Results distinguish exact, approximate, conditional, unevaluated, invalid, timed out and failed. Separate presentation formatting from mathematics. Start with a small facade, not a plugin system or elaborate interface hierarchy.

### Proposed layout (grow only when features require it)

```
MathForge/
  pyproject.toml
  README.md
  docs/
    PROJECT_BLUEPRINT.md
  src/mathforge/
    __main__.py
    ui/
    application/
    engine/
    storage/           # later, when history is added
    resources/         # later, styles/icons/fonts as needed
  tests/
    unit/
    integration/      # once needed
  .github/workflows/   # Windows CI
```

A single operation should be implemented end to end before creating more layers or pages. Do not create empty placeholder files for future modules.

## UI specification

Dark navy workspace with restrained violet accents and readable mathematical notation. Desktop baseline: 1280 x 800, resizable, support Windows DPI scaling and keyboard navigation. Proposed tokens:
- App background #10141E
- Panel #171D29
- Input #1C2230
- Border #303747
- Accent #A5A6FF
- Selected surface #292D49
- Main text #E9EDF7
- Secondary text #A0AABD
- Success #6ED6A0; error #FF818B

Layout:
- Left navigation: Calculator, Algebra, Calculus, Equations, Matrices, Graphing; later Probability, Statistics, History and Settings. Only expose shipped pages.
- Top: selected operation, concise controls for variable/domain/precision and shortcuts.
- Main: keyboard-first input, math preview, small symbol palette, Calculate/Cancel, inline input errors, rendered exact result, optional decimal result and copy actions.
- Optional right or bottom dock for plots/history; adjustable width and hideable to maximize working space.
- Status: ready/computing/cancelled/error, offline operation and approximation/domain caveats when needed.
- Use operation-specific inputs (integration bounds, equation variables, matrix editor) rather than one huge form. Avoid decorative badges and placeholder panels.
- Ctrl+Enter to calculate; Esc to cancel; keyboard-accessible result copy and history. Verify contrast, screen scaling, focus order, and window resizing.

## Release roadmap (sequential vertical slices)

Each PR targets main, remains unmerged until the user reviews and merges it. Branch from updated main after the previous prerequisite is merged, or explicitly document independent/dependent changes. No direct commits to main, auto-merge or unrelated refactors.

| PR | Scope | Acceptance |
| --- | --- | --- |
| 00 | Blueprint | Review stack, architecture, scope and UI direction; docs only |
| 01 | Foundation and first working window | Install from clean Python environment; launch a styled Qt window; basic CI/lint/test smoke check |
| 02 | Exact arithmetic end-to-end | Restricted parser, typed result, calculation input/result view; 1/3 + 1/6 = 1/2; parse errors visible; reject arbitrary code syntax; resource limits |
| 03 | Algebra and expression presentation | Simplify/expand/factor; parentheses, powers, roots and trig; exact vs decimal output, copy; domain caveats |
| 04 | Calculus | Derivatives, definite/indefinite integrals, limits; variable/bounds and assumption controls; display arbitrary constant only for antiderivative families; unevaluated results clearly identified |
| 05 | Execution safeguards | Implement/verify supervised worker process, deadlines, cancellation, responsiveness and recovery for expensive calculations; basic safety must already exist before computation features ship to users |
| 06 | Equations and linear algebra | Real/complex selection, conditional/multiple/no solutions, systems; matrix editor, determinant, inverse, rank, eigenvalues with invalid shape handling |
| 07 | 2D graphing | Pan/zoom/reset, plotted expressions with discontinuities and domain-aware sampling, graph controls and labels |
| 08 | Local history/settings | Persistence across restarts, bookmarks, export/clear history, migration/recovery, settings and keyboard polish |
| 09 | Extended scientific modules | Series, complex numbers, discrete math, probability/statistics and numerical methods as separate tested slices |
| 10 | Windows release | Pinned build, offline clean-machine smoke test, DPI/keyboard checks, installer/portable package, license notices and user guide |

Worker containment is part of the initial computational design; PR 05 is hardening and expanded testing, not a license to let earlier features hang. Build a small packaging experiment early to catch dependency issues. Deliver a useful calculator/calculus beta before broadening scope. 3D, notebook projects, differential equations and verified step-by-step solutions are post-MVP candidates. SymPy does not automatically generate reliable pedagogical steps for arbitrary problems, and not every expression has a closed-form answer.

## Quality gates

- Known exact cases: 1/3 + 1/6 = 1/2; derivative of sin(x) = cos(x); integral of x from 0 to 1 = 1/2; limit sin(x)/x at zero = 1; factor x^2 - 1; singular matrix errors.
- Compare symbolic expressions mathematically rather than relying on string formatting; include explicit assumptions and test conditional cases. Do not conflate numeric approximations with exact proofs.
- Verify invalid syntax, unknown functions, division by zero, undefined real values, no/multiple solutions, unevaluated integrals, discontinuities and huge-input rejection.
- Test explicit cancellation/deadlines and subsequent successful calculation. No GUI freeze from expensive calculations. Test safe parsing of paste/import/history input.
- Store regression cases as tests for every defect. Verify Windows paths, local persistence, package launch without Python separately installed, and runtime offline operation.
- Every PR includes goal, layer, files changed, explanation, manual test steps, automated test outcomes, risks/limitations and a reviewable commit. A PR must not claim tests that were not run.

## References

- https://docs.sympy.org/latest/
- https://docs.sympy.org/latest/modules/parsing.html
- https://doc.qt.io/qtforpython-6/
- https://doc.qt.io/qtforpython-6/deployment/index.html
- https://www.sqlite.org/about.html
