"""Independent symbolic graph landmark regressions."""

import pytest

from mathforge.application.calculator import CalculationOperation, CalculationRequest, calculate
from mathforge.application.calculator import CalculationStatus as Status
from mathforge.application.protocol import decode_result, encode_result
from mathforge.engine.graph_analysis import MAX_LANDMARKS, analyze_graph


def test_exact_polynomial_roots_intersections_and_extrema():
    points, partial = analyze_graph(("x^2-2", "x"), -5, 5)
    assert not partial
    assert {(p.exact_x, p.exact_y) for p in points if p.kind == "intersection"} == {
        ("-1", "-1"),
        ("2", "2"),
    }
    assert {p.exact_x for p in points if p.kind == "root" and p.rows == (0,)} == {
        "-sqrt(2)",
        "sqrt(2)",
    }
    assert [(p.exact_x, p.exact_y) for p in points if p.kind == "minimum"] == [("0", "-2")]


def test_tangent_intersection_and_stationary_inflection():
    points, partial = analyze_graph(("x^2", "0", "x^3"), -1, 1)
    assert partial  # Constant zero has non-isolated roots.
    assert any(p.kind == "intersection" and p.rows == (0, 1) and p.x == 0 for p in points)
    assert not any(p.kind in ("minimum", "maximum") and p.rows == (2,) for p in points)


def test_original_domain_hole_is_not_a_root_or_intersection():
    points, _ = analyze_graph(("(x^2-1)/(x-1)", "2", "1/x"), -3, 3)
    assert not any(p.x == 1 and 0 in p.rows for p in points)
    assert not any(p.x == 0 and 2 in p.rows for p in points)


def test_trig_exact_and_clipped_to_x_range():
    points, partial = analyze_graph(("sin(x)",), -2, 2)
    assert not partial
    assert {(p.kind, p.exact_x, p.exact_y) for p in points} == {
        ("root", "0", "0"),
        ("minimum", "-pi/2", "-1"),
        ("maximum", "pi/2", "1"),
    }


@pytest.mark.parametrize("expression", ["sin(10000*x)", "abs(x)", "x^99-1", "pi*x", "y"])
def test_unsupported_rows_are_partial_not_guesses(expression):
    points, partial = analyze_graph((expression, "x-1"), -2, 2)
    assert partial
    assert any(p.kind == "root" and p.rows == (1,) and p.x == 1 for p in points)


def test_coincident_curves_and_transport_roundtrip():
    request = CalculationRequest(
        "", CalculationOperation.GRAPH_ANALYSIS, graph_functions=("x", "x")
    )
    result = calculate(request)
    assert result.status is Status.APPROXIMATE
    assert "Partial" in result.note
    assert not any(p.kind == "intersection" for p in result.graph_landmarks)
    assert decode_result(encode_result(result)) == result


def test_landmark_budget():
    points, partial = analyze_graph(tuple(f"sin(x)+{i}/100" for i in range(10)), -30, 30)
    assert len(points) <= MAX_LANDMARKS
    assert partial
