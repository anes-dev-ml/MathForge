"""Exercise the actual GPU canvas with the production surface sampler."""

import argparse
import json
from time import perf_counter

from OpenGL.GL import GL_RENDERER, glGetString
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from mathforge.engine.parametric_surfaces import sample_parametric_geometry
from mathforge.engine.surface_analysis import surface_intersection, surface_section
from mathforge.engine.surfaces import (
    SURFACE_SIZE,
    SURFACE_SIZES,
    ParametricMesh,
    SurfaceMesh,
    VolumeMesh,
    is_implicit_surface,
    parametric_kind,
    sample_surface,
)
from mathforge.engine.volume_surfaces import sample_volume_surface
from mathforge.ui.gpu_surface_canvas import GpuSurfaceCanvas
from mathforge.ui.surface_renderer import SurfaceLayer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expression", default="sin(x)*cos(y)")
    parser.add_argument(
        "--extra-expression",
        action="append",
        default=[],
        help="Additional surface or curve (repeat up to three times).",
    )
    parser.add_argument("--size", type=int, choices=SURFACE_SIZES, default=SURFACE_SIZE)
    parser.add_argument("--wireframe", action="store_true")
    parser.add_argument(
        "--intersection",
        action="store_true",
        help="Highlight the crossing of the first two sampled surfaces.",
    )
    parser.add_argument("--volume-z", nargs=2, type=float, default=(-5, 5))
    parser.add_argument("--section-z", type=float, help="Highlight first surface at z=value.")
    parser.add_argument("--interactive", action="store_true")
    args = parser.parse_args()

    expressions = [args.expression, *args.extra_expression]
    if len(expressions) > 4:
        parser.error("Use at most four surfaces.")
    if args.intersection and len(expressions) < 2:
        parser.error("Intersection needs two surfaces.")
    implicit = [is_implicit_surface(expression) for expression in expressions]
    kinds = [parametric_kind(e) for e in expressions]
    if args.intersection and (any(implicit[:2]) or any(kinds[:2])):
        parser.error("Pairwise intersections currently require two explicit surfaces.")
    if args.intersection and args.section_z is not None:
        parser.error("Choose one analysis overlay.")
    if args.section_z is not None and kinds[0] == "curve":
        parser.error("Curve crosses a plane at points; use Analyze in the workspace.")
    sample_start = perf_counter()
    meshes = [
        sample_parametric_geometry(expression, (-5, 5, -5, 5), size=args.size)
        if kind
        else sample_volume_surface(expression, (-5, 5, -5, 5), args.volume_z, size=args.size)
        if volume
        else sample_surface(expression, -5, 5, -5, 5, size=args.size)
        for expression, volume, kind in zip(expressions, implicit, kinds, strict=True)
    ]
    sample_ms = (perf_counter() - sample_start) * 1000
    app = QApplication([])
    view = GpuSurfaceCanvas()
    view.resize(1000, 700)
    view.setWindowTitle("MathForge — experimental GPU surface")
    scene_start = perf_counter()
    colors = (None, "#66C7DF", "#E88B95", "#8BD5A6")
    view.set_scene(
        tuple(
            SurfaceLayer(index, mesh, colors[index], args.wireframe)
            for index, mesh in enumerate(meshes)
        ),
        fit=True,
    )
    scene_ms = (perf_counter() - scene_start) * 1000
    analysis_ms = 0.0
    segments = 0
    if args.intersection:
        analysis_start = perf_counter()
        result = surface_intersection(meshes[0], meshes[1])
        view.set_overlay(result.segments)
        analysis_ms = (perf_counter() - analysis_start) * 1000
        segments = len(result.segments)

    section_ms = 0.0
    section_segments = 0
    if args.section_z is not None:
        start_section = perf_counter()
        result = surface_section(meshes[0], "z", args.section_z)
        view.set_overlay(result.segments)
        section_ms = (perf_counter() - start_section) * 1000
        section_segments = len(result.segments)

    frames = 0
    start = None
    timer = QTimer()
    timer.setTimerType(Qt.TimerType.PreciseTimer)

    def count():
        nonlocal frames
        if start is not None:
            frames += 1

    def tick():
        elapsed = perf_counter() - start
        if elapsed >= 15:
            timer.stop()
            print(
                json.dumps(
                    {
                        "expression": args.expression,
                        "expressions": expressions,
                        "surfaces": len(meshes),
                        "resolution": args.size,
                        "vertices": sum(
                            len(m.vertices) if not isinstance(m, SurfaceMesh) else args.size**2
                            for m in meshes
                        ),
                        "valid_cells": sum(
                            sum(sum(row) for row in m.cells)
                            for m in meshes
                            if isinstance(m, SurfaceMesh)
                        ),
                        "implicit_triangles": sum(
                            len(m.faces) for m in meshes if isinstance(m, VolumeMesh)
                        ),
                        "implicit_resolutions": [
                            m.resolution for m in meshes if isinstance(m, VolumeMesh)
                        ],
                        "parametric_triangles": sum(
                            len(m.elements)
                            for m in meshes
                            if isinstance(m, ParametricMesh) and m.kind == "param"
                        ),
                        "curve_segments": sum(
                            len(m.elements)
                            for m in meshes
                            if isinstance(m, ParametricMesh) and m.kind == "curve"
                        ),
                        "parametric_resolutions": [
                            m.resolution for m in meshes if isinstance(m, ParametricMesh)
                        ],
                        "sample_ms": round(sample_ms, 2),
                        "scene_setup_ms": round(scene_ms, 2),
                        "intersection_segments": segments,
                        "intersection_setup_ms": round(analysis_ms, 2),
                        "section_segments": section_segments,
                        "section_setup_ms": round(section_ms, 2),
                        "duration_seconds": round(elapsed, 2),
                        "completed_frames": frames,
                        "fps": round(frames / elapsed, 2),
                    },
                    indent=2,
                ),
                flush=True,
            )
            app.quit()
            return
        view.setCameraPosition(azimuth=-55 + elapsed * 30)

    def begin():
        nonlocal start
        if not view.isValid():
            print("No valid OpenGL context. The production Matplotlib renderer is unchanged.")
            app.exit(2)
            return
        view.makeCurrent()
        try:
            renderer = glGetString(GL_RENDERER)
            print("OpenGL renderer:", renderer, flush=True)
        finally:
            view.doneCurrent()
        if not args.interactive:
            start = perf_counter()
            timer.start(16)

    def failed(reason):
        print(f"GPU preview failed: {reason}", flush=True)
        timer.stop()
        app.exit(2)

    view.rendering_failed.connect(failed, Qt.ConnectionType.QueuedConnection)
    view.frameSwapped.connect(count)
    timer.timeout.connect(tick)
    view.show()
    QTimer.singleShot(1500, begin)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
