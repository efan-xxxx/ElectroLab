"""Isolated CV mapping dialog; selected cycle objects supplied by CVWindow."""
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile

import contourpy
import numpy as np
import pandas as pd
import pyqtgraph as pg
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

from .cv_mapping import build_cv_maps, shared_limits


def draw_contour(plot, mapping, z, cmap, levels):
    """Filled contour polygons in true, potentially nonuniform, axis coordinates."""
    masked = np.ma.masked_invalid(z)
    if not np.any(np.isfinite(z[:-1, :-1]) & np.isfinite(z[1:, :-1]) &
                  np.isfinite(z[:-1, 1:]) & np.isfinite(z[1:, 1:])):
        plot.addItem(pg.TextItem("No measured 2-D region", color="#667788"))
        return
    generator = contourpy.contour_generator(x=mapping.potential, y=mapping.rows,
        z=masked, corner_mask=False, fill_type="OuterOffset")
    for low, high in zip(levels[:-1], levels[1:]):
        points, offsets = generator.filled(float(low), float(high))
        color = cmap.mapToQColor(float((low+high-2*levels[0])/(2*(levels[-1]-levels[0]))))
        path = G.QPainterPath(); path.setFillRule(C.Qt.FillRule.OddEvenFill)
        for polygon, boundaries in zip(points, offsets):
            for start, stop in zip(boundaries[:-1], boundaries[1:]):
                ring = polygon[start:stop]
                if len(ring) < 3:
                    continue
                path.moveTo(*ring[0]);
                for x, y in ring[1:]:
                    path.lineTo(float(x), float(y))
                path.closeSubpath()
        if not path.isEmpty():
            item = W.QGraphicsPathItem(path)
            item.setPen(G.QPen(C.Qt.PenStyle.NoPen)); item.setBrush(G.QBrush(color))
            plot.addItem(item)


