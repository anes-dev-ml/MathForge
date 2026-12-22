"""Transport-safe derivation model and shared budgets."""

from dataclasses import dataclass

from sympy import latex, pretty
from sympy.matrices import MatrixBase

MAX_STEPS = 64
MAX_DEPTH = 12
MAX_STEP_TEXT = 1024
MAX_STEP_FORMULA = 2048
MAX_STEP_OPS = 160

SUPPORTED_OPERATIONS = frozenset(
    {
        "simplify",
        "expand",
        "factor",
        "cancel_rational",
        "substitute",
        "derivative",
        "derivative_at",
        "antiderivative",
        "definite_integral",
        "limit",
        "limit_lhopital",
        "solve",
        "solve_rational",
        "linear_system",
        "rref",
        "rank",
        "inverse",
        "matrix_add",
        "matrix_subtract",
        "matrix_multiply",
        "transpose",
        "determinant",
        "matrix_trace",
        "matrix_power",
        "matrix_characteristic",
        "matrix_nullspace",
        "matrix_columnspace",
        "matrix_rowspace",
        "matrix_solve",
        "matrix_lu",
        "vector_dot",
        "vector_cross",
        "vector_norm",
        "vector_unit",
        "vector_angle",
        "vector_project",
        "statistics",
        "sample_statistics",
        "combinations",
        "permutations",
        "binomial_pmf",
        "binomial_cdf",
        "taylor",
        "sequence",
        "summation",
        "polynomial_interpolation",
        "complex_conjugate",
        "complex_polar",
    }
)


@dataclass(frozen=True, slots=True)
class Step:
    rule: str
    title: str
    explanation: str
    formula: str
    text: str
    depth: int = 0


@dataclass(frozen=True, slots=True)
class Derivation:
    status: str
    steps: tuple[Step, ...] = ()
    note: str = ""


class UnsupportedStep(ValueError):
    """A rule or verification exceeds the supported teaching scope."""


class Builder:
    def __init__(self):
        self.steps: list[Step] = []

    def add(self, rule, title, explanation, left, right, depth=0, *, relation="="):
        if len(self.steps) >= MAX_STEPS or depth > MAX_DEPTH:
            raise UnsupportedStep("Derivation exceeds the step or nesting budget.")
        formula = f"{latex(left)} {relation} {latex(right)}"
        text_relation = {
            r"\Longleftrightarrow": "⇔",
            r"\Longrightarrow": "⇒",
            r"\ne": "≠",
            r"\longrightarrow": "→",
        }.get(relation, relation)
        if isinstance(left, MatrixBase) or isinstance(right, MatrixBase):
            text = (
                pretty(left, use_unicode=True, wrap_line=False)
                + "\n"
                + text_relation
                + "\n"
                + pretty(right, use_unicode=True, wrap_line=False)
            )
        else:
            text = f"{left} {text_relation} {right}"
        if (
            len(formula) > MAX_STEP_FORMULA
            or len(text) > MAX_STEP_TEXT
            or len(explanation) > MAX_STEP_TEXT
        ):
            raise UnsupportedStep("An intermediate expression exceeds the display budget.")
        self.steps.append(Step(rule, title, explanation, formula, text, depth))

    def check(self, expression, depth=0):
        if depth > MAX_DEPTH or expression.count_ops() > MAX_STEP_OPS:
            raise UnsupportedStep("Expression exceeds the educational complexity budget.")


def equivalent(left, right):
    """Conservative symbolic check, not a proof of a global real domain."""
    from sympy import simplify

    return left == right or simplify(left - right).is_zero is True
