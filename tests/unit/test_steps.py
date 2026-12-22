"""Educational derivation rules, protocol and worker integration."""

import json
from dataclasses import asdict, replace

import pytest

from mathforge.application.calculator import (
    CalculationOperation as Op,
)
from mathforge.application.calculator import (
    CalculationRequest,
    calculate,
)
from mathforge.application.protocol import (
    PROTOCOL_VERSION,
    ProtocolError,
    decode_request,
    decode_result,
    encode_request,
    encode_result,
)


@pytest.mark.parametrize(
    ("expression", "op", "fields", "rule"),
    [
        ("(x+2)^2", Op.EXPAND, {}, "collect_terms"),
        ("x^2-9", Op.FACTOR, {}, "factor_polynomial"),
        ("2*x+4", Op.SIMPLIFY, {}, "common_factor"),
        ("(x^2-1)/(x-1)", Op.CANCEL_RATIONAL, {}, "domain"),
        ("x^2+y", Op.SUBSTITUTE, {"point": "2"}, "evaluate_substitution"),
        ("x^2*sin(x)", Op.DERIVATIVE, {}, "product"),
        ("sin(x^2)", Op.DERIVATIVE, {}, "chain"),
        ("(1+x^2)^x", Op.DERIVATIVE, {}, "logarithmic_power"),
        ("(3*x^2+1)/(2*x^2+4)", Op.LIMIT, {"point": "oo"}, "dominant_terms"),
        ("x/(1+x^2)", Op.LIMIT, {"point": "-oo"}, "dominant_terms"),
        ("x/(1+x^2)", Op.DERIVATIVE, {}, "quotient"),
        ("3*x^4", Op.DERIVATIVE, {"order": 2}, "derivative_order"),
        ("(x^2-1)/(x-1)", Op.LIMIT, {"point": "1"}, "cancel_limit"),
        ("x^2", Op.DERIVATIVE_AT, {"point": "2"}, "evaluate_derivative"),
        ("x*exp(2*x)", Op.ANTIDERIVATIVE, {}, "parts"),
        ("x*exp(x)", Op.ANTIDERIVATIVE, {}, "parts_dv"),
        ("x^2*exp(x)", Op.ANTIDERIVATIVE, {}, "parts"),
        ("exp(x)*sin(x)", Op.ANTIDERIVATIVE, {}, "cyclic_solve"),
        ("exp(2*x)*cos(3*x)", Op.ANTIDERIVATIVE, {}, "cyclic_identity"),
        ("exp(x)*sin(x)", Op.DEFINITE_INTEGRAL, {"lower": "0", "upper": "1"}, "cyclic_solve"),
        ("1/(x^2-1)", Op.ANTIDERIVATIVE, {}, "partial_fractions"),
        ("2*x*cos(x^2)", Op.ANTIDERIVATIVE, {}, "substitution"),
        ("1/x", Op.ANTIDERIVATIVE, {}, "ReciprocalRule"),
        ("1/(x+1)", Op.ANTIDERIVATIVE, {}, "substitution"),
        ("1/(x*(x+1))", Op.ANTIDERIVATIVE, {}, "partial_fractions"),
        ("sin(x)^2", Op.ANTIDERIVATIVE, {}, "RewriteRule"),
        ("x^2", Op.DEFINITE_INTEGRAL, {"lower": "3", "upper": "1"}, "fundamental_theorem"),
        ("sin(x)", Op.LIMIT, {"point": "0"}, "continuous_limit"),
        ("(sqrt(x+1)-1)/x", Op.LIMIT, {"point": "0"}, "rationalize_limit"),
        ("(x^2+1)/(sqrt(x^2+1)+1)", Op.LIMIT, {"point": "0"}, "continuous_limit"),
        ("x^3/(1+x^2)", Op.LIMIT, {"point": "oo"}, "dominant_terms"),
        ("x^3/(1+x^2)", Op.LIMIT, {"point": "-oo"}, "dominant_terms"),
        ("-x^4/(1+x^2)", Op.LIMIT, {"point": "-oo"}, "dominant_terms"),
        ("sin(x)/x", Op.LIMIT_LHOPITAL, {"point": "0"}, "lhopital"),
        ("(exp(x)-1-x)/x^2", Op.LIMIT, {"point": "0"}, "lhopital"),
        ("2*x+3=7", Op.SOLVE, {}, "divide"),
        ("x^2-4=0", Op.SOLVE, {}, "quadratic_formula"),
        ("x^2+1=0", Op.SOLVE, {}, "negative_discriminant"),
        ("x^2+1=0", Op.SOLVE, {"domain": "complex"}, "check_root"),
        ("x=x", Op.SOLVE, {}, "identity"),
        ("x+y=4\nx-y=2", Op.LINEAR_SYSTEM, {"variables": "x,y"}, "system_solution"),
        ("x+y=4\n2*x+2*y=8", Op.LINEAR_SYSTEM, {"variables": "x,y"}, "system_solution"),
        ("x+y=4\nx+y=5", Op.LINEAR_SYSTEM, {"variables": "x,y"}, "system_solution"),
        ("", Op.RREF, {"matrix_a": (("0", "2"), ("1", "3"))}, "row_swap"),
        ("", Op.RANK, {"matrix_a": (("0", "0"), ("0", "0"))}, "rank"),
        ("", Op.INVERSE, {"matrix_a": (("1", "2"), ("3", "4"))}, "inverse"),
        ("1/x=2", Op.SOLVE_RATIONAL, {}, "domain"),
        ("(x^2-1)/(x-1)=2", Op.SOLVE_RATIONAL, {}, "excluded_root"),
        ("1=0", Op.SOLVE, {}, "contradiction"),
    ],
)
def test_complete_explanation_does_not_change_answer(expression, op, fields, rule):
    request = CalculationRequest(expression, op, **fields)
    plain = calculate(request)
    assert plain.derivation is None
    explained = calculate(replace(request, explain=True))
    assert explained.derivation is not None
    assert explained.derivation.status == "complete", explained.derivation.note
    assert rule in {s.rule for s in explained.derivation.steps}
    assert replace(explained, derivation=None) == plain
    assert decode_result(encode_result(explained)) == explained
    assert decode_request(encode_request(replace(request, explain=True))).explain


