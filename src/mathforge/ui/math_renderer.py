"""Offline typesetting of trusted, engine-generated LaTeX."""

from decimal import Context, Decimal, DecimalException, Inexact, localcontext

import numpy as np
from matplotlib.font_manager import FontProperties
from matplotlib.mathtext import MathTextParser
from PySide6.QtGui import QColor, QImage, QPixmap

from mathforge.ui.theme import COLORS

MAX_LATEX_LENGTH = 256
MAX_RASTER_WIDTH = 4096
MAX_RASTER_HEIGHT = 1024
_FONT = FontProperties(size=19, math_fontfamily="stix")
_PATH_PARSER = MathTextParser("path")
_RASTER_PARSER = MathTextParser("agg")


def render_math(latex: str) -> QPixmap | None:
    """Render small formulas with MathText; return None for plain-text fallback."""
    if not latex or len(latex) > MAX_LATEX_LENGTH:
        return None
    try:
        formula = f"${latex}$"
        # Measure vector geometry first; never allocate an oversized raster.
        dimensions = _PATH_PARSER.parse(formula, dpi=144, prop=_FONT)
        if dimensions.width > MAX_RASTER_WIDTH or dimensions.height > MAX_RASTER_HEIGHT:
            return None
        raster = _RASTER_PARSER.parse(formula, dpi=144, prop=_FONT)
        alpha = np.asarray(raster.image)
        height, width = alpha.shape
        if not 0 < width <= MAX_RASTER_WIDTH or not 0 < height <= MAX_RASTER_HEIGHT:
            return None
        # MathText already supplies an antialiased coverage mask. Transfer it to
        # Qt directly rather than creating a Matplotlib figure and a PNG.
        rgba = np.empty((height, width, 4), dtype=np.uint8)
        color = QColor(COLORS["text"])
        rgba[..., :3] = (color.red(), color.green(), color.blue())
        rgba[..., 3] = alpha
        image = QImage(rgba.data, width, height, width * 4, QImage.Format.Format_RGBA8888)
        pixmap = QPixmap.fromImage(image.copy())
        if pixmap.isNull():
            return None
        pixmap.setDevicePixelRatio(1.5)
        return pixmap
    except (ValueError, RuntimeError, OSError, OverflowError, MemoryError):
        return None


def decimal_preview(exact_text: str) -> str:
    """Display a bounded decimal approximation of an exact rational fraction."""
    if "/" not in exact_text:
        return ""
    numerator, denominator = exact_text.split("/", 1)
    try:
        with localcontext(Context(prec=12)) as context:
            decimal = Decimal(numerator) / Decimal(denominator)
            label = "Approximate decimal" if context.flags[Inexact] else "Decimal"
    except DecimalException:
        return ""
    return f"{label}: {decimal}"
