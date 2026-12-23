"""Toolbar icons drawn in code (24 x 24 grid), so they stay sharp at any scale and need no files."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QPolygonF

SIZE = 24
# Each stroke: a list of points (a line), ("arc", x, y, w, h, start, sweep) in degrees, or ("fill", points).
SHAPES = {
    "save": ([(4, 4), (16, 4), (20, 8), (20, 20), (4, 20), (4, 4)], [(8, 4), (8, 9), (15, 9), (15, 4)],
             [(7, 20), (7, 13), (17, 13), (17, 20)]),
    "undo": ([(9, 5), (4, 10), (9, 15)], [(4, 10), (15, 10)], ("arc", 10, 10, 10, 9, 90, -180), [(15, 19), (9, 19)]),
    "redo": ([(15, 5), (20, 10), (15, 15)], [(20, 10), (9, 10)], ("arc", 4, 10, 10, 9, 90, 180), [(9, 19), (15, 19)]),
    "move": ([(12, 3), (12, 21)], [(3, 12), (21, 12)], [(9, 6), (12, 3), (15, 6)], [(9, 18), (12, 21), (15, 18)],
             [(6, 9), (3, 12), (6, 15)], [(18, 9), (21, 12), (18, 15)]),
    "rotate": (("arc", 4, 4, 16, 16, 60, 290), [(16, 1), (16.5, 5.5), (12, 7)]),
    "scale": ([(4, 11), (4, 20), (13, 20), (13, 11), (4, 11)], [(12, 12), (20, 4)], [(14, 4), (20, 4), (20, 10)]),
    "measure": ([(3, 16), (16, 3), (21, 8), (8, 21), (3, 16)], [(7, 12), (9, 14)], [(10, 9), (13, 12)],
                [(13, 6), (15, 8)]),
    "frame": ([(4, 9), (4, 4), (9, 4)], [(15, 4), (20, 4), (20, 9)], [(20, 15), (20, 20), (15, 20)],
              [(9, 20), (4, 20), (4, 15)], ("arc", 9, 9, 6, 6, 0, 360)),
    "snap": ([(6, 4), (6, 13)], ("arc", 6, 7, 12, 12, 180, 180), [(18, 13), (18, 4)], [(6, 8), (9.5, 8)],
             [(14.5, 8), (18, 8)], [(9.5, 4), (9.5, 13)], ("arc", 9.5, 10.5, 5, 5, 180, 180), [(14.5, 13), (14.5, 4)],
             [(6, 4), (9.5, 4)], [(14.5, 4), (18, 4)]),
    "axes": ([(9, 15), (9, 3)], [(9, 15), (21, 15)], [(9, 15), (3, 21)], [(6.5, 5.5), (9, 3), (11.5, 5.5)],
             [(18.5, 12.5), (21, 15), (18.5, 17.5)]),
    "play": (("fill", [(7, 4), (20, 12), (7, 20)]),),
}


def pixmap(name: str, color: str, ratio: float = 3.) -> QPixmap:
    image = QPixmap(round(SIZE * ratio), round(SIZE * ratio))
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(color), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    for shape in SHAPES[name]:
        if shape[0] == "arc":
            painter.drawArc(QRectF(*shape[1:5]), round(shape[5] * 16), round(shape[6] * 16))
        elif shape[0] == "fill":
            painter.setBrush(QColor(color))
            painter.drawPolygon(QPolygonF([QPointF(*p) for p in shape[1]]))
        else:
            painter.drawPolyline(QPolygonF([QPointF(*p) for p in shape]))
    painter.end()
    return image


def icon(name: str, color: str = "#dce6ef") -> QIcon:
    result = QIcon(pixmap(name, color))
    result.addPixmap(pixmap(name, "#53636f"), QIcon.Mode.Disabled)
    return result
