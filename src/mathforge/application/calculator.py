"""Typed request/result boundary for the arithmetic workspace."""

import logging
from dataclasses import dataclass
from enum import StrEnum

from mathforge.engine.arithmetic import (
    CalculationLimit,
    InvalidExpression,
    UndefinedExpression,
    evaluate_arithmetic,
)

logger = logging.getLogger(__name__)


class CalculationStatus(StrEnum):
    EXACT = "exact"
    INVALID = "invalid"
    UNDEFINED = "undefined"
    LIMIT = "limit"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class CalculationRequest:
    expression: str


@dataclass(frozen=True, slots=True)
class CalculationResult:
    status: CalculationStatus
    text: str


def calculate(request: CalculationRequest) -> CalculationResult:
    """Translate expected domain errors to UI-independent result statuses."""
    try:
        exact = evaluate_arithmetic(request.expression)
        return CalculationResult(CalculationStatus.EXACT, str(exact))
    except InvalidExpression as error:
        return CalculationResult(CalculationStatus.INVALID, str(error))
    except UndefinedExpression as error:
        return CalculationResult(CalculationStatus.UNDEFINED, str(error))
    except CalculationLimit as error:
        return CalculationResult(CalculationStatus.LIMIT, str(error))
    except Exception:
        logger.exception("Unexpected arithmetic engine failure")
        return CalculationResult(CalculationStatus.FAILED, "Unexpected calculation error.")
