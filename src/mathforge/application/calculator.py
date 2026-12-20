"""Typed request/result boundary for calculator and algebra workspaces."""

import logging
from dataclasses import dataclass
from enum import StrEnum

from sympy import latex, pretty

from mathforge.engine.algebra import AlgebraOperation, evaluate_algebra
from mathforge.engine.arithmetic import evaluate_arithmetic
from mathforge.engine.calculus import CalculusOperation, evaluate_calculus
from mathforge.engine.parsing import CalculationLimit, InvalidExpression, UndefinedExpression

logger = logging.getLogger(__name__)


class CalculationStatus(StrEnum):
    EXACT = "exact"
    INVALID = "invalid"
    UNDEFINED = "undefined"
    LIMIT = "limit"
    FAILED = "failed"
    CANCELLED = "cancelled"
    TIMEOUT = "timeout"
    UNEVALUATED = "unevaluated"
    CONDITIONAL = "conditional"
    DIVERGENT = "divergent"


class CalculationOperation(StrEnum):
    ARITHMETIC = "arithmetic"
    SIMPLIFY = "simplify"
    EXPAND = "expand"
    FACTOR = "factor"
    DERIVATIVE = "derivative"
    ANTIDERIVATIVE = "antiderivative"
    DEFINITE_INTEGRAL = "definite_integral"
    LIMIT = "limit"


@dataclass(frozen=True, slots=True)
class CalculationRequest:
    expression: str
    operation: CalculationOperation = CalculationOperation.ARITHMETIC
    variable: str = "x"
    order: int = 1
    lower: str = ""
    upper: str = ""
    point: str = ""
    direction: str = "both"


@dataclass(frozen=True, slots=True)
class CalculationResult:
    status: CalculationStatus
    text: str
    formatted: str = ""
    latex: str = ""
    note: str = ""


def calculate(request: CalculationRequest) -> CalculationResult:
    """Translate domain errors to UI-independent results."""
    try:
        status = CalculationStatus.EXACT
        note = ""
        if request.operation is CalculationOperation.ARITHMETIC:
            exact = evaluate_arithmetic(request.expression)
        elif request.operation.value in {operation.value for operation in AlgebraOperation}:
            exact = evaluate_algebra(request.expression, AlgebraOperation(request.operation))
        else:
            outcome = evaluate_calculus(
                request.expression,
                CalculusOperation(request.operation),
                variable=request.variable,
                order=request.order,
                lower=request.lower,
                upper=request.upper,
                point=request.point,
                direction=request.direction,
            )
            exact = outcome.expression
            status = CalculationStatus(outcome.state)
            note = outcome.note
        text = str(exact)
        if len(text) > 8192:
            raise CalculationLimit("Result exceeds the display size limit.")
        # Skip oversized presentation strings; exact plain text is always available.
        formatted = pretty(exact, use_unicode=True, wrap_line=False) if len(text) <= 512 else ""
        tex = latex(exact)
        return CalculationResult(status, text, formatted, tex, note)
    except InvalidExpression as error:
        return CalculationResult(CalculationStatus.INVALID, str(error))
    except UndefinedExpression as error:
        return CalculationResult(CalculationStatus.UNDEFINED, str(error))
    except CalculationLimit as error:
        return CalculationResult(CalculationStatus.LIMIT, str(error))
    except Exception:
        logger.exception("Unexpected calculation failure")
        return CalculationResult(CalculationStatus.FAILED, "Unexpected calculation error.")