class CVMappingDialog(W.QDialog):
    def __init__(self, cycles, parent=None):
        super().__init__(parent)
        self.cycles = tuple(cycles)
        self.maps = []
        self.setWindowTitle("CV Mapping · 等高线图")
        self.resize(1050, 740)
        layout = W.QVBoxLayout(self)
        controls = W.QHBoxLayout(); layout.addLayout(controls)
        self.axis = W.QComboBox(); self.axis.addItems(["多扫速", "多循环"])
        self.average = W.QCheckBox("显式平均同一行的多个对象")
        self.absolute = W.QCheckBox("电流绝对值"); self.absolute.setChecked(True)
        self.points = W.QSpinBox(); self.points.setRange(51, 2001); self.points.setValue(401)
        self.level_count = W.QSpinBox(); self.level_count.setRange(5, 100); self.level_count.setValue(30)
        run = W.QPushButton("生成等高线")
        self.export = W.QPushButton("导出数据 (.xlsx)"); self.export.setEnabled(False)
        for widget in (self.axis, self.average, self.absolute, W.QLabel("电位网格"), self.points,
                       W.QLabel("色阶"), self.level_count, run, self.export):
            controls.addWidget(widget)
        self.status = W.QLabel("请使用左侧 CV 树勾选每个扫速/圈数的数据。")
        self.status.setWordWrap(True); layout.addWidget(self.status)
        scroll = W.QScrollArea(); scroll.setWidgetResizable(True); layout.addWidget(scroll)
        self.graphics = pg.GraphicsLayoutWidget(); self.graphics.setBackground('w')
        scroll.setWidget(self.graphics)
        run.clicked.connect(self.generate); self.export.clicked.connect(self.save)
        for widget, signal in ((self.axis, self.axis.currentIndexChanged), (self.average, self.average.toggled),
                (self.absolute, self.absolute.toggled), (self.points, self.points.valueChanged),
                (self.level_count, self.level_count.valueChanged)):
            signal.connect(self.invalidate)
        self.generate()

    def invalidate(self, *_):
        self.maps = []; self.export.setEnabled(False); self.graphics.clear()
        self.status.setText("参数已改变，请重新生成。")

    def generate(self):
        self.invalidate()
        try:
            maps = build_cv_maps(self.cycles, axis="scan_rate" if self.axis.currentIndex() == 0 else "cycle",
                                  points=self.points.value(), average_replicates=self.average.isChecked())
            absolute = self.absolute.isChecked(); limits = shared_limits(maps, absolute=absolute)
            levels = np.linspace(*limits, self.level_count.value()+1)
            # Expand zero edge slightly for the all-zero / exact minimum case.
            levels[0] = np.nextafter(levels[0], -np.inf)
            cmap = pg.colormap.get('viridis' if absolute else 'CET-D1')
            self.graphics.setMinimumHeight(max(400, 300*len(maps)))
            for row, mapping in enumerate(maps):
                for col, (label, z) in enumerate((("Anodic", mapping.anodic), ("Cathodic", mapping.cathodic))):
                    plot = self.graphics.addPlot(row=row, col=col, title=f"{escape(mapping.sample)} · {label}")
                    draw_contour(plot, mapping, np.abs(z) if absolute else z, cmap, levels)
                    plot.setLabel('bottom', 'Potential (V)'); plot.setLabel('left', mapping.axis_label)
                    plot.setXRange(mapping.potential[0], mapping.potential[-1], padding=0)
                    plot.setYRange(mapping.rows[0], mapping.rows[-1], padding=0)
            bar = pg.ColorBarItem(values=limits, colorMap=cmap, interactive=False,
                                  label=f"{'|Current|' if absolute else 'Current'} ({maps[0].current_unit})")
            self.graphics.addItem(bar, row=0, col=2, rowspan=len(maps))
            self.maps = maps; self.export.setEnabled(True)
            self.status.setText("共同色标；仅在实测电位范围内逐支路插值。缺测区留白；扫速/圈数之间的色阶是绘图插值，不是实测点。")
        except (ValueError, RuntimeError) as exc:
            self.status.setText(str(exc))

    def save(self):
        if not self.maps:
            return
        path, _ = W.QFileDialog.getSaveFileName(self, "导出 CV Mapping 数据", "CV_Mapping.xlsx", "Excel (*.xlsx)")
        if not path:
            return
        if not path.lower().endswith('.xlsx'):
            path += '.xlsx'
        temp = None
        try:
            limits = shared_limits(self.maps, absolute=self.absolute.isChecked())
            with NamedTemporaryFile(suffix='.xlsx', dir=Path(path).parent, delete=False) as file:
                temp = Path(file.name)
            with pd.ExcelWriter(temp, engine='openpyxl') as writer:
                meta = []
                for k, m in enumerate(self.maps, 1):
                    for label, z, counts in (("Anodic", m.anodic, m.anodic_counts), ("Cathodic", m.cathodic, m.cathodic_counts)):
                        frame = pd.DataFrame(z, index=m.rows, columns=m.potential)
                        frame.index.name = m.axis_label
                        frame.to_excel(writer, sheet_name=f"{k}_{label}_signed")
                        pd.DataFrame(counts, index=m.rows, columns=m.potential).to_excel(writer, sheet_name=f"{k}_{label}_counts")
                    for y, ids in zip(m.rows, m.object_ids):
                        meta.append(dict(sample=m.sample, axis=m.axis_label, row=y, current_unit=m.current_unit,
                            object_ids=';'.join(ids), grid_points=len(m.potential), averaging=self.average.isChecked(),
                            absolute_display=self.absolute.isChecked(), color_min=limits[0], color_max=limits[1],
                            interpolation='branchwise linear; no extrapolation; missing blank; signed matrix'))
                pd.DataFrame(meta).to_excel(writer, sheet_name='Metadata', index=False)
                sources = []
                for c in self.cycles:
                    source = c.source
                    sources.append(dict(object_id=c.id, sample=c.sample, rate_V_s=c.rate, cycle=c.number,
                        object_type=c.object_type, complete=c.complete, source_path=str(source.path),
                        source_sha256=source.sha256, source_start_line=source.start_line, method=c.method,
                        current_unit=c.current_unit, source_first_row=c.source_rows[0], source_last_row=c.source_rows[-1]))
                pd.DataFrame(sources).to_excel(writer, sheet_name='Sources', index=False)
            temp.replace(path)
            self.status.setText(f"已导出 {path}；Origin 可读取矩阵数据，工程模板导出尚未接入。")
        except (OSError, ValueError) as exc:
            self.status.setText(f"导出失败：{exc}")
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
