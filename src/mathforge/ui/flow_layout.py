"""Width-aware rows that wrap controls without clipping their labels."""

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QWidgetItem


class FlowLayout(QLayout):
    """Lay out visible widgets in rows using their actual Qt size hints.

    Unlike a horizontal box, the minimum width is the widest individual control,
    not the sum of all controls. Stretchable controls fill remaining row space.
    """

    def __init__(self, parent=None, *, spacing=6):
        super().__init__(parent)
        self._items = []
        self._stretches = {}
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)

    def addWidget(self, widget, stretch=0):
        self.addChildWidget(widget)
        item = QWidgetItem(widget)
        self._stretches[item] = stretch
        self.addItem(item)

    def addItem(self, item):
        self._items.append(item)
        self.invalidate()

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            item = self._items.pop(index)
            self._stretches.pop(item, None)
            self.invalidate()
            return item
        return None

    def expandingDirections(self):
        return Qt.Orientation.Horizontal

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._arrange(QRect(0, 0, width, 0), measure=True)

    def minimumSize(self):
        size = QSize(0, 0)
        for item in self._items:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def sizeHint(self):
        # Natural single-row size, while minimumSize permits wrapping.
        items = [item for item in self._items if not item.isEmpty()]
        if not items:
            return self.minimumSize()
        margins = self.contentsMargins()
        return QSize(
            sum(item.sizeHint().width() for item in items)
            + self.spacing() * (len(items) - 1)
            + margins.left()
            + margins.right(),
            max(item.sizeHint().height() for item in items) + margins.top() + margins.bottom(),
        )

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._arrange(rect, measure=False)

    def _arrange(self, rect, *, measure):
        margins = self.contentsMargins()
        available = max(0, rect.width() - margins.left() - margins.right())
        gap = self.spacing()
        rows = []
        row = []
        used = 0
        for item in self._items:
            if item.isEmpty():
                continue
            hint = item.sizeHint().expandedTo(item.minimumSize())
            width = max(item.minimumSize().width(), min(available, hint.width()))
            if row and used + gap + width > available:
                rows.append(row)
                row, used = [], 0
            used += width + (gap if row else 0)
            row.append((item, width, hint.height()))
        if row:
            rows.append(row)

        y = rect.y() + margins.top()
        for row in rows:
            extra = max(0, available - sum(width for _, width, _ in row) - gap * (len(row) - 1))
            weight = sum(self._stretches.get(item, 0) for item, _, _ in row)
            x = rect.x() + margins.left()
            row_height = max(height for _, _, height in row)
            for item, width, height in row:
                stretch = self._stretches.get(item, 0)
                if weight and stretch:
                    addition = extra * stretch // weight
                    width += addition
                    extra -= addition
                    weight -= stretch
                if not measure:
                    item.setGeometry(QRect(x, y + (row_height - height) // 2, width, height))
                x += width + gap
            y += row_height + gap
        return y - rect.y() - (gap if rows else 0) + margins.bottom()
