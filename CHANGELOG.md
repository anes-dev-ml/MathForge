# MathForge changelog

## 2.0.0

A major update to the offline mathematical workstation for Windows.

### Calculator and mathematical tools

- Scientific calculator with radians, degrees and gradians, exact answers,
  adjustable significant digits, scientific and engineering notation.
- Complex number mode with rectangular results, magnitude, principal argument,
  conjugation and supported complex functions.
- Programmer mode with signed and unsigned 8-, 16-, 32- and 64-bit arithmetic,
  bitwise operators and decimal, binary, octal and hexadecimal representations.
- Separate answer and memory registers for each calculator context.
- Expanded algebra, calculus, equation, matrix and advanced operations, with
  verified solution steps for supported problems.

### Graphing and performance

- Fast Qt raster 2D rendering, buffered navigation and multiple expressions.
- Explicit, implicit, polar, parametric and piecewise curves, parameters and
  animation, graph analysis and visual calculus.
- Hardware-accelerated OpenGL 3D rendering by default, with height surfaces,
  implicit surfaces, parametric surfaces and curves.
- Automatic compatibility rendering if acceleration cannot initialize or
  fails; both workspaces retain a Matplotlib option.

### Reliability and usability

- Bounded native calculation threads to prevent Windows worker memory failures
  on ordinary 2D and 3D plots.
- Shared solution-step viewer with compact-window layout fixes.
- Local history, favorites and presets, including calculator and graph contexts.
- Preserved V2 data location and protection of existing V1 databases.
- Offline Windows installer and portable build workflow with frozen GUI,
  worker and installer smoke checks.

Results and supported input syntax remain bounded. Native GPU rendering depends
on the graphics driver, and the Windows distributions are unsigned. See
[the README](README.md) for usage and limitations.

## 1.0.0

First Windows release: exact arithmetic, core symbolic mathematics, graphing,
local history and an offline desktop distribution.
