import hashlib
import json
from pathlib import Path

import pytest

from electrolab.backends import MockBackend
from electrolab.cli import main
from electrolab.model import ColumnMapping, DataError, PlotStyle
from electrolab.text_import import TextImporter
from electrolab.workflow import export_xrd, load_xrd

EXAMPLE = Path(__file__).parent / "fixtures" / "synthetic_xrd.csv"


@pytest.mark.parametrize(("delimiter", "encoding"), [
    (";", "utf-8-sig"), ("\t", "utf-16"), (",", "gb18030"), (" ", "utf-8"),
])
def test_import_mapping_preserves_order_duplicates_and_sign(tmp_path, delimiter, encoding):
    source = tmp_path / "data.txt"
    source.write_text(f"强度{delimiter}角度\n-4{delimiter}30\n6{delimiter}20\n9{delimiter}20",
                      encoding=encoding)
    curve = load_xrd(source, ColumnMapping(1, 0, "deg", "counts"))
    assert curve.x == (30, 20, 20)
    assert curve.y == (-4, 6, 9)
    assert curve.source.header
    assert curve.mapping.y_unit == "counts"


@pytest.mark.parametrize("value", ["", "nan", "inf", "bad"])
def test_invalid_values_report_physical_line(tmp_path, value):
    source = tmp_path / "data.csv"
    source.write_text(f"Angle,Intensity\n20,1\n\n21,{value}\n22,4")
    with pytest.raises(DataError, match=r"Y .*4"):
        load_xrd(source, ColumnMapping(0, 1))


def test_duplicate_headers_are_positionally_addressed(tmp_path):
    source = tmp_path / "data.csv"
    source.write_text('"2 theta, scan",Y,Y\n20,2,12\n21,3,13')
    assert load_xrd(source, ColumnMapping(0, 2)).y == (12, 13)


def test_header_override_keeps_first_row(tmp_path):
    source = tmp_path / "data.csv"
    source.write_text("20,1\n21,2\n22,3")
    assert not TextImporter().read(source).source.header
    assert load_xrd(source, ColumnMapping(0, 1), header=True).x == (21, 22)


def test_ragged_rows_and_bad_columns(tmp_path):
    source = tmp_path / "data.csv"
    source.write_text("x,y\n1,2\n3,4,5")
    with pytest.raises(DataError, match=r"3 .*3"):
        TextImporter().read(source)
    with pytest.raises(DataError, match="X/Y"):
        load_xrd(EXAMPLE, ColumnMapping(0, 0))


def test_cli_mock_and_provenance(tmp_path):
    before = EXAMPLE.read_bytes()
    output = tmp_path / "result"
    assert main(["export", str(EXAMPLE), str(output), "--x", "1", "--y", "2",
                 "--y-unit", "counts", "--backend", "mock"]) == 0
    record = json.loads((output / "run.json").read_text(encoding="utf-8"))
    plot = json.loads((output / "mock-plot.json").read_text(encoding="utf-8"))
    assert record["source"]["sha256"] == hashlib.sha256(before).hexdigest()
    assert record["mapping"]["index_base"] == 0
    assert record["point_count"] == 13
    assert plot["axis_titles"] == ["2θ (deg)", "Intensity (counts)"]
    assert max(plot["points"], key=lambda pair: pair[1]) == [28, 120]
    assert (output / "curve.csv").read_text().splitlines()[1] == "20.0,10.0"
    assert list(output.glob("*.opju")) == []
    assert EXAMPLE.read_bytes() == before
    with pytest.raises(FileExistsError):
        export_xrd(load_xrd(EXAMPLE, ColumnMapping(0, 1)), PlotStyle(), output, MockBackend())


def test_failed_backend_does_not_publish_partial_output(tmp_path):
    class FailingBackend:
        id = "failing"

        def export(self, data, style, directory):
            (directory / "partial").write_text("partial")
            raise RuntimeError("backend failed")

    with pytest.raises(RuntimeError, match="backend failed"):
        export_xrd(load_xrd(EXAMPLE, ColumnMapping(0, 1)), PlotStyle(),
                   tmp_path / "result", FailingBackend())
    assert list(tmp_path.iterdir()) == []