@pytest.mark.parametrize(
    ("expression", "op", "domain", "expected", "rules"),
    [
        (
            "(x-1)^2*(x^2+1)=0",
            Op.SOLVE,
            "real",
            "{1}",
            {"equation_factorization", "negative_discriminant"},
        ),
        (
            "(x-1)^2*(x^2+1)=0",
            Op.SOLVE,
            "complex",
            "{1, -I, I}",
            {"factor_root_union", "quadratic_formula"},
        ),
        (
            "(x^2-2)*(x-3)^2=0",
            Op.SOLVE,
            "real",
            "{3, -sqrt(2), sqrt(2)}",
            {"zero_product", "solution_set"},
        ),
        ("x^3=2", Op.SOLVE, "real", "{2**(1/3)}", {"isolate_power", "real_power_roots"}),
        ("x^3=-2", Op.SOLVE, "real", "{-2**(1/3)}", {"real_power_roots"}),
        ("x^4=2", Op.SOLVE, "real", "{-2**(1/4), 2**(1/4)}", {"real_power_roots"}),
        ("x^4=-2", Op.SOLVE, "real", "EmptySet", {"real_power_roots"}),
        ("x^5=0", Op.SOLVE, "real", "{0}", {"real_power_roots"}),
        (
            "(x-2)^2*(x-1)*(x+3)/(x-2)=0",
            Op.SOLVE_RATIONAL,
            "real",
            "{-3, 1}",
            {"zero_product", "excluded_root"},
        ),
        (
            "(x^2+1)/(x^2+1)=1",
            Op.SOLVE_RATIONAL,
            "complex",
            "Complement(Complexes, {-I, I})",
            {"identity_domain", "excluded_values"},
        ),
        (
            "(x^2+1)/(x^2+1)=1",
            Op.SOLVE_RATIONAL,
            "real",
            "Reals",
            {"identity_domain", "negative_discriminant"},
        ),
        (
            "1/(1/x)=x",
            Op.SOLVE_RATIONAL,
            "real",
            "Union(Interval.open(-oo, 0), Interval.open(0, oo))",
            {"identity_guard", "identity_domain"},
        ),
        (
            "(x^3-x)/(x^3-x)=1",
            Op.SOLVE_RATIONAL,
            "real",
            "Union(Interval.open(-oo, -1), Interval.open(-1, 0), "
            "Interval.open(0, 1), Interval.open(1, oo))",
            {"equation_factorization", "identity_domain"},
        ),
    ],
)
def test_extended_equation_explanations(expression, op, domain, expected, rules):
    request = CalculationRequest(expression, op, domain=domain)
    plain = calculate(request)
    result = calculate(replace(request, explain=True))
    assert result.text == expected
    assert result.derivation.status == "complete", result.derivation.note
    assert rules <= {step.rule for step in result.derivation.steps}
    assert replace(result, derivation=None) == plain
    assert decode_result(encode_result(result)) == result


def test_substitution_shows_the_expression_before_evaluation():
    request = CalculationRequest("x^2+y", Op.SUBSTITUTE, point="2", explain=True)
    result = calculate(request)
    step = next(s for s in result.derivation.steps if s.rule == "evaluate_substitution")
    assert "Subs(x**2 + y, x, 2)" in step.text
    assert step.text.endswith("= y + 4")


