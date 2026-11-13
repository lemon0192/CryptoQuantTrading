"""GPU-accelerated Qt SceneGraph (QSGGeometryNode) financial chart item (P8-D / P8-F)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtQuick import QQuickItem, QSGFlatColorMaterial, QSGGeometry, QSGGeometryNode, QSGNode

from cryptoquanttrading.ui.chart_viewport import ChartFrame

_PAD_X = 10.0
_PAD_Y = 10.0


def _append_rect(
    verts: list[tuple[float, float]],
    x0: float,
    y0: float,
    x1: float,
    y1: float,
) -> None:
    verts.append((x0, y0))
    verts.append((x1, y0))
    verts.append((x1, y1))
    verts.append((x0, y0))
    verts.append((x1, y1))
    verts.append((x0, y1))


def _append_segment_quad(
    verts: list[tuple[float, float]],
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    half_width: float = 1.25,
) -> None:
    dx = x1 - x0
    dy = y1 - y0
    length = (dx * dx + dy * dy) ** 0.5
    if length <= 1e-6:
        _append_rect(verts, x0 - half_width, y0 - half_width, x0 + half_width, y0 + half_width)
        return
    nx = (-dy / length) * half_width
    ny = (dx / length) * half_width
    verts.append((x0 - nx, y0 - ny))
    verts.append((x0 + nx, y0 + ny))
    verts.append((x1 + nx, y1 + ny))
    verts.append((x0 - nx, y0 - ny))
    verts.append((x1 + nx, y1 + ny))
    verts.append((x1 - nx, y1 - ny))


def _map_y(val: float, low: float, high: float, height: float) -> float:
    usable_h = max(1.0, height - 2.0 * _PAD_Y)
    span = max(1e-9, high - low)
    ratio = (val - low) / span
    return _PAD_Y + usable_h * (1.0 - max(0.0, min(1.0, ratio)))


_POINT2D_ATTRIBUTES: QSGGeometry.AttributeSet | None = None


def _point2d_attributes() -> QSGGeometry.AttributeSet:
    """Return a cached module-level Point2D AttributeSet so C++ QSGGeometry never sees a dangling pointer."""
    global _POINT2D_ATTRIBUTES
    if _POINT2D_ATTRIBUTES is None:
        _POINT2D_ATTRIBUTES = QSGGeometry.defaultAttributes_Point2D()
    return _POINT2D_ATTRIBUTES


def _sync_triangle_child(
    child: QSGGeometryNode,
    vertices: list[tuple[float, float]],
    color: QColor,
) -> None:
    count = len(vertices)
    alloc_count = count if count >= 3 else 3
    geometry = child.geometry()
    if geometry.vertexCount() != alloc_count:
        geometry.allocate(alloc_count)
    point_cls = QSGGeometry.Point2D
    pts: list[QSGGeometry.Point2D] = []
    if count >= 3:
        for px, py in vertices:
            pt = point_cls()
            pt.set(px, py)
            pts.append(pt)
    else:
        for _ in range(3):
            pt = point_cls()
            pt.set(0.0, 0.0)
            pts.append(pt)
    geometry.setVertexDataAsPoint2D(pts)
    material = child.material()
    material.setColor(color)
    child.markDirty(QSGNode.DirtyStateBit.DirtyGeometry | QSGNode.DirtyStateBit.DirtyMaterial)


def _new_triangle_node(color: QColor) -> QSGGeometryNode:
    node = QSGGeometryNode()
    geom = QSGGeometry(_point2d_attributes(), 3)
    geom.setDrawingMode(QSGGeometry.DrawingMode.DrawTriangles)
    node.setGeometry(geom)
    node.setFlag(QSGNode.Flag.OwnsGeometry, True)
    mat = QSGFlatColorMaterial()
    mat.setColor(color)
    node.setMaterial(mat)
    node.setFlag(QSGNode.Flag.OwnsMaterial, True)
    return node


class FinancialPlotItem(QQuickItem):
    """Hardware-accelerated Qt SceneGraph item drawing triangles/lines without Python per-pixel canvas overhead."""

    plotKindChanged = Signal()
    frameChanged = Signal()

    def __init__(self, parent: QQuickItem | None = None) -> None:
        super().__init__(parent)
        self.setFlag(QQuickItem.Flag.ItemHasContents, True)
        self._plot_kind = "candles"
        self._positive_color = QColor("#2EA043")
        self._negative_color = QColor("#F85149")
        self._line_color = QColor("#58A6FF")
        self._buy_marker_color = QColor("#00E5FF")
        self._sell_marker_color = QColor("#FFD400")
        self._frame: ChartFrame | None = None
        self._sg_root: QSGNode | None = None
        self._sg_children: tuple[QSGGeometryNode, QSGGeometryNode, QSGGeometryNode, QSGGeometryNode] | None = None

    @Property(str, notify=plotKindChanged)
    def plotKind(self) -> str:
        return self._plot_kind

    @plotKind.setter
    def plotKind(self, value: str) -> None:
        if value != self._plot_kind:
            self._plot_kind = value
            self.plotKindChanged.emit()
            self.update()

    @Property(str, notify=plotKindChanged)
    def positiveColor(self) -> str:
        return self._positive_color.name()

    @positiveColor.setter
    def positiveColor(self, value: str) -> None:
        self._positive_color = QColor(value)
        self.update()

    @Property(str, notify=plotKindChanged)
    def negativeColor(self) -> str:
        return self._negative_color.name()

    @negativeColor.setter
    def negativeColor(self, value: str) -> None:
        self._negative_color = QColor(value)
        self.update()

    @Property(str, notify=plotKindChanged)
    def lineColor(self) -> str:
        return self._line_color.name()

    @lineColor.setter
    def lineColor(self, value: str) -> None:
        self._line_color = QColor(value)
        self.update()

    @Property(int, notify=frameChanged)
    def renderedBarCount(self) -> int:
        if self._frame is None:
            return 0
        if self._plot_kind == "candles":
            return len(self._frame.candles)
        if self._plot_kind == "equity":
            return len(self._frame.equity_points)
        return len(self._frame.drawdown_points)

    @Property(float, notify=frameChanged)
    def axisMin(self) -> float:
        if self._frame is None:
            return 0.0
        if self._plot_kind == "candles":
            return self._frame.min_price
        if self._plot_kind == "equity":
            return self._frame.min_equity
        return 0.0

    @Property(float, notify=frameChanged)
    def axisMax(self) -> float:
        if self._frame is None:
            return 1.0
        if self._plot_kind == "candles":
            return self._frame.max_price
        if self._plot_kind == "equity":
            return self._frame.max_equity
        return self._frame.max_drawdown_pct

    def set_frame(self, frame: ChartFrame | None) -> None:
        """Install clipped viewport frame on GUI thread cleanly without touching storage."""
        self._frame = frame
        self.frameChanged.emit()
        self.update()

    @Slot(float, result="QVariantMap")
    def lookupAtX(self, pixel_x: float) -> dict[str, Any]:
        """Fast crosshair readout using pure coordinates; never triggers SceneGraph rebuild."""
        frame = self._frame
        w = max(1.0, self.width())
        usable_w = max(1.0, w - 2.0 * _PAD_X)
        if frame is None:
            return {"valid": False}

        ratio = max(0.0, min(1.0, (pixel_x - _PAD_X) / usable_w))
        if self._plot_kind == "candles" and frame.candles:
            idx = min(len(frame.candles) - 1, round(ratio * (len(frame.candles) - 1)))
            bar = frame.candles[idx]
            return {
                "valid": True,
                "index": idx,
                "open_ms": bar.open_ms,
                "open": f"{bar.open_f:.4f}",
                "high": f"{bar.high_f:.4f}",
                "low": f"{bar.low_f:.4f}",
                "close": f"{bar.close_f:.4f}",
            }
        if self._plot_kind == "equity" and frame.equity_points:
            idx = min(
                len(frame.equity_points) - 1,
                round(ratio * (len(frame.equity_points) - 1)),
            )
            pt = frame.equity_points[idx]
            return {"valid": True, "index": idx, "value": pt.exact_text}
        if self._plot_kind == "drawdown" and frame.drawdown_points:
            idx = min(
                len(frame.drawdown_points) - 1,
                round(ratio * (len(frame.drawdown_points) - 1)),
            )
            pt = frame.drawdown_points[idx]
            return {"valid": True, "index": idx, "value": pt.exact_text}
        return {"valid": False}

    def updatePaintNode(self, old_node: QSGNode | None, _data: object) -> QSGNode | None:
        w = self.width()
        h = self.height()
        frame = self._frame
        if w <= 2.0 or h <= 2.0 or frame is None:
            self._sg_root = None
            self._sg_children = None
            return None

        root = old_node
        if root is None or root.childCount() != 4 or self._sg_children is None:
            root = QSGNode()
            n0 = _new_triangle_node(self._positive_color)
            n1 = _new_triangle_node(self._negative_color)
            n2 = _new_triangle_node(self._buy_marker_color)
            n3 = _new_triangle_node(self._sell_marker_color)
            # Retain Python references so Shiboken keeps C++ nodes alive while attached.
            self._sg_root = root
            self._sg_children = (n0, n1, n2, n3)
            root.appendChildNode(n0)
            root.appendChildNode(n1)
            root.appendChildNode(n2)
            root.appendChildNode(n3)
        else:
            self._sg_root = root
            n0, n1, n2, n3 = self._sg_children

        usable_w = max(1.0, w - 2.0 * _PAD_X)

        if self._plot_kind == "candles":
            up_verts: list[tuple[float, float]] = []
            down_verts: list[tuple[float, float]] = []
            buy_verts: list[tuple[float, float]] = []
            sell_verts: list[tuple[float, float]] = []

            bars = frame.candles
            n_bars = len(bars)
            if n_bars > 0:
                slot_w = usable_w / max(1, n_bars)
                body_half = max(1.2, min(10.0, slot_w * 0.34))
                wick_half = 0.75
                lo_p, hi_p = frame.min_price, frame.max_price

                for i, c in enumerate(bars):
                    cx = _PAD_X + (i + 0.5) * slot_w
                    y_hi = _map_y(c.high_f, lo_p, hi_p, h)
                    y_lo = _map_y(c.low_f, lo_p, hi_p, h)
                    y_open = _map_y(c.open_f, lo_p, hi_p, h)
                    y_close = _map_y(c.close_f, lo_p, hi_p, h)
                    top_b = min(y_open, y_close)
                    bot_b = max(y_open, y_close)
                    if bot_b - top_b < 1.5:
                        bot_b = top_b + 1.5

                    target = up_verts if c.bullish else down_verts
                    _append_rect(target, cx - wick_half, y_hi, cx + wick_half, y_lo)
                    _append_rect(target, cx - body_half, top_b, cx + body_half, bot_b)

                for m in frame.markers:
                    cx = _PAD_X + (m.bar_pos + 0.5) * slot_w
                    ym = _map_y(m.price_f, lo_p, hi_p, h)
                    sz = 5.5
                    if m.is_buy:
                        buy_verts.extend([(cx, ym - sz), (cx - sz, ym + sz), (cx + sz, ym + sz)])
                    else:
                        sell_verts.extend([(cx - sz, ym - sz), (cx + sz, ym - sz), (cx, ym + sz)])

            _sync_triangle_child(n0, up_verts, self._positive_color)
            _sync_triangle_child(n1, down_verts, self._negative_color)
            _sync_triangle_child(n2, buy_verts, self._buy_marker_color)
            _sync_triangle_child(n3, sell_verts, self._sell_marker_color)
            return root

        if self._plot_kind == "equity":
            line_verts: list[tuple[float, float]] = []
            pts = frame.equity_points
            n_pts = len(pts)
            if n_pts >= 2:
                step_x = usable_w / max(1, n_pts - 1)
                coords = [
                    (_PAD_X + i * step_x, _map_y(p.value_f, frame.min_equity, frame.max_equity, h))
                    for i, p in enumerate(pts)
                ]
                for i in range(len(coords) - 1):
                    _append_segment_quad(
                        line_verts,
                        coords[i][0],
                        coords[i][1],
                        coords[i + 1][0],
                        coords[i + 1][1],
                        half_width=1.4,
                    )
            elif n_pts == 1:
                ym = _map_y(pts[0].value_f, frame.min_equity, frame.max_equity, h)
                _append_rect(line_verts, _PAD_X, ym - 1.4, _PAD_X + usable_w, ym + 1.4)

            _sync_triangle_child(n0, line_verts, self._line_color)
            _sync_triangle_child(n1, [], self._negative_color)
            _sync_triangle_child(n2, [], self._buy_marker_color)
            _sync_triangle_child(n3, [], self._sell_marker_color)
            return root

        # Drawdown plot
        dd_verts: list[tuple[float, float]] = []
        pts = frame.drawdown_points
        n_pts = len(pts)
        top_y = _PAD_Y
        if n_pts >= 2:
            step_x = usable_w / max(1, n_pts - 1)
            max_dd = max(1.0, frame.max_drawdown_pct)
            usable_h = max(1.0, h - 2.0 * _PAD_Y)
            for i in range(n_pts - 1):
                x0 = _PAD_X + i * step_x
                x1 = _PAD_X + (i + 1) * step_x
                y0 = top_y + (pts[i].value_f / max_dd) * usable_h
                y1 = top_y + (pts[i + 1].value_f / max_dd) * usable_h
                dd_verts.extend([(x0, top_y), (x1, top_y), (x1, y1), (x0, top_y), (x1, y1), (x0, y0)])

        dd_alpha = QColor(
            self._negative_color.red(),
            self._negative_color.green(),
            self._negative_color.blue(),
            170,
        )
        _sync_triangle_child(n0, dd_verts, dd_alpha)
        _sync_triangle_child(n1, [], self._positive_color)
        _sync_triangle_child(n2, [], self._buy_marker_color)
        _sync_triangle_child(n3, [], self._sell_marker_color)
        return root


def ensure_chart_qml_registered() -> None:
    """Register GPU FinancialPlotItem QML type idempotently."""
    from PySide6.QtQml import qmlRegisterType

    qmlRegisterType(FinancialPlotItem, "CryptoQuantCharts", 1, 0, "FinancialPlotItem")  # type: ignore[call-overload]


def _render_item_once(item: FinancialPlotItem, w: float, h: float) -> QSGNode | None:
    """Helper used cleanly in tests to exercise SceneGraph node generation."""
    item.setWidth(w)
    item.setHeight(h)
    return item.updatePaintNode(None, None)
