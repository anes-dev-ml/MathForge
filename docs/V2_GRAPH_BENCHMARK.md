# V2 graph accuracy and renderer baseline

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
