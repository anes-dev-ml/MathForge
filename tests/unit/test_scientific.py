"""Editor grammar, exact scientific math, worker and saved-document compatibility."""

import json

import pytest

from mathforge.application.calculator import CalculationOperation as Op
from mathforge.application.calculator import CalculationRequest, CalculationStatus, calculate
from mathforge.application.protocol import decode_request, encode_request
from mathforge.engine.math_input import inspect_math_input
from mathforge.engine.parsing import CalculationLimit, InvalidExpression
from mathforge.storage.codec import SavedRequestError, decode_saved_request, encode_saved_request
from mathforge.storage.local_store import LocalStore, PreviewStore, StorageError


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("2π", "2*pi"),
        ("2sin(π/6)", "1"),
        ("cos(0)+sin(pi/2)", "2"),
        ("sqrt(2)^2", "2"),
        ("ln(e)", "1"),
        ("2^(1/2)", "sqrt(2)"),
        ("2(3+4)", "14"),
        ("(2+3)(4+5)", "45"),
        ("(1/2)3", "3/2"),
        ("abs(-5)", "5"),
        ("asin(1)", "pi/2"),
        ("exp(0)", "1"),
        ("sinh(0)+tanh(0)+cosh(0)", "1"),
        ("-2^2", "-4"),
        ("2^3^2", "512"),
        ("0.1+0.2", "3/10"),
    ],
)
def test_scientific_exact(source, expected):
    result = calculate(CalculationRequest(source, Op.SCIENTIFIC))
    assert result.status is CalculationStatus.EXACT
    assert result.text == expected


@pytest.mark.parametrize(
    "source",
    [
        "1e3",
        "2e3",
        "1 2",
        "1.2.3",
        "2* *3",
        "sin 2",
        "sin(1,2)",
        "lambda x:x",
        "__import__('os')",
        "1.__class__",
        "sin(x)",
        "foo(1)",
        "[1]",
        "3//2",
        "1%2",
        "2\n+3",
        "1;2",
        "1_000",
        "sin(pi=2)",
    ],
)
def test_editor_and_scientific_reject_unsafe_or_ambiguous(source):
    with pytest.raises(InvalidExpression):
        inspect_math_input(source)
    assert calculate(CalculationRequest(source, Op.SCIENTIFIC)).status is CalculationStatus.INVALID


@pytest.mark.parametrize("source", ["sqrt(-1)", "log(0)", "asin(2)", "tan(pi/2)", "1/0", "0^0"])
def test_scientific_domain(source):
    assert (
        calculate(CalculationRequest(source, Op.SCIENTIFIC)).status is CalculationStatus.UNDEFINED
    )


@pytest.mark.parametrize("source", ["9" * 65, "1" * 513, "2^129", "2^(1/129)", "2^(2^20)"])
def test_scientific_budgets(source):
    assert calculate(CalculationRequest(source, Op.SCIENTIFIC)).status is CalculationStatus.LIMIT


def test_editor_normalizes_variables_and_preserves_precedence():
    info = inspect_math_input("2x(x+1)", variables=frozenset("x"))
    assert info.normalized == "2*x*(x+1)"
    assert r"\cdot" in info.latex
    assert inspect_math_input("1/3").latex == r"\frac{1}{3}"
    assert inspect_math_input("2^(1/2)").scientific
    assert not inspect_math_input("1/3").scientific
    with pytest.raises(CalculationLimit):
        inspect_math_input("-" * 34 + "1")


def test_irrational_result_has_approximation_not_fake_exact_decimal():
    result = calculate(CalculationRequest("sqrt(2)", Op.SCIENTIFIC))
    assert result.text == "sqrt(2)"
    assert result.status is CalculationStatus.EXACT
    assert "Approximate decimal" in result.note
    assert "1.41421356237" in result.note


