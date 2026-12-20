# MathForge V2 — Technical audit and approved product specification

**Date:** December 20, 2026  
**Status:** Product direction approved by maintainer on December 20, 2026. Implementation has not begun. This documentation-only PR records the approved baseline and plan. Individual slices, measured targets, designs and release decisions remain subject to review.  
**Baseline:** anes-dev-ml/MathForge, `main` and `v1.0.0`, commit `b73d280ecc85a3812ccd9cf8de26d1e892a5ea1e`.

## 1. Executive decision

Evolve the existing Python/PySide6 modular monolith. Do not rewrite in another language, remove the calculation worker, or build a replacement CAS. V1 is a verified release and must remain downloadable and usable. V2 should dramatically improve everyday mathematical workflows, safe input, graphing accuracy and responsiveness, and task-specific workspaces. Verified explanation rules and local worksheets are valuable follow-ons; do not hold the core release hostage to universal symbolic explanations, general 3D plotting or a comprehensive notebook platform.

### Evidence and scope

- GitHub connector: repository is private, default branch main; PR #11 merged; tag/main compare reports identical, zero differences. [Baseline](https://github.com/anes-dev-ml/MathForge/commit/b73d280ecc85a3812ccd9cf8de26d1e892a5ea1e).
- Retrieved 57 existing text paths (source, tests, build scripts, configs, README and blueprint) using connector; local available source/test/config blobs matched their GitHub SHA-1 Git object hashes. Blueprint read directly from GitHub. This is a review of identified paths, not enumeration of every possible remote tree entry. No root LICENSE was returned by the connector; check repository licensing intent before public distribution.
- Local verified snapshot: **440 tests passed in 28.10 seconds** in the Linux development environment with offscreen Qt; Ruff lint and formatting passed; pip check passed. This is not a Windows benchmark or new native Windows test.
- [Windows CI](https://github.com/anes-dev-ml/MathForge/actions/runs/50574793077) succeeded. [Windows release](https://github.com/anes-dev-ml/MathForge/actions/runs/50575165389) succeeded in package and publish jobs, including install/uninstall and frozen smoke workflow. Artifact metadata: MathForge-windows-x64, 200,248,794 bytes (combined archive, not single installer size). No fresh clean-machine test or artifact download performed in this audit.
- User's nine V1 UI screenshots informed the prior product review; the new technical recommendations are grounded in the actual code. No repository files edited, branch created, commits or PR issued during the original read-only audit.

## 2. Technical architecture audit

### 2.1 Current stack and dependencies

Python >=3.12,<3.13; PySide6 6.8.3, SymPy 1.14.0, Matplotlib 3.10.3, PyParsing 3.2.3, psutil 7.0.0. SQLite is stdlib. Development tools pytest 8.3.5 and Ruff 0.11.13. Explicit release dependency pins in requirements/windows-release.txt, not hash locks. PyInstaller 6.13.0; installer built with Inno Setup 6.

Flow: UI captures immutable CalculationRequest -> synchronous bounded arithmetic or QProcess child -> JSON encode/decode -> calculator facade -> restricted engine operations -> CalculationResult -> UI renders/copies -> LocalStore records request and result. The GUI/worker and storage introduce no network requirement.

| Layer / evidence | Strength | Debt / risk | Decision |
|---|---|---|---|
| `src/mathforge/__main__.py` | Small desktop/worker entry, packaged icon, data fallback and smoke errors | Startup increasingly handles composition and diagnostic branching | Retain composition root; factor only as needed |
| `application/calculator.py` (194 lines) | Immutable request/result, explicit statuses, centralized error mapping | 34 operation members; flat request with expression, calculus bounds, matrix fields and graph bounds; dispatch via operation sets and fallback; result flattened into strings | Keep facade; introduce discriminated request/result variants and operation registry with explicit dispatch |
| `application/protocol.py` (224 lines) | Strict JSON envelope, version 3, duplicate-key rejection, no pickle, budgets 16 KiB request / 128 KiB response | Exact field sets couple all operations; even unrelated requests validate graph bounds; storage depends on same protocol | Separate stable persisted document codec from evolving process codec; preserve legacy decoder |
| `ui/calculation_worker.py` (289 lines) | Child per job, 8 s normal/20 s advanced, 384 MiB worker memory budget, 32 KiB stderr budget, cancellation and failure recovery | GUI-level controller; one task locks entire navigation; process startup cost; stderr discarded intentionally | Maintain process containment; allow bounded scheduling and per-workspace task ownership, generation tokens, diagnostics that exclude expressions by default |
| `engine/` | Qt-independent operations, safe AST interpretation, rational arithmetic, SymPy reuse, domain guards | Several interpreters, grammar differences, output not necessarily re-enterable, no common expression representation | Shared syntax tree and normalization, capability-specific validation and backend adapters; staged migration |
| `ui/main_window.py` (699 lines) | Working interaction, input invalidation, request snapshots, keyboard shortcuts | Owns navigation, fields, calculation routing, result presentation, history, restore, preferences, shutdown. Calculator/algebra/calculus/advanced/equations/matrices share one form | Extract a shell and workspace controllers incrementally; reusable result and editor components; no one-shot rewrite |
| `ui/graph_workspace.py` (369 lines) | Plot segmentation, resample, color, cursor, robust y fit | Four fixed slots, form-first scroll layout, explicit plot/resample, full axes clear, graph request all-or-nothing, no curve identity/version | Independent graph model/controller/sampler/renderer, split panel, incremental updates |
| `ui/theme.py` (206 lines) | Semantic color map, centralized QSS, Fusion and Segoe UI | Global rules impose large padding/fonts even on dense forms; dark only; focus coverage/contrast not audited | Semantic dark/light tokens, compact component-level variants and visual review |
| `ui/math_renderer.py` | Offline MathText/STIX fonts, bounded raster dimensions, Unicode/plain fallback | Pixmap result, not an interactive expression editor; restricted TeX support, copy may lose semantic domain | Separate renderer from math; keep fallback; add structured result/insert pathway |
| `storage/local_store.py` (437 lines) | Transactional sqlite3, schema guard, caps, validated data, local fallback | Schema 1; no forward migration; stores worker request envelope v3; history result string, no plot points or notes structure; one invalid row can block list | Copy-backed migration, stable versioned payloads, row-level recovery, offline export; keep SQLite |
| `ui/library_workspace.py` (326 lines) | Search, favorites, presets, preferences | Table-based and tightly coupled to store; restore uses operation-specific wiring; no notebook model | History dock, library controller, separate settings and later worksheets |
| `packaging/`, `.github/workflows/` | Successful Windows standalone GUI + console worker; smoke tests; tagged publish; checksums | Duplicated dependencies/bundle size, unsigned, version pins not hashes, license review, only offscreen CI smoke | Keep known-good release mechanism; packaging gate early after new dependency; clean Windows VM review |

Source links: [application](https://github.com/anes-dev-ml/MathForge/tree/v1.0.0/src/mathforge/application), [engine](https://github.com/anes-dev-ml/MathForge/tree/v1.0.0/src/mathforge/engine), [UI](https://github.com/anes-dev-ml/MathForge/tree/v1.0.0/src/mathforge/ui), [storage](https://github.com/anes-dev-ml/MathForge/tree/v1.0.0/src/mathforge/storage), [packaging](https://github.com/anes-dev-ml/MathForge/tree/v1.0.0/packaging), [blueprint](https://github.com/anes-dev-ml/MathForge/blob/v1.0.0/docs/PROJECT_BLUEPRINT.md).

## 3. Mathematical engine audit

### Capabilities and restrictions

- Arithmetic: exact rationals and decimal literals, five basic operators, integer powers. Length 512, AST nodes 128, depth 32, literal digits 64, exponent magnitude 128, rational size 4096 bits. Synchronous only because tightly bounded. `sin(pi/2)` is rejected by this workspace.
- Polynomial algebra: simplify/expand/factor over rationals; variables a,b,c,t,x,y,z; at most 3, degree 12, terms 64, coefficient size 512 bits. Rejects rational functions, noninteger/negative variable powers and transcendental functions rather than silently losing domain constraints. `(x^2-1)/(x-1)` returns invalid.
- Single-variable real calculus: derivative (orders 1–10), exact antiderivative with +C, finite definite integrals after continuity proof, one-sided/two-sided/infinite limits. Explicit L'Hôpital checks domain, indeterminate form, derivative denominator nonzero and continuity; up to five differentiations. Complex calculus, multivariable expressions and improper integrals unsupported. The derivative of x*y w.r.t. x rejects y rather than assuming it constant.
- Real-function grammar: whitelisted single-argument trig/inverse trig, exp, ln/log, sqrt, abs, hyperbolic functions, pi/e. Explicit multiplication required. Fractional powers conservatively restrict negative bases, variable powers require positive bases. Preserves original domain guards across cancellation. Conditions, assumptions and typed domain provenance must survive future transformations.
- Equation solving: exact polynomial single-variable real/complex roots; linear systems up to six equations, up to three variables. `sin(x)=0` rejected. No general transcendental equations, nonlinear systems or inequalities.
- Matrices: 6x6 rational matrices, 4x4 eigen problems; determinant/inverse/rank/RREF/eigen/add/multiply/transposition. Shape errors, singularity and size constrained. No symbolic entries, row-operation proof or numeric decomposition.
- Advanced: bounded Taylor (1–10), finite sequences ≤50 and sums ≤200, Gaussian rational arithmetic, vectors ≤6, combinations/permutations n≤200, descriptive population statistics ≤64 values, numerical integral and bracketing bisection root. Numerical quadrature explicitly not guaranteed error bound. No unified precision controls, probability distributions, symbolic ODE, Fourier/Laplace.
- Status set includes exact, approximate, conditional, unevaluated, divergent, invalid, undefined, resource limit, timeout, cancel and failure. Keep these distinctions, especially signed infinity versus nonexistent limits and approximate numeric results versus proof.

### Concrete cross-workspace issues

1. Users must know which parser to select before entering their mathematics. Same syntax has inconsistent capabilities across calculator/algebra/calculus.
2. Result text is not an editable typed expression. Example antiderivative of x² returns `C + x**3/3`, but uppercase C is unsupported by the lexer for reuse. Other SymPy forms (sets, special functions and matrices) also require explicit representation or an unsupported-conversion message.
3. Result note is not a structured proof. L'Hôpital can report number of steps per side but cannot yet show each certified transformation.
4. Domain complexity is a correctness problem, not simply missing features. A rule that cancels (x²-1)/(x-1) must preserve x≠1. A derivative of abs(x) must flag differentiability at zero. An indefinite integral should preserve separate constants on disconnected intervals. Verify cases mathematically; do not blindly label any SymPy object exact.
5. Some limits are conservative and intentionally reject valid inputs. Relax limits only with benchmarks and explicit resource/error behavior, not by removing bounds or using unrestricted parse_expr/eval.

## 4. Graphing engineering audit and mandatory fix

Current graph contracts: explicit real x functions, four maximum, x range ±10,000, minimum width 0.001; 384 proportional cells, 512 points per curve, up to 48 domain components, y cap 10^12. SymPy continuity components plus preserved guards, scalar math lambdify on sanitized symbolic expressions. Matplotlib redraws axes and plots each separated segment. View changes require manual resample. Graphing presets store expression/color/x-range; not full viewport, sliders or plot geometry. A bad expression can reject the whole graph request.

**Observed aliasing counterexample:** sample_graph(("sin(192*pi*x)",), -1, 1) returned one segment, 385 points, max |y|=1.166198002332038e-13 and empty per-curve note. True peak is 1, e.g. x=1/384, and the interval spans 192 periods. All uniform samples align with zeros. Merely changing the plot backend cannot recover missed oscillation. Another read-only probe: 1/x and x/x on [-1,1] correctly returned two segments. Preserve that discontinuity behavior.

Proposed pipeline:

1. Stable expression-row ID, source text, parsed safe expression, parameter context, style and visibility. Separate draft from last valid expression. Invalid row never clears unrelated valid curves.
2. Viewport in data coordinates plus canvas physical pixel width/height, target error, sample budget, request ID/revision. Do not use mutable UI widget states as math model.
3. Analyze domain and known singularities; identify periods/frequencies where feasible. Allocate samples across continuity components and add deterministic staggered probes. Subdivide using screen-space error/curvature plus probes; guard each evaluation. Midpoint-only subdivision can also alias. Unknown pathological functions admit no universal finite-sampling guarantee. Report unresolved intervals or high-frequency/underresolved region instead of drawing false certainty. Refuse unsupported regions conservatively.
4. Return bounded segments, open/closed boundary metadata where verified, missing intervals, sample count, method and resolution status. Numeric coordinates are approximate; never label visible pixels exact.
5. Coalesce/debounce viewport/expression changes (proposed 180–250ms), latest request wins, one active graph worker plus one replaceable pending request. Cancel/ignore stale revisions; preserve last valid curve with a stale badge during recomputation. Never record every pan/slider tick as history.
6. Renderer receives validated numeric points only. Preserve x/y view, update curve artists in place, wheel/pan/reset/fit and cursor nearest curve; keyboard controls and per-curve styles. Provide optional export through a separate adapter. Benchmark Matplotlib optimized artists vs PyQtGraph; do not commit to another dependency before performance and frozen build gates.

Benchmark proposal (not measured): reference Windows 11 x64, 8 logical cores, 16 GiB RAM, 1920x1080, 100% and 150% DPI, release build, named hardware and dependency manifest. Cases 1, 4 and 10 curves, 2k/10k points per curve under bounded transport, rational holes, tan, exp, sin(192*pi*x), sin(1/x) and large range. Measure cold boot, warm first plot, p50/p95 frame time, time to latest valid result, worker memory, final IPC size and cancellation. Compare same samples/view across renderers. Proposed gates p95 frame ≤33ms for pan/zoom of existing ordinary curves with 10×2k points; p95 time to first valid ordinary plot ≤700ms warm (including debounce), with explicit progress for expensive domain proofs; cancel immediate UI feedback ≤100ms and terminal cleanup ≤1s for normal kill path; no stale result accepted. If measurements fail, adjust cap/implementation, document and agree new target rather than misreport. No Windows latency benchmark was run here.

## 5. Prioritized requirements

P0 = must ship in 2.0.0; P1 = ship if core gates met or 2.1; P2 = later. Scope approved; requirements are not yet implemented.

| ID | Priority | User-facing requirement | Acceptance test |
|---|---|---|---|
| R01 | P0 | Offline Windows app and V1 compatibility | Install on clean Windows without Python; disconnected network; perform fraction/calculus/graph, no outbound request; import V1 history/presets; failed migration leaves original intact |
| R02 | P0 | Professional resizable shell, grouped navigation, workspace tabs, independent drafts | At 1280×800 and 1920×1080 100/125/150/200% scaling, primary controls visible; at 760×480 compact fallback scrolls without clipping; 3 tabs retain drafts/options/results; navigation remains available during task |
| R03 | P0 | Keyboard-first mathematical input, toolbar, implicit multiplication for explicitly supported syntax | 2x, 2(x+1), sin(x), π, fraction/power/root templates normalize consistently; undo/redo/caret, paste, error spans; ambiguity handled explicitly; existing V1 input remains accepted |
| R04 | P0 | Exact/approx result and reuse | 1/3 exact, requested decimal approximation with precision label; copy plain/LaTeX, insert supported structured result; domain/assumptions visible; unsupported conversion explains reason |
| R05 | P0 | Interactive 2D plotting, dynamic rows, visibility, parameters, live viewport | Add/reorder/delete/toggle at least 10 rows within configured budget, slider a in a*sin(x), pan/zoom auto-resample, valid curves survive invalid row, stale jobs discarded |
| R06 | P0 | Numerical fidelity | No bridging verified poles (1/x, tan, x/x hole), square root respects domain, high-frequency counterexample resolved or explicit warning; known ordinary curves within agreed pixel error metric; graph status distinguishes unresolved interval |
| R07 | P0 | Redesigned calculator/algebra/calculus/equations/matrices/advanced with task-appropriate displays | V1 operations still available and regression-tested; scientific calculator constants/functions, structured parameters, readable matrices, clear exact/approx/domain states; no operation hidden behind unsupported field |
| R08 | P0 | Local settings/history and data preservation | Search/filter/restore/favorites/presets; theme, precision/angle mode where applicable; explicit delete/export; round-trip V1 samples and invalid row recovery; local data remains after uninstall |
| R09 | P0 | Responsiveness and accessibility | Keyboard-only key workflows; named controls, focus ring, text labels not color alone; no modal block while worker active; repeated edits/cancel/restart; label contrast ≥4.5:1 for ordinary text, ≥3 for large text and essential boundaries; Windows high DPI |
| R10 | P0 | Safe parsing/worker isolation | Reject attributes/calls outside whitelist, injection, invalid imports and oversized requests; fixed protocol framing, no raw eval/unpickle; time/memory/output boundaries; recover after adversarial jobs |
| R11 | P1 | Graph markers/roots/intersections/extrema, tangents, derivative and area | Known roots/intersections tested against analytic cases; distinguish numerical marker estimates; no invented root at poles; signed integral vs geometric area clearly distinct |
| R12 | P1 | Extended safe rational algebra, multivariable derivative, transcendental solves | Rational simplification preserves holes; partial derivatives respect declared variables; solution sets distinguish empty/finite/infinite/conditional; bounded domain assumptions |
| R13 | P1 | Verified step-by-step rules | Product/chain/power, basic polynomial integral, verified L'Hôpital, RREF; each transformation checked and labeled; no fabricated steps, unsupported returns result only |
| R14 | P1 | Local worksheets | Open/save text/math/graph cells with versioned bounded JSON, atomic save and autosave recovery, reopen without evaluating untrusted content, PDF/LaTeX export as separate sub-slice |
| R15 | P2 | Probability distributions, regression, numerical decomposition, advanced calculus, ODE/Fourier/Laplace, polar/parametric/implicit/3D | Separate specs and independent reference tests; not in core 2.0 exit criteria |

## 6. Architecture decisions (approved direction)

ADR-01 — KEEP Python 3.12, PySide6 Widgets, SymPy, SQLite and two-executable Windows release. Avoid C++ rewrite, server, hosted API, LLM dependency, plugin platform and remote DB. Reassess only with measured bottlenecks.

ADR-02 — Separate presentation state from computation: shell/navigation owns active workspace/tab and commands; each workspace owns a model (draft, result, job state); components render that state. Composition root injects calculator/task service/store; no engine import of Qt or storage. Reuse widgets when semantics are shared, not one giant form or inheritance hierarchy.

ADR-03 — Separate syntax from semantics. Define a small safe expression grammar and immutable AST (number, symbol, operator, whitelisted call, later structured math constructs), spans for errors; tokenize implicit multiplication and Unicode intentionally. Normalize to canonical safe source; build SymPy from validated nodes. Preserve original AST/domain conditions and variable assumptions. Never evaluate untrusted source or raw imported LaTeX as code. Start with parser compatibility adapter; migrate one operation at a time. For visual editing start with native text + templates/live typeset preview; standalone structural editor prototype only if caret/selection/undo, IME, accessibility and offline packaging pass. Do not promise universal LaTeX parsing.

ADR-04 — Typed application contracts: operation-specific payloads (e.g., ArithmeticInput, CalculusInput, MatrixInput, GraphInput) with common job ID/revision and explicit settings; result variants scalar, expression, solution set, matrix, sampled graph, diagnostic/steps. Use bounded, versioned JSON DTOs, not serialized SymPy pickle. Distinguish computational truth from display formatting. Keep V1 facade/decoder during transition; store persistent operations independently of transport.

ADR-05 — Worker scheduling: retain child-per-job as safe baseline, one heavy job at a time initially; allow tab editing/navigation while running, route response by job ID, workspace ID and revision. Coalesce low priority live plots/previews; cancel stale graph/preview work; no unbounded queues. Benchmark startup before considering warm worker pool; if adopted, recycle workers and enforce wall/memory limits including process tree. No GUI thread waits except bounded close. No arbitrary code.

ADR-06 — Graph backend decision after prototype comparison. Candidate Matplotlib optimize artists, or PyQtGraph for viewport/canvas; mathematical sampler independent of renderer, Matplotlib remains for export if useful. Introduce at most one dependency per slice and test frozen GUI and worker. Avoid OpenGL mandatory path; offer fallback if used.

ADR-07 — Data compatibility: keep V1 AppData and stable installer tag untouched. Before schema or payload change use separate V2 preview data location, copy/import V1 snapshot with SQLite backup API, validate counts/status/colors/preferences then migrate transactionally. Never downgrade or overwrite V1 db. Final upgrade UX explicit, backup/export, restoration path; avoid concurrent V1/V2 writing same DB. Persist documents with separate version and bounded validation; no auto execution; atomic temp+replace; history migration decode v3 envelope and retain source. Rollback is using preserved V1 data, not automatic reverse migration. Future row corruption should be quarantined/reported rather than failing all rows. Keep local SQL and caps, add pagination only with evidence.

ADR-08 — Reasoning engine: deterministic small rule registry with structured Step(before, after, rule, assumptions, verification status). Validate transformations using independent identities or exact residuals/domain checks; not every CAS output admits pedagogical derivation. If verification fails, show unevaluated/unavailable explanation. Avoid LLM or invented proofs.

ADR-09 — Release safety: leave v1.0.0 tag immutable; PRs targeting main, unmerged until user review. Approve specification first. After review, development prerelease version 2.0.0aN or separate version metadata/preview workflow; existing tag regex matches all v* but build script accepts numeric triples only. Change tag rules/version check and installer AppId/data path for preview before creating prerelease tags; publish preview only when intentional and separate from stable. Keep release workflow on substantial slices; add deterministic lock with hashes and pinned compiler/runner evidence if practical; license/signing decision for public distribution. No runtime edits in the audit or specification PR.

## 7. Design system and UX plan

### Identity and color

Keep the supplied gold infinity M icon. Proposed default Forge dark theme: background #101218, sidebar #171A22, surface #1B202A, input #232936, outline #373E4D, foreground #F2F3F7, muted #AAB3C2, brand/primary #D4B16A with dark ink #15171E, selected #352E23, focus #F4CE80, success #6ED6A0, error #FF818B, warning #F5BE76. Preserve familiar V1 violet accent as a selectable theme; make light theme with independently validated contrast. Graph palette independent of brand accent (lavender, mint, coral, sky, amber, cyan, with line-style alternatives). These are initial design tokens within the approved art direction, not a completed contrast audit or final visual implementation.

Typography: Segoe UI/system fallback, 14 logical px regular/control, 12 secondary, 16 section title, 22/24 heading, 18–24 typeset math; scalable accessibility preference. Use 4/8/12/16/24 spacing scale, 6–8 radii, single-pixel borders, 30–36 px control height, 32 px toolbar buttons, visible 2px focus. Density variants for table/matrix, not excessive whitespace. Icons consistent monochrome with text/accessible names; real purpose only, no filler badges or numbering.

### Shell

Native title/menu bar; grouped left rail (~48 px collapsed, 200–240 px expanded), top tab bar, central workspace with optional resizable output/inspector and history docks. Remember geometry/dock state per screen, restore visible if monitor changes. Avoid double navigation; sidebar opens/focuses tabs, tabs represent actual working sessions. Graphing uses horizontal splitter with row list 280–360 px and canvas remaining space, optional collapsed analysis dock. At 1280×800 central graph target ≥65% available workspace area with expression list open. Compact mode collapses optional inspector. No global outer graph scroll region; only expression list/inspector scroll. Long results may internally scroll; never clip controls. Don't present empty placeholders for future features.

Task-specific patterns:
- Calculator: compact exact/decimal result, scientific keypad with keyboard entry, recent stack and result reuse.
- Algebra: transformation toolbar, original/normalized expression, result and domain restrictions, send to graph/calculus.
- Calculus: operation segmented tabs, bound/order/direction fields only when relevant, typeset result, optional preview/steps panel.
- Equations: editable equation rows, variable/domain controls, explicit solution-set states.
- Matrices: resizable grid, dimensions, TSV paste with validated preview, structured result grid/export, keyboard navigation.
- Advanced: grouped modules (series/discrete/vectors/complex/numerics/statistics), searchable operation list and specialized controls.
- Library: entries list + details, search/filters, favorites/presets, meaningful empty state, settings separated. Notebooks later.

Command model: existing Ctrl+Enter compute, Esc cancel, Ctrl+L focus expression; Ctrl+Tab tab navigation, Ctrl+W close tab with unsaved draft guard, Ctrl+Z/Y undo/redo in editor, Ctrl+S save preset/document, accessible tooltips and command search only if useful. Test conflicts with native clipboard/selection shortcuts. Avoid firing a global calculate shortcut from library/setting dialogs.

### Design deliverables and validation

Before shell PR, review and approve 3 reference screens (calculator, calculus, graph), tab/compact/empty/busy/error states, theme tokens, keyboard map. Use actual Qt screenshots at dimensions, not only static concept. Visual inspection at 100/125/150/200% Windows DPI with normal and long results, long German/French-like text, high contrast, dark/light, keyboard-only. Add stable object names for important controls. Automated geometry/focus checks plus manual screenshot review; screenshots offscreen alone cannot prove Windows text scaling.

## 8. Vertical-slice roadmap

All PRs branch from current reviewed main; target main, left unmerged. No direct commit to main. Each slice includes specification, scoped changes, unit/integration/GUI tests, local run instructions, risks, measured evidence and screenshots where UI changes. PR numbering below is the intended sequence, not a guarantee of GitHub numbering.

| PR / milestone | Goal and likely layers/files | Exit criteria / dependencies | Suggested commit |
|---|---|---|---|
| 12 / V2.0 foundation | Docs only: V2 scope, ADRs, baseline contract fixtures and benchmark protocol spec (not code yet) | Maintainer approves P0 scope, design direction, V1 preservation, release/rollback rules | docs: specify MathForge V2 |
| 13 / safety baseline | tests; storage codec + focused migration prototype; runtime environment / CI isolation | v3 payload fixture, V1 DB import snapshot, atomic rollback, future/corrupt data tests, source+frozen regressions | refactor: preserve V1 data contracts |
| 14 / desktop shell | ui/main_window + ui/workspace shell/controller only new files used; theme tokens; calculator vertical slice | Calculator behavior preserved; tab open/close/draft isolation; contrast, compact, DPI review; no dummy workspaces | feat(ui): introduce workspace shell |
| 15 / editor & scientific calculator | engine/parsing, application contracts, reusable expression input/result components | explicit multiplication parity, safe shorthand and templates, scientific functions, exact/approx, consistent diagnostics, result insertion supported; malicious inputs rejected | feat(editor): add structured math input |
| 16 / graph research & safety | engine/graphing, graph fixtures, benchmark harness, optional candidate render experiment | aliasing regression, holes, error/undersampling flags, reference measurements for candidate backends, choose ADR based on evidence | fix(graph): validate adaptive sampling |
| 17 / graph interactive slice | graph model/controller/renderer; worker queue/revisions; graph persistence | ≥10 rows with bounded budget, sliders, gesture/live updates, per-row error, no stale response, benchmarks, frozen package smoke | feat(graph): interactive graph workspace |
| 18 / calculus & algebra | independent workspaces, parse adapter, result model, domain tests | every V1 operation restored, task-specific parameters, copy/plot/restore, determinant of correctness under assumptions; no new unsupported false-precise statuses | feat(ui): redesign algebra and calculus |
| 19 / equations/matrices/advanced | specialized controllers/screens, grid clipboard validation, operation registry | V1 parity, invalid input safe, accessible editor, groups and results, cancel/recovery | feat(ui): redesign scientific workspaces |
| 20 / history/settings | storage services, library UI, theme/precision/angle preferences, exports | V1 import and restore, settings persist, valid history export, favorites/delete, safe atomic migrations; corruption recovery | feat(storage): improve local library and settings |
| 21 / optional analysis | graph markers and verified steps for narrow rules | analytic oracles, explicit conditions; if not ready, defer 2.1 | feat(math): add verified analysis tools |
| 22 / optional worksheets | local versioned worksheet file, typed cells, recovery | import validation, atomic save, reopen and rollback; if not ready, defer 2.1 | feat(documents): introduce local worksheets |
| 23 / V2 release candidate | pyproject/lock, release workflow, installer, smoke, docs | clean machine offline and upgrade tests, all P0, telemetry-free, benchmarks and UI review, user approves tag | release: package MathForge 2.0.0 |

PR estimates intentionally not date promises; use reviewable scope. Split PR 18/19 if necessary; avoid placeholder packages and simultaneous changes to grammar, graph, storage, and visual editor. Graph fidelity PR precedes graph features. Introduce scheduling only when live graph needs it. Optional PRs do not block V2 core.

## 9. Verification and acceptance matrix

Existing tests: 440 collected and passed on snapshot; arithmetic independent Fraction oracle, graph scalar oracle and domain/poles, calculus and advanced cases, matrices/equations, protocol rejection/size, worker fault injection/cancellation/timeouts/memory/recovery, UI and storage corrupt/future/locked, release icon/startup/report. Strong baseline, not coverage percentage. Keep V1 fixtures and behavior; update UI assertions deliberately rather than deleting tests. Current tests use widget internals extensively, so refactors need user-action contract tests plus pure model tests. No coverage percentage or benchmark measured.

New gates:
- Mathematical conformance: compare rational arithmetic with independent Fraction; polynomial identities with substitution and symbolic equivalence plus domains; derivative finite difference as sanity check only, integral differentiation/back substitution, matrix invariants (A*inverse(A)=I, RREF pivots, eigen residual). Limit direction and nonexistence cases, abs, canceled holes, infinity, complex versus real. Numeric oracle tolerances and explicit error interpretation. Seeded property tests; fuzz safe tokenizer/protocol/import under time/size caps. Never use blind string matching as sole verification of equivalent math.
- UI: keyboard-only calculator -> calculus -> graph -> restore history; multi-tab draft/result retention, field validation, cancel while switching tabs, stale replay; graph renders in visible canvas, no clipping at target sizes/DPI; accessible names and color contrast; manual visual review on Windows. No autosave of every graph tick.
- Data: migration on a fixture with old history, favorites/presets/graph colors, locked/future/corrupt database; compare original backup hashes, counts and semantic restore; interrupted migration rollback; export/import roundtrip, cross-instance conflict strategy, unplug/offline. No V1 database deletion.
- Worker: rapid 100 edit/viewport events coalesce to bounded queue; result with wrong request ID never displayed; repeated timeouts/errors and subsequent correct answer; cleanup on close, resource ceiling and bounded payload decode; avoid unsafe persistent-state reuse. Test full frozen Qt/QProcess, not just Python CLI.
- Graph: analytic pixel-space tests ordinary reference functions; alias counterexample resolves/reports undersampling; disconnected domains correct; parameter revisions, markers estimates, no spurious joins; p95 latency/frame targets (section 4) with actual machine metadata.
- Release: normal CI in isolated venv as appropriate, frozen GUI and console worker verification, real installer/install/upgrade/uninstall in clean disposable VM, portable ZIP extracted and smoke-tested, no installed Python available, network disconnected, user data retained on uninstall, artifact integrity hashes, version/tag match; third-party license decision before public release, signature/reputation communicated. One automated workflow passed for V1 but not substitute for human clean-machine review.
- Baseline guard: V1 tag unchanged; review PR targeting main; no auto-merge, no automatic public tag. V2 release only after all P0 requirements accepted, no data-loss/incorrect-result unresolved P0 defects, signed-off manual workflows, documented known limitations. P1/P2 may move to later minor releases.

## 10. Risks and decisions pending

| Risk | Severity | Mitigation |
|---|---|---|
| Domain loss from canonicalization or CAS simplification | Critical | Original AST/guards, exact conditions, regression fixtures; unevaluated if not established |
| Invisible aliasing / misleading graph | Critical | Multiple probes, period-aware resolution, domain segmentation, report unresolved regions; no finite ideal guarantee |
| V1 persistence breaks when protocol changes | Critical | Stable persisted codec, v3 fixture/import, side-by-side preview DB, backup and rollback |
| UI rewrite regresses every workspace | High | One calculator slice first, shared components incrementally, existing tests and UI feature parity |
| Live plot queues or stale response | High | Debounce, generation tokens, bounded scheduler, cancellation and resource budgets |
| Rich editor adds WebEngine or native dependencies and huge bundle | High | Native text/templates first, prototype offline keyboard/accessibility, frozen benchmark before dependency |
| Overgrown feature scope and unreliable steps | High | P0/P1/P2, deterministic rules only, no universal proof claims |
| Preview installer overwrites V1 | High | Separate identity/path/data; frozen upgrade and uninstallation checks, explicit maintainer approval |
| Public redistribution obligations/unsigned binaries | High before public release | Upstream notice/source/license and signing review; not legal compliance certification |
| Unmeasured latency and cross-DPI UI | Medium–high | Named Windows benchmark and visual acceptance suite |

**Maintainer approval recorded:** the core V2 scope (R01–R10), dark-gold default with V1 violet option plus light theme, Qt Widgets with a graph backend bake-off, side-by-side V2 preview data/installer with explicit V1 import, and sequential PR-based delivery were approved on December 20, 2026. This records product direction, not implementation acceptance. The next slice begins only after this specification PR is reviewed and merged. Backend selection is deferred until measurements exist; no V2 release gate has passed merely because the plan was approved.

**Final recommendation:** build professional, accurate daily mathematics before breadth. The most urgent engine defect is aliasing; the most urgent architectural boundary is persistence vs worker protocol; the greatest user-facing improvement is the new shell/editor plus interactive graph. Document first, preserve V1, then deliver slices.
