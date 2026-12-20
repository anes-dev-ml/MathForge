"""Typed request/result boundary for calculator and algebra workspaces."""

import logging
from dataclasses import dataclass
from enum import StrEnum

from sympy import latex, pretty

from mathforge.engine.algebra import AlgebraOperation, evaluate_algebra
from mathforge.engine.arithmetic import evaluate_arithmetic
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


class CalculationOperation(StrEnum):
    ARITHMETIC = "arithmetic"
    SIMPLIFY = "simplify"
    EXPAND = "expand"
    FACTOR = "factor"


@dataclass(frozen=True, slots=True)
class CalculationRequest:
    expression: str
    operation: CalculationOperation = CalculationOperation.ARITHMETIC


@dataclass(frozen=True, slots=True)
class CalculationResult:
    status: CalculationStatus
    text: str
    formatted: str = ""
    latex: str = ""


def calculate(request: CalculationRequest) -> CalculationResult:
    """Translate domain errors to UI-independent results."""
    try:
        if request.operation is CalculationOperation.ARITHMETIC:
            exact = evaluate_arithmetic(request.expression)
        else:
            exact = evaluate_algebra(request.expression, AlgebraOperation(request.operation))
        text = str(exact)
        if len(text) > 8192:
            raise CalculationLimit("Result exceeds the display size limit.")
        # Skip oversized presentation strings; exact plain text is always available.
        formatted = pretty(exact, use_unicode=True, wrap_line=False) if len(text) <= 512 else ""
        tex = latex(exact)
        return CalculationResult(CalculationStatus.EXACT, text, formatted, tex)
    except InvalidExpression as error:
        return CalculationResult(CalculationStatus.INVALID, str(error))
    except UndefinedExpression as error:
        return CalculationResult(CalculationStatus.UNDEFINED, str(error))
    except CalculationLimit as error:
        return CalculationResult(CalculationStatus.LIMIT, str(error))
    except Exception:
        logger.exception("Unexpected calculation failure")
        return CalculationResult(CalculationStatus.FAILED, "Unexpected calculation error.")
