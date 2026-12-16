import hashlib
from pathlib import Path
import pytest
from PySide6.QtWidgets import QApplication
from electrolab.cv_data import CVSession,CVMapping
from electrolab.cv_import_dialog import CVImportDialog
from electrolab.text_import import TextImporter
from electrolab.model import DataError

FIXTURE=Path(__file__).parent/"fixtures/corrtest_real_cv.txt"


def test_actual_corrtest_mapping_and_cycles():
    if not (Path(__file__).parent/"fixtures/corrtest_real_cv.txt").is_file():
        pytest.skip("Local instrument fixture required: corrtest_real_cv.txt")
    before=hashlib.sha256(FIXTURE.read_bytes()).hexdigest()
    app=QApplication.instance() or QApplication([])
    dialog=CVImportDialog(FIXTURE)
    assert dialog.i_unit.currentText()=="A/cm2"
    assert dialog.rate.text()=="0.1"
    assert dialog.mapping().cycle==3
    assert dialog.mapping().rate is None
    dialog.v_unit.setCurrentText("V/s")
    assert float(dialog.rate.text())==.0001
    dialog.v_unit.setCurrentText("mV/s")
    assert float(dialog.rate.text())==.1
    session=CVSession()
    cycles=session.add(FIXTURE,**dialog.parameters())
    assert len(cycles)==5
    assert [c.object_type for c in cycles]==["half_cycle","full_cycle","full_cycle","full_cycle","half_cycle"]
    assert [len(c.potential) for c in cycles]==[22403,92026,92027,92030,22418]
    assert cycles[0].potential[0]==3.18010 and cycles[0].current[0]==2.37949e-8
    assert cycles[0].source_rows[0]==3
    assert all(c.current_unit=="A/cm2" and c.rate==.0001 for c in cycles)
    assert len({r for c in cycles for r in c.source_rows})==320902
    assert hashlib.sha256(FIXTURE.read_bytes()).hexdigest()==before
    dialog.close()


def test_corrtest_bad_data_and_marker(tmp_path):
    p=tmp_path/"bad.txt"
    p.write_text("CSStudioFile,ID_CV,bad\nE(V)\ti(A/cm²)\tT(s)\n0\t1\t0\n1\t2\t1  2 CYCLE\n",encoding="utf-8")
    with pytest.raises(DataError,match="圈标记不连续"):
        TextImporter().read(p)
    p.write_text(p.read_text(encoding="utf-8").replace("1  2 CYCLE","NaN"),encoding="utf-8")
    with pytest.raises(DataError,match="无效数值"):
        TextImporter().read(p)


def test_cv_start_line_preview_and_independent_source_views(tmp_path):
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "多圈 扫描.csv"
    content = "instrument preamble\nE,I,Cycle\n0,1,1\n1,2,1\n0,3,1\n\n0,4,2\n1,5,2\n0,6,2\n"
    path.write_text(content, encoding="utf8")
    dialog = CVImportDialog(path)
    assert not dialog.ok.isEnabled()
    dialog.start_line.setValue(2)
    assert dialog.ok.isEnabled() and dialog.mapping().cycle == 2
    dialog.rate.setText("0.1")
    session = CVSession()
    full = session.add_table(dialog.table, **dialog.parameters())
    assert [c.source_rows for c in full] == [(3,4,5), (7,8,9)]
    dialog.start_line.setValue(7)
    dialog.columns["Cycle Index"].setCurrentIndex(3)
    tail = session.add_table(dialog.table, **dialog.parameters())
    assert tail[0].source_rows == (7,8,9)
    assert [r["start_line"] for r in session.imports] == [2,7]
    assert len(session.raw) == 2
    session.remove_sources([tail[0].id])
    assert list(session.raw.values())[0].lines == (3,4,5,7,8,9)
    dialog.start_line.setValue(6)
    assert dialog.table is None and not dialog.ok.isEnabled()
    assert path.read_text(encoding="utf8") == content
    dialog.close()

@pytest.mark.origin
@pytest.mark.skipif(__import__("os").getenv("ELECTROLAB_TEST_ORIGIN") != "1", reason="requires Origin")
def test_start_line_export_metadata(tmp_path):
    import pandas as pd
    from electrolab.cv_export import export_cv
    from electrolab.template_library import TemplateLibrary
    path = tmp_path / "扫描 前言.csv"
    path.write_text("report\nE,I,Cycle\n0,1,1\n1,2,1\n0,3,1\n", encoding="utf8")
    session = CVSession()
    cycles = session.add(path, CVMapping(0,1,cycle=2), "Synthetic", 0.1, start_line=2)
    out = export_cv(session, [c.id for c in cycles], [], tmp_path/"out",
                    library=TemplateLibrary(tmp_path/"library"))
    metadata = pd.read_excel(out/"Raw_Data.xlsx", sheet_name="Import_Metadata")
    assert metadata["start_line"].tolist() == [2]
    assert pd.read_excel(out/"Raw_Data.xlsx", sheet_name="Raw_1")["I"].tolist() == [1,2,3]
    import subprocess
    import sys
    probe = """
import sys
from electrolab.backends import _OriginSession
with _OriginSession()._connection() as (op, _):
    assert op.open(sys.argv[1], readonly=True)
    graph = next(op.pages("g"))
    graph[0].axis("x").title = "Verified CV potential"
    assert graph[0].axis("x").title == "Verified CV potential"
    assert op.save(sys.argv[2])
"""
    subprocess.run([sys.executable, "-c", probe, str(out/"CV_Analysis.opju"),
                    str(tmp_path/"edited.opju")], check=True, timeout=90)

def test_corrtest_preserves_raw_tokens_and_marker_rows(tmp_path):
    path = tmp_path / "synthetic-annotations.txt"
    header = "CSStudioFile,ID_CV,bad\nE(V)\ti(A)\tT(s)\n"
    path.write_text(header + "0.00\t-2e-6\t 0.000  \n0.50\t1E-05\t1.5   1 cycle\n0.0\t+3.000\t2.000\n")
    raw = TextImporter().read(path)
    assert raw.lines == (3,4,5)
    assert raw.frame.values.tolist() == [
        ["0.00","-2e-6","0.000",1,""],
        ["0.50","1E-05","1.5",1,"1 CYCLE"],
        ["0.0","+3.000","2.000",2,""],
    ]
    path.write_text(header + "0\t1\t0\n\t\t\n")
    with pytest.raises(DataError, match="第 4 行为空行"):
        TextImporter().read(path)
