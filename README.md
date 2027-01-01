# MathForge

MathForge is an offline desktop mathematics application for Windows. It combines a scientific calculator, symbolic computation, interactive 2D and 3D graphing, and a local library of calculations.

It uses Python, PySide6, SymPy and NumPy. No account or internet connection is required to use the installed application.

![Hardware-accelerated 3D graph of a radial cosine surface](docs/screenshots/graphing-3d.webp)

## Features

- **Calculator:** exact and decimal results, scientific functions, complex numbers, programmer arithmetic and memory registers.
- **Algebra and equations:** simplify, expand, factor, substitute and cancel rational expressions; solve polynomial and supported rational equations and linear systems.
- **Calculus:** derivatives, integrals, limits and checked solution steps for supported operations.
- **Linear algebra:** matrix arithmetic, determinants, inverses, row reduction, eigenvalues, eigenspaces and decompositions.
- **2D graphing:** explicit, implicit, parametric, polar and piecewise curves, animated parameters, intersections and visual calculus.
- **3D graphing:** explicit and implicit surfaces, parametric surfaces and spatial curves, sections and surface calculus.
- **Advanced mathematics:** series, vectors, statistics, probability, interpolation and numerical methods.
- **Local library:** searchable history, favorites, saved presets and preferences.

## Screenshots

| 2D graphing | Scientific calculator |
| --- | --- |
| ![Explicit and implicit curves with detected graph landmarks](docs/screenshots/graphing-2d.webp) | ![Scientific calculation with exact and decimal results](docs/screenshots/calculator.webp) |

| Differentiation | Integration |
| --- | --- |
| ![Symbolic derivative with a product-rule solution step](docs/screenshots/differentiation.webp) | ![Symbolic antiderivative with an integration-by-parts solution step](docs/screenshots/integration.webp) |

## Install on Windows

MathForge targets 64-bit Windows 10/11. When a release is published, its installer, portable ZIP and SHA-256 checksums are available on the repository's GitHub Releases page.

- Installer: run `MathForge-<version>-windows-x64-setup.exe`.
- Portable: extract the entire ZIP and run `MathForge.exe`. Keep the bundled directories alongside it.

The Windows builds are unsigned. Verify their origin and checksums before running them. If no published build is available, run from source instead.

## Run from source

Install 64-bit Python 3.12. Clone or download this repository, then open PowerShell in its root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m mathforge
```

Installation requires internet access to download dependencies. Computation and storage are local. Windows is the primary desktop target.

## Try it

| Workspace | Example |
| --- | --- |
| Calculator | `1/3 + 1/6` |
| Algebra (Expand) | `(x+2)^2` |
| Calculus (Derivative) | `sin(x^2)` |
| Equations | `x^2 - 4 = 0` |
| 2D graphing | `sin(x)`, `x^2+y^2=25` |
| 3D graphing | `sin(x)*cos(y)`, `x^2+y^2+z^2=4` |

MathForge distinguishes exact, approximate, conditional and unevaluated results. Graphs are sampled approximations, and the symbolic engine and solution steps have bounded coverage. It is not a general-purpose theorem prover.

## Documentation

- [Usage and limitations](docs/USAGE.md)
- [Contributing and development setup](CONTRIBUTING.md)
- [Performance benchmarks](docs/BENCHMARKS.md)
- [Windows build and release instructions](packaging/RELEASE.md)
- [Changelog](CHANGELOG.md)

## License

[GNU General Public License v3.0 only](LICENSE) (GPL-3.0-only).

Copyright (C) 2026–2027 MathForge contributors.
