"""Offline typesetting of trusted, engine-generated LaTeX."""

from io import BytesIO

from matplotlib import rc_context
from matplotlib.font_manager import FontProperties
from matplotlib.mathtext import MathTextParser, math_to_image
from PySide6.QtGui import QPixmap

from mathforge.ui.theme import COLORS

MAX_LATEX_LENGTH = 256
MAX_RASTER_WIDTH = 4096
MAX_RASTER_HEIGHT = 1024


def render_math(latex: str) -> QPixmap | None:
    """Render small formulas with MathText; return None for plain-text fallback."""
    if not latex or len(latex) > MAX_LATEX_LENGTH:
        return None
    try:
        buffer = BytesIO()
        with rc_context(
            {"savefig.transparent": True, "mathtext.fontset": "stix", "text.usetex": False}
        ):
            formula = f"${latex}$"
            font = FontProperties(size=19)
            dimensions = MathTextParser("path").parse(formula, dpi=144, prop=font)
            if dimensions.width > MAX_RASTER_WIDTH or dimensions.height > MAX_RASTER_HEIGHT:
                return None
            math_to_image(
                formula,
                buffer,
                prop=font,
                dpi=144,
                format="png",
                color=COLORS["text"],
            )
        pixmap = QPixmap()
        if not pixmap.loadFromData(buffer.getvalue(), "PNG"):
            return None
        pixmap.setDevicePixelRatio(1.5)
        return pixmap
    except (ValueError, RuntimeError, OSError, OverflowError, MemoryError):
        return None
