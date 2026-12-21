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
