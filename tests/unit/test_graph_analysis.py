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


def test_mixed_functions_return_pairwise_estimates_and_exact_points():
    import math

    points, partial = analyze_graph(("sin(x)", "cos(x)", "x", "exp(x)", "2"), -2, 2)
    assert partial
    assert any(p.kind == "root" and p.rows == (0,) and not p.approximate for p in points)
    pairs = {(p.rows, round(p.x, 7)) for p in points if p.kind == "intersection"}
    assert ((0, 1), round(math.pi / 4, 7)) in pairs
    assert ((1, 2), round(0.7390851332, 7)) in pairs
    assert ((3, 4), round(math.log(2), 7)) in pairs
    for p in points:
        if p.kind == "intersection" and p.rows == (0, 1):
            assert p.approximate
            assert math.sin(p.x) == pytest.approx(math.cos(p.x), abs=1e-8)


def test_numeric_roots_extrema_and_protocol():
    request = CalculationRequest(
        "",
        CalculationOperation.GRAPH_ANALYSIS,
        graph_functions=("log(x)", "x^2+sin(x)"),
        graph_lower=-2,
        graph_upper=2,
    )
    result = calculate(request)
    assert result.status is Status.APPROXIMATE
    assert "≈" in result.note
    assert any(
        p.rows == (0,) and p.kind == "root" and p.x == pytest.approx(1)
        for p in result.graph_landmarks
    )
    assert any(
        p.rows == (1,)
        and p.kind == "minimum"
        and p.approximate
        and p.x == pytest.approx(-0.4501836, abs=1e-6)
        for p in result.graph_landmarks
    )
    assert decode_result(encode_result(result)) == result


def test_numeric_intersections_do_not_cross_poles_or_cancelled_holes():
    points, _ = analyze_graph(("tan(x)", "x", "sin(x)/x", "1"), -2, 2)
    assert any(p.kind == "intersection" and p.rows == (0, 1) and abs(p.x) < 1e-8 for p in points)
    assert not any(p.kind == "intersection" and p.rows == (2, 3) for p in points)
    assert not any(
        p.kind == "intersection" and p.rows == (0, 1) and abs(p.x) > 1e-6 for p in points
    )


def test_analysis_handles_added_rows_with_implicit_multiplication():
    points, partial = analyze_graph(("y=x^2", "2x", "x+1"), -3, 3)
    assert not partial
    assert any(p.kind == "intersection" and p.rows == (0, 1) and p.x == 2 for p in points)
    assert any(p.kind == "intersection" and p.rows == (1, 2) and p.x == 1 for p in points)


def test_video_workload_analyzes_circle_line_and_explicit_functions():
    import math

    points, partial = analyze_graph(("sin(x)", "x^2+y^2=5", "x^2", "x-y=2"), -5, 5)
    assert partial  # Implicit extrema and general implicit pairs remain unsupported.
    assert {p.exact_x for p in points if p.kind == "root" and p.rows == (1,)} == {
        "-sqrt(5)",
        "sqrt(5)",
    }
    for pair in ((0, 1), (1, 2), (1, 3)):
        hits = [p for p in points if p.kind == "intersection" and p.rows == pair]
        assert len(hits) == 2
        for p in hits:
            assert p.x * p.x + p.y * p.y == pytest.approx(5)
            assert p.y == pytest.approx(
                {0: math.sin(p.x), 2: p.x**2, 3: p.x - 2}[pair[1] if pair[0] == 1 else pair[0]]
            )
            assert p.approximate == (pair == (0, 1))


def test_implicit_intersections_preserve_holes_and_ignore_inequalities():
    points, _ = analyze_graph(("x=1", "(x^2-1)/(x-1)", "x^2+y^2<=4"), -3, 3)
    assert not any(p.kind == "intersection" for p in points)


def test_exact_implicit_circle_intersections_and_branch_extrema():
    points, partial = analyze_graph(("x^2+y^2=4", "(x-2)^2+y^2=4"), -3, 5)
    assert partial  # General implicit singularities and pairs remain partial.
    hits = [p for p in points if p.kind == "intersection"]
    assert {(p.exact_x, p.exact_y) for p in hits} == {("1", "-sqrt(3)"), ("1", "sqrt(3)")}
    assert all(not p.approximate and p.rows == (0, 1) for p in hits)
    assert {(p.kind, p.x, p.y) for p in points if p.rows == (0,) and p.kind != "root"} == {
        ("minimum", 0, -2),
        ("maximum", 0, 2),
    }


@pytest.mark.parametrize(
    ("other", "expected"),
    [
        ("x=2", {(2, 0)}),
        ("x=0", {(0, -2), (0, 2)}),
        ("(x-4)^2+y^2=4", {(2, 0)}),
        ("x^2+y^2=9", set()),
        ("2x^2+2y^2=8", set()),
    ],
)
def test_implicit_tangent_vertical_disjoint_and_coincident(other, expected):
    points, _ = analyze_graph(("x^2+y^2=4", other), -5, 5)
    assert {(p.x, p.y) for p in points if p.kind == "intersection"} == expected


def test_axis_aligned_conics_and_viewport_clipping():
    points, _ = analyze_graph(("x^2+y^2=5", "x^2+2y^2=6"), 0, 3)
    assert {(p.x, p.y) for p in points if p.kind == "intersection"} == {(2, -1), (2, 1)}


def test_exact_factor_tangencies_no_near_miss_or_cancelled_hole():
    points, _ = analyze_graph(("(exp(x)-2)^2", "0", "(exp(x)-2)^2+1/1000000"), -2, 2)
    hits = [p for p in points if p.kind == "intersection"]
    assert [(p.rows, p.exact_x, p.exact_y, p.approximate) for p in hits] == [
        ((0, 1), "log(2)", "0", False)
    ]
    points, _ = analyze_graph(("(sin(x)^2)/x", "0"), -2, 2)
    assert not any(p.kind in ("root", "intersection") for p in points)


def test_absolute_value_cusp_is_a_strict_extremum():
    points, _ = analyze_graph(("2-abs(x-1)", "abs(x^2-1)"), -3, 3)
    assert any(
        p.kind == "maximum" and p.rows == (0,) and p.x == 1 and p.y == 2 and not p.approximate
        for p in points
    )
    assert {(p.x, p.y) for p in points if p.rows == (1,) and p.kind == "minimum"} == {
        (-1, 0),
        (1, 0),
    }


def test_implicit_landmarks_roundtrip_with_shared_abscissa():
    result = calculate(
        CalculationRequest(
            "",
            CalculationOperation.GRAPH_ANALYSIS,
            graph_functions=("x^2+y^2=4", "x=0"),
            graph_lower=-3,
            graph_upper=3,
        )
    )
    assert decode_result(encode_result(result)) == result
    assert len([p for p in result.graph_landmarks if p.kind == "intersection"]) == 2
