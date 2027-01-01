# Performance benchmarks

MathForge uses a Qt raster renderer for 2D and an OpenGL renderer for 3D on supported desktops. Matplotlib is available as a compatibility renderer. Both rendering and computation costs matter: a fast camera frame does not imply fast resampling.

## 2D graphing

Recorded V2 source-mode measurements on Windows 11, Python 3.12.10, Qt 6.8.3, NumPy 2.2.6, Matplotlib 3.10.3, device-pixel ratio 1.25. These are historical development measurements, not new measurements of the packaged release.

Worker latency (12 iterations; milliseconds):

| Operation | Fresh p50 | Warm p50 | Warm p95 |
| --- | ---: | ---: | ---: |
| Plot | 882.91 | 11.02 | 11.40 |
| Derivative | 674.54 | 5.14 | 5.66 |
| Analyze | 1052.16 | 114.02 | 130.36 |
| Moving plot | — | 10.97 | 11.46 |

Each workload retained one worker process with no retirements.

Rendering (60 iterations; milliseconds):

| Workload | Matplotlib p50 / p95 | Fast Qt p50 / p95 |
| --- | ---: | ---: |
| Pan, no overlays | 28.97 / 31.10 | 10.33 / 11.14 |
| Pan, overlays | 30.58 / 32.51 | 11.25 / 12.11 |
| Trace, no overlays | 5.37 / 9.10 | 8.77 / 9.09 |
| Trace, overlays | 5.37 / 5.97 | 9.20 / 9.62 |

The Qt renderer reduces pan latency in this workload, but Matplotlib may be faster for trace alone. The results do not establish end-to-end frame rates for arbitrary expressions.

## 3D graphing

Earlier native Windows OpenGL preview measurements on the maintainer's AMD Radeon GPU, with three explicit height surfaces:

| Grid per surface | Total vertices | Preview frame swaps/s | CPU scene setup |
| --- | ---: | ---: | ---: |
| 129 × 129 | 49,923 | 59.97 | 118.30 ms |
| 257 × 257 | 198,147 | 59.96 | 534.05 ms |

Frame swaps measure preview camera rendering, not geometry animation throughput or worker IPC latency. The exact GPU model was not recorded in the original table.

## Reproduce

Run from the repository root with the project virtual environment activated:

```text
python benchmarks/graph_render.py --compare-renderers --frames 60
python benchmarks/graph_render.py --navigation-latency --frames 12
python benchmarks/graph_render.py --sampling-only --frames 7
python benchmarks/graph_render.py --navigation-buffer --frames 12
python benchmarks/gpu_surface_preview.py --size 129 --extra-expression "4" --extra-expression "sqrt(9-x^2-y^2)"
python benchmarks/matplotlib_render.py
python benchmarks/math_workspaces.py --frames 6
python benchmarks/math_workspaces.py --steps --frames 6
```

The Matplotlib 3D script measures compatibility-canvas draws in a separate workload; do not compare its draw count directly with GPU frame swaps. Repeat the GPU preview at size 257 if the hardware supports it. Use a native graphical session for GPU measurements. For comparisons, record CPU/GPU, OS, dependency versions, display scaling, workload, frame count and percentile statistics. Offscreen Linux timings and native Windows timings are not interchangeable.

The original milestone logs and detailed acceptance notes remain in Git history. To inspect them:

```text
git show 6cca311a0c789572999afeaee17229275d9a442d:docs/V2_GRAPH_BENCHMARK.md
git show 6cca311a0c789572999afeaee17229275d9a442d:docs/WORKSPACE_AUDIT.md
```