def test_scientific_transport_and_disk_version_are_separate(tmp_path):
    request = CalculationRequest("2π", Op.SCIENTIFIC)
    assert decode_request(encode_request(request)) == request
    document = encode_saved_request(request)
    assert json.loads(document)["document_version"] == 2
    assert decode_saved_request(document) == request
    with pytest.raises(SavedRequestError):
        encode_saved_request(request, legacy=True)
    with pytest.raises(SavedRequestError):
        decode_saved_request(document.replace(b'"document_version":2', b'"document_version":1'))
    old_path = tmp_path / "v1.sqlite3"
    old = LocalStore(old_path)
    try:
        before = old_path.read_bytes()
        with pytest.raises(StorageError):
            old.record(request, calculate(request))
        assert not old.entries("history")
        assert old_path.read_bytes() == before
    finally:
        old.close()
    path = tmp_path / "preview.sqlite3"
    store = PreviewStore(path)
    try:
        store.record(request, calculate(request))
        assert store.entries("history")[0].request == request
        store.save_preset("π example", request)
    finally:
        store.close()
    reopened = PreviewStore(path)
    try:
        assert reopened.entries("preset")[0].request == request
    finally:
        reopened.close()


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("2+3*4", r"2 + 3 \cdot 4"),
        ("(2+3)*4", r"\left(2 + 3\right) \cdot 4"),
        ("2-(3-4)", r"2 - \left(3 - 4\right)"),
        ("-2^2", r"-{2}^{2}"),
        ("(-2)^2", r"{\left(-2\right)}^{2}"),
        ("(2^3)^2", r"{\left({2}^{3}\right)}^{2}"),
        ("2^3^2", r"{2}^{{3}^{2}}"),
        ("(1/2)^2", r"{\left(\frac{1}{2}\right)}^{2}"),
        ("sqrt(2)+1/2", r"\sqrt{2} + \frac{1}{2}"),
        ("-(2+3)", r"-\left(2 + 3\right)"),
    ],
)
def test_preview_preserves_precedence_without_redundant_grouping(source, expected):
    assert inspect_math_input(source).latex == expected


@pytest.mark.parametrize(
    ("source", "normalized", "result"),
    [
        ("√(9)+2²", "sqrt(9)+2^2", "7"),
        ("2³·3", "2^3*3", "24"),
        ("(1+2)²", "(1+2)^2", "9"),
        ("-2²", "-2^2", "-4"),
        ("2²π", "2^2*pi", "4*pi"),
    ],
)
def test_editor_visual_shorthand_preserves_calculation(source, normalized, result):
    assert inspect_math_input(source).normalized == normalized
    assert calculate(CalculationRequest(source, Op.SCIENTIFIC)).text == result


@pytest.mark.parametrize("source", ["²2", "2²³", "2²3", "2² ^3", "2^3²", "√2", "sin²"])
def test_ambiguous_visual_shorthand_is_rejected(source):
    with pytest.raises(InvalidExpression):
        inspect_math_input(source)


@pytest.mark.parametrize(
    ("mode", "source", "expected"),
    [
        ("rad", "sin(pi/6)", "1/2"),
        ("deg", "sin(30)", "1/2"),
        ("deg", "cos(60)", "1/2"),
        ("deg", "tan(45)", "1"),
        ("deg", "asin(1/2)", "30"),
        ("deg", "acos(-1)", "180"),
        ("deg", "atan(1)", "45"),
        ("deg", "sin(asin(1/2))", "1/2"),
        ("grad", "sin(100)", "1"),
        ("grad", "acos(0)", "100"),
        ("grad", "atan(1)", "50"),
        ("deg", "sec(60)+cot(45)+csc(30)", "5"),
        ("deg", "asec(2)", "60"),
        ("grad", "acsc(1)", "100"),
        ("deg", "acot(1)", "45"),
        ("deg", "sinrad(pi/6)", "1/2"),
        ("grad", "asinrad(1)", "pi/2"),
        ("deg", "sinh(0)+cosh(0)+tanh(0)", "1"),
        ("grad", "asinh(0)+acosh(1)+atanh(0)", "0"),
        ("rad", "log10(1000)+log2(32)", "8"),
        ("rad", "cbrt(-27)+factorial(5)", "117"),
        ("rad", "floor(-3.2)+ceil(2.1)", "-1"),
    ],
)
def test_angle_modes_and_extended_functions(mode, source, expected):
    result = calculate(CalculationRequest(source, Op.SCIENTIFIC, angle_mode=mode))
    assert result.status is CalculationStatus.EXACT
    assert result.text == expected


@pytest.mark.parametrize(
    ("mode", "expression"),
    [
        ("deg", "tan(90)"),
        ("grad", "tan(100)"),
        ("deg", "sec(90)"),
        ("deg", "csc(0)"),
        ("grad", "cot(0)"),
        ("deg", "asin(2)"),
        ("rad", "atanh(1)"),
        ("rad", "log10(0)"),
        ("rad", "log2(-2)"),
        ("rad", "factorial(-1)"),
        ("rad", "factorial(1/2)"),
        ("deg", "0*tan(90)"),
    ],
)
def test_scientific_extended_domain(mode, expression):
    result = calculate(CalculationRequest(expression, Op.SCIENTIFIC, angle_mode=mode))
    assert result.status is CalculationStatus.UNDEFINED


