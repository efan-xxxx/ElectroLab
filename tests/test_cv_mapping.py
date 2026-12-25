"""Known synthetic CV matrices; no real measurements or Origin required."""
from types import SimpleNamespace

import numpy as np
import pytest

from electrolab.cv_mapping import build_cv_maps, shared_limits
from electrolab.model import DataError


def cv(key, rate, number=1, *, sample='A', offset=0, partial=False, unit='A', start=1):
    e = np.linspace(start, 3, 9)
    i = e*rate + offset
    potential = e if partial else np.r_[e, e[-2::-1]]
    current = i if partial else np.r_[i, -i[-2::-1]]
    segments = [SimpleNamespace(start_index=0, end_index=8, direction=1)]
    if not partial:
        segments.append(SimpleNamespace(start_index=8, end_index=16, direction=-1))
    return SimpleNamespace(id=key, sample=sample, rate=rate, number=number, current_unit=unit,
        potential=potential, current=current, segments=segments, direction_override=None, object_name=key,
        source=SimpleNamespace(path='synthetic', sha256='synthetic', start_line=1),
        object_type='half_cycle' if partial else 'full_cycle', complete=not partial, method='synthetic',
        source_rows=tuple(range(1,len(potential)+1)))


def test_multirate_signed_branches_and_coordinates():
    maps = build_cv_maps([cv('a', .0005), cv('b', .0001)], points=9)
    m = maps[0]
    np.testing.assert_allclose(m.rows, [.1, .5])
    np.testing.assert_allclose(m.anodic[0], m.potential*.0001)
    np.testing.assert_allclose(m.cathodic[1,:-1], -m.potential[:-1]*.0005)
    assert m.cathodic[1,-1] > 0  # the actual shared reversal point is preserved
    assert m.object_ids == (('b',), ('a',))
    assert shared_limits(maps, absolute=False) == (-.0015, .0015)


def test_partial_and_no_extrapolation():
    m = build_cv_maps([cv('a', .0001), cv('b', .0002, partial=True, start=2)], points=9)[0]
    assert np.isnan(m.cathodic[1]).all()
    assert np.isnan(m.anodic[1,:4]).all()
    assert np.all(m.cathodic_counts[1] == 0)
    assert np.isfinite(m.anodic[1,4:]).all()


def test_same_row_requires_explicit_average_and_preserves_ids():
    data = [cv('a', .0001), cv('b', .0001, offset=2), cv('c', .0002)]
    with pytest.raises(DataError, match='averaging'):
        build_cv_maps(data)
    m = build_cv_maps(data, average_replicates=True, points=9)[0]
    np.testing.assert_allclose(m.anodic[0], m.potential*.0001+1)
    assert np.all(m.anodic_counts[0] == 2)
    assert m.object_ids[0] == ('a','b')


def test_cycles_units_and_comparison_groups():
    data = [cv('a', .0001, 1), cv('b', .0001, 3), cv('c', .0001, 1, sample='B'), cv('d', .0001, 4, sample='B')]
    m, n = build_cv_maps(data, axis='cycle')
    assert list(m.rows) == [1,3] and list(n.rows) == [1,4]
    np.testing.assert_array_equal(m.potential, n.potential)
    with pytest.raises(DataError, match='one scan rate'):
        build_cv_maps([cv('a', .0001), cv('b', .0002, 2)], axis='cycle')
    with pytest.raises(DataError, match='same current unit'):
        build_cv_maps([cv('a', .0001), cv('b', .0002, unit='A/g')])


def test_gui_filled_contours(monkeypatch, tmp_path):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('contourpy'); pytest.importorskip('PySide6'); pytest.importorskip('pyqtgraph')
    from PySide6.QtWidgets import QApplication, QFileDialog
    from openpyxl import load_workbook
    from electrolab.cv_mapping_ui import CVMappingDialog
    app = QApplication.instance() or QApplication([])
    dialog = CVMappingDialog([cv('a', .0001), cv('b', .0005), cv('c', .001)])
    assert dialog.maps, dialog.status.text()
    assert dialog.export.isEnabled()
    dialog.absolute.setChecked(False)
    assert not dialog.export.isEnabled()
    dialog.generate()
    assert dialog.maps, dialog.status.text()
    path = tmp_path / 'map.xlsx'
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *_: (str(path), 'Excel'))
    dialog.save()
    assert path.exists(), dialog.status.text()
    with path.open('rb') as file:
        workbook = load_workbook(file, read_only=True)
        assert 'Metadata' in workbook.sheetnames and 'Sources' in workbook.sheetnames
        assert '1_Cathodic_signed' in workbook.sheetnames
        workbook.close()
    dialog.close()