def test_rational_equation_steps_reject_an_excluded_root():
    request = CalculationRequest("(x^2-1)/(x-1)=2", Op.SOLVE_RATIONAL, explain=True)
    result = calculate(request)
    assert result.text == "EmptySet"
    assert result.derivation.status == "complete"
    rules = {step.rule for step in result.derivation.steps}
    assert {"domain", "excluded_root", "solution_set"} <= rules


def test_improper_integral_is_not_given_a_false_fundamental_theorem_step():
    request = CalculationRequest("1/x", Op.DEFINITE_INTEGRAL, lower="-1", upper="1")
    plain = calculate(request)
    explained = calculate(replace(request, explain=True))
    assert plain.status.value == "unevaluated"
    assert explained.derivation.status == "unsupported"
    assert not explained.derivation.steps
    assert replace(explained, derivation=None) == plain


@pytest.mark.parametrize(("lower", "upper"), [("1", "3"), ("3", "1"), ("2", "2")])
def test_definite_integral_shows_bounds_in_original_order(lower, upper):
    result = calculate(
        CalculationRequest("x^2", Op.DEFINITE_INTEGRAL, lower=lower, upper=upper, explain=True)
    )
    assert result.derivation.status == "complete"
    steps = {step.rule: step for step in result.derivation.steps}
    assert f"x, {upper})" in steps["integral_upper_bound"].text
    assert f"x, {lower})" in steps["integral_lower_bound"].text
    assert f"F({upper}) - F({lower})" in steps["fundamental_theorem"].explanation


def test_cyclic_parts_rejects_an_unverified_recurrence():
    from sympy import S, exp, sin, symbols
    from sympy.integrals.manualintegrate import integral_steps

    from mathforge.engine.steps.integration import _walk
    from mathforge.engine.steps.models import Builder, UnsupportedStep

    x = symbols("x", real=True)
    original = integral_steps(exp(x) * sin(x), x)
    invalid = type(original)(original.integrand, x, original.parts_rules, S.One)
    with pytest.raises(UnsupportedStep, match="coefficient"):
        _walk(invalid, Builder())
    invalid = type(original)(original.integrand, x, original.parts_rules, S(2))
    with pytest.raises(UnsupportedStep, match="recurring"):
        _walk(invalid, Builder())


@pytest.mark.parametrize(
    ("expression", "op", "fields"),
    [
        ("abs(x)", Op.DERIVATIVE, {}),
        ("x^x", Op.DERIVATIVE, {}),
        ("exp(-x^2)", Op.ANTIDERIVATIVE, {}),
        ("exp(-x^2)", Op.LIMIT, {"point": "oo"}),
        ("x^3-x+1=0", Op.SOLVE, {}),
        ("x^3=2", Op.SOLVE, {"domain": "complex"}),
        ("(x^3-x+1)/(x^3-x+1)=1", Op.SOLVE_RATIONAL, {}),
    ],
)
def test_unsupported_preserves_original_calculation(expression, op, fields):
    request = CalculationRequest(expression, op, **fields)
    plain = calculate(request)
    explained = calculate(replace(request, explain=True))
    assert explained.derivation.status == "unsupported"
    assert explained.derivation.steps == ()
    assert replace(explained, derivation=None) == plain


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("depth", True),
        ("depth", 13),
        ("formula", "x" * 2049),
        ("rule", []),
    ],
)
def test_protocol_rejects_malformed_step(field, value):
    data = asdict(calculate(CalculationRequest("x^2", Op.DERIVATIVE, explain=True)))
    data["derivation"]["steps"][0][field] = value
    with pytest.raises(ProtocolError):
        decode_result(json.dumps({"version": PROTOCOL_VERSION, "result": data}).encode())


def test_explanation_request_is_strictly_opt_in():
    with pytest.raises(ProtocolError):
        encode_request(CalculationRequest("2", explain=True))
    with pytest.raises(ProtocolError):
        encode_request(CalculationRequest("x", Op.DERIVATIVE, explain=1))


def test_saved_request_does_not_persist_explain_flag():
    from mathforge.storage.codec import decode_saved_request, encode_saved_request

    request = CalculationRequest("x^2", Op.DERIVATIVE)
    assert encode_saved_request(request) == encode_saved_request(replace(request, explain=True))
    assert decode_saved_request(encode_saved_request(request)) == request


def test_higher_order_derivative_at_preserves_existing_restriction():
    request = CalculationRequest("x^4", Op.DERIVATIVE_AT, order=2, point="2")
    plain = calculate(request)
    assert plain.status.value == "invalid"
    assert calculate(replace(request, explain=True)) == plain


def test_protocol_rejects_complete_derivation_for_unsigned_divergence():
    result = calculate(CalculationRequest("x^3/(1+x^2)", Op.LIMIT, point="oo", explain=True))
    assert result.status.value == "divergent"
    assert result.text == "oo"
    assert decode_result(encode_result(result)) == result
    with pytest.raises(ProtocolError):
        encode_result(replace(result, text="zoo"))