def test_factorial_bound_and_workspace_isolation():
    from sympy import Symbol

    from mathforge.engine.functions import parse_function
    from mathforge.engine.math_input import inspect_calculator_input

    assert inspect_calculator_input("log10(100)").scientific
    with pytest.raises(InvalidExpression):
        inspect_math_input("log10(x)", variables=frozenset("x"))
    x = Symbol("x", real=True)
    assert str(parse_function("sin(x)", x).expression) == "sin(x)"
    assert (
        calculate(CalculationRequest("factorial(201)", Op.SCIENTIFIC)).status
        is CalculationStatus.LIMIT
    )
    assert (
        calculate(CalculationRequest("sin(x)", Op.DERIVATIVE, angle_mode="deg")).status
        is CalculationStatus.INVALID
    )


def test_reusable_exact_expression_does_not_apply_angle_conversion_twice():
    from mathforge.engine.scientific import evaluate_scientific, reusable_scientific_expression

    for expression in ("sin(10)", "asin(1/3)", "cos(17)+tan(11)"):
        value, _ = evaluate_scientific(expression, "deg")
        reusable = reusable_scientific_expression(str(value))
        for mode in ("rad", "deg", "grad"):
            assert evaluate_scientific(reusable, mode)[0] == value


@pytest.mark.parametrize("mode", ["deg", "grad"])
def test_scientific_angle_document_and_preference(tmp_path, mode):
    from mathforge.application.protocol import ProtocolError

    request = CalculationRequest("sin(30)", Op.SCIENTIFIC, angle_mode=mode)
    assert decode_request(encode_request(request)) == request
    raw = encode_saved_request(request)
    assert json.loads(raw)["document_version"] == 17
    assert decode_saved_request(raw) == request
    data = json.loads(raw)
    data["calculation"]["angle_mode"] = "invalid"
    with pytest.raises(SavedRequestError):
        decode_saved_request(json.dumps(data).encode())
    with pytest.raises(ProtocolError):
        encode_request(CalculationRequest("sin(30)", Op.SCIENTIFIC, angle_mode="invalid"))
    with pytest.raises(ProtocolError):
        encode_request(CalculationRequest("1+1", angle_mode=mode))

    path = tmp_path / "preview.sqlite3"
    store = PreviewStore(path)
    assert store.load_angle_mode() == "rad"
    store.save_angle_mode(mode)
    store.record(request, calculate(request))
    store.save_preset("angle", request)
    store.close()
    reopened = PreviewStore(path)
    try:
        assert reopened.load_angle_mode() == mode
        assert reopened.entries("history")[0].request == request
        assert reopened.entries("preset")[0].request == request
    finally:
        reopened.close()


def test_ans_expansion_is_bounded_exact_and_calculator_only():
    from mathforge.engine.math_input import inspect_calculator_input
    from mathforge.engine.scientific import resolve_answer, reusable_value

    info = inspect_calculator_input("2Ans^2")
    assert info.normalized == "2*ans^2"
    assert resolve_answer(info.normalized, "1/3") == "2*(1/3)^2"
    with pytest.raises(InvalidExpression, match="Ans is empty"):
        resolve_answer(info.normalized, "")
    with pytest.raises(InvalidExpression):
        inspect_math_input("Ans")
    with pytest.raises(CalculationLimit):
        resolve_answer("ans*ans*ans", "1+" * 100 + "1")
    assert not reusable_value("9" * 65)
    assert not reusable_value("Ans")
    result = calculate(CalculationRequest("sin(1)", Op.SCIENTIFIC))
    frozen = resolve_answer("ans", reusable_value(result.text))
    assert (
        calculate(CalculationRequest(frozen, Op.SCIENTIFIC, angle_mode="deg")).text == result.text
    )


def test_decimal_cache_and_significant_precision():
    from mathforge.application.protocol import decode_result, encode_result
    from mathforge.engine.scientific import decimal_representation

    result = calculate(CalculationRequest("sqrt(2)", Op.SCIENTIFIC))
    assert result.text == "sqrt(2)"
    assert decode_result(encode_result(result)) == result
    assert decimal_representation(result.text, result.decimal, 6) == ("1.41421", True)
    assert decimal_representation(result.text, result.decimal, 20) == (
        "1.4142135623730950488",
        True,
    )
    assert decimal_representation("1/3", "", 6) == ("0.333333", True)
    assert decimal_representation("1/8", "", 6) == ("0.125", False)
    assert decimal_representation("123456789", "", 6) == ("1.23457E+8", True)
