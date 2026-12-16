import hashlib
from pathlib import Path
import pytest
from electrolab.text_import import TextImporter
from electrolab.workflow import load_xrd
from electrolab.model import ColumnMapping, DataError
from electrolab.cli import main

FIXTURE = Path(__file__).parent / "fixtures/smartlab_2.txt"


def test_real_smartlab(tmp_path):
    if not (Path(__file__).parent/"fixtures/smartlab_2.txt").is_file():
        pytest.skip("Local instrument fixture required: smartlab_2.txt")
    before = hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    table = TextImporter().read(FIXTURE)
    curve = load_xrd(FIXTURE, ColumnMapping(0, 1, "deg", "cps"))
    assert table.source.importer == "rigaku-smartlab"
    assert table.lines[0] == 751 and len(curve.x) == 3501
    assert (curve.x[0], curve.y[0]) == (10, 4118.3334)
    assert (curve.x[-1], curve.y[-1]) == (80, 1215)
    assert main(["export", str(FIXTURE), str(tmp_path / "cli"), "--x","1","--y","2","--backend","mock"]) == 0
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest() == before


@pytest.mark.parametrize("prefix", [0, 7, 1000])
def test_variable_preamble(tmp_path, prefix):
    file = tmp_path / "data.txt"
    file.write_text('*FILE_TYPE "RAS_RAW"\n' + '*FOCUS "0.4mm x 12mm λ"\n' * prefix +
                    '*MEAS_DATA_COUNT "3"\n10 3\n11 5\n12 2', encoding="utf-8")
    table = TextImporter().read(file)
    assert table.lines[0] == prefix + 3
    assert len(table.frame) == 3


@pytest.mark.parametrize("data,message", [
    ("10 2\n11 4\n12 bad", "第 4 行"),
    ("10 2\n11 4\n12 nan", "第 4 行"),
    ("10 2\n11 4\n12 3 8", "第 4 行"),
    ("10 bad\n11 4\n12 8", "第 2 行"),
    ('10 2\n11 4\n*MEAS_DATA_COUNT "3"', "第 4 行"),
])
def test_damaged_data(tmp_path, data, message):
    file = tmp_path / "bad.txt"
    file.write_text('*FILE_TYPE "RAS_RAW"\n'+data)
    with pytest.raises(DataError, match=message):
        TextImporter().read(file)


def test_count_and_blank_lines(tmp_path):
    file = tmp_path / "blank.txt"
    file.write_text('*FILE_TYPE "RAS_RAW"\n*MEAS_DATA_COUNT "3"\n10 3\n11 4\n\n12 8')
    table = TextImporter().read(file)
    assert table.lines == (3,4,6) and "5" in table.warnings[0]
    file.write_text(file.read_text().replace('"3"', '"4"'))
    with pytest.raises(DataError, match="实际读取 3"):
        TextImporter().read(file)
