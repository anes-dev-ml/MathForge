"""Analytic oracles, singularities, and transport for symbolic 3D derivatives."""

import json
from dataclasses import asdict, replace

import numpy as np
import pytest

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest, CalculationStatus, calculate
from mathforge.application.protocol import (
    PROTOCOL_VERSION,
    ProtocolError,
    decode_request,
    decode_result,
    encode_request,
    encode_result,
)
from mathforge.engine.surface_analysis import differential_overlay
from mathforge.engine.surface_calculus import evaluate_surface_calculus
from mathforge.engine.surfaces import DEFAULT_SURFACE_PARAMETERS


@pytest.mark.parametrize(
    ("source", "classification"),
    [
        ("x^2+y^2", "Strict local minimum"),
        ("-x^2-y^2", "Strict local maximum"),
        ("x^2-y^2", "Saddle point"),
        ("x^4+y^4", "Hessian test inconclusive"),
        ("x+y", "Not stationary"),
    ],
)
def test_hessian_classification(source, classification):
    result = calculate(CalculationRequest(source, Op.SURFACE_CALCULUS, surface_point=(0, 0)))
    assert result.status is CalculationStatus.EXACT
    assert classification in result.text


def test_parameter_binding_and_quadratic_stationary_candidate():
    request = CalculationRequest(
        "a*x^2+b*y^2+c*x",
        Op.SURFACE_CALCULUS,
        surface_parameters=(20, 30, -40),
        surface_point=(1, 2),
    )
    assert decode_request(encode_request(request)) == request
    result = calculate(request)
    assert result.status is CalculationStatus.EXACT
    assert "Hessian: [[4, 0], [0, 6]]" in result.text
    assert "Unique stationary candidate of quadratic: (1, 0)" in result.text
    data = result.surface_differential
    assert (data.z, data.dx, data.dy) == (10, 0, 12)
    assert decode_result(encode_result(result)) == result
    for field, value in (("dx", True), ("x", 10001), ("z", 1e15)):
        raw = asdict(result)
        raw["surface_differential"][field] = value
        with pytest.raises(ProtocolError):
            decode_result(json.dumps({"version": PROTOCOL_VERSION, "result": raw}).encode())
    with pytest.raises(ProtocolError):
        encode_result(replace(result, status=CalculationStatus.APPROXIMATE))
    with pytest.raises(ProtocolError):
        encode_request(replace(request, surface_point=None))
    with pytest.raises(ProtocolError):
        encode_request(CalculationRequest("2", surface_point=(0, 0)))


@pytest.mark.parametrize(
    ("source", "point"),
    [
        ("(x-y)/(x-y)", (1, 1)),
        ("abs(x)", (0, 1)),
        ("sqrt(x^2+y^2)", (0, 0)),
        ("log(x+y)", (1, -1)),
        ("asin(x)", (1, 0)),
        ("x^0", (0, 0)),
    ],
)
def test_original_domain_and_smoothness_guards(source, point):
    result = calculate(CalculationRequest(source, Op.SURFACE_CALCULUS, surface_point=point))
    assert result.status is CalculationStatus.UNDEFINED
    assert result.surface_differential is None


def test_overlay_tangent_and_vector_directions():
    data = evaluate_surface_calculus("x^2+y^2", (1, 2), DEFAULT_SURFACE_PARAMETERS).differential
    bounds, z = (-5, 5, -5, 5), (-10, 50)
    plane = differential_overlay(data, "Tangent plane", bounds, z).reshape(-1, 3)
    assert len(plane)
    np.testing.assert_allclose(plane[:, 2], 5 + 2 * (plane[:, 0] - 1) + 4 * (plane[:, 1] - 2))
    for mode, vector in (("Gradient", (2, 4, 0)), ("Normal", (-2, -4, 1))):
        lines = differential_overlay(data, mode, bounds, z)
        direction = lines[0, 1] - lines[0, 0]
        np.testing.assert_allclose(np.cross(direction, vector), 0, atol=1e-10)
        assert np.dot(direction, vector) > 0
