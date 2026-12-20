"""Offline typesetting of trusted, engine-generated LaTeX."""

from io import BytesIO

from matplotlib import rc_context
from matplotlib.font_manager import FontProperties
from matplotlib.mathtext import math_to_image
from PySide6.QtGui import QPixmap

from mathforge.ui.theme import COLORS

MAX_LATEX_LENGTH = 256


def render_math(latex: str) -> QPixmap | None:
    """Render small formulas with MathText; return None for plain-text fallback."""
    if not latex or len(latex) > MAX_LATEX_LENGTH:
        return None
    try:
        buffer = BytesIO()
        with rc_context(
            {"savefig.transparent": True, "mathtext.fontset": "stix", "text.usetex": False}
        ):
            math_to_image(
                f"${latex}$",
                buffer,
                prop=FontProperties(size=19),
                dpi=144,
                format="png",
                color=COLORS["text"],
            )
        pixmap = QPixmap()
        if not pixmap.loadFromData(buffer.getvalue(), "PNG"):
            return None
        pixmap.setDevicePixelRatio(1.5)
        return pixmap
    except (ValueError, RuntimeError, OSError):
        return None
