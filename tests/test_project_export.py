import os
from pathlib import Path
import subprocess
import sys
import pytest
from electrolab.backends import OriginBackend
from electrolab.model import ColumnMapping, PlotStyle
from electrolab.workflow import load_xrd, export_xrd
from electrolab.project_export import export_project

@pytest.mark.origin
@pytest.mark.skipif(os.getenv("ELECTROLAB_TEST_ORIGIN") != "1", reason="requires Origin")
def test_export_center_modes(tmp_path):
    source = Path(__file__).parent / "fixtures/synthetic_xrd.csv"
    curve = load_xrd(source, ColumnMapping(0,1))
    bundle = export_xrd(curve, PlotStyle(export_width=600), tmp_path/"bundle", OriginBackend())
    for mode, count in (("plot",1),("data",3),("full",4)):
        out = export_project(bundle,tmp_path/mode,mode)
        code = """
import sys
from electrolab.backends import _OriginSession
with _OriginSession()._connection() as (op,_):
    assert op.open(sys.argv[1])
    books=list(op.pages('w'))
    assert len(books)>=int(sys.argv[2]), [(b.name,b.lname) for b in books]
    assert len(list(op.pages('g')))==1
    graph=next(op.pages('g'))
    graph[0].axis('x').title='Edited in Origin'
    assert graph[0].axis('x').title=='Edited in Origin'
    sheet=next(b[0] for b in books if b.lname=="XRD Data")
    if int(sys.argv[2])>=3:
        assert any(b.lname=="Processed Data" for b in books)
    if int(sys.argv[2])==4:
        assert any(b.lname=="Analysis Results" for b in books)
    assert sheet.to_list(1)[0]==10
    sheet.from_list(1,[123,456])
    assert sheet.to_list(1)[:2]==[123,456]
    assert op.save(sys.argv[3])
"""
        check = subprocess.run([sys.executable,"-c",code,str(out/"xrd.opju"),str(count),
                                str(tmp_path/f"{mode}-edited.opju")],capture_output=True,text=True,timeout=60)
        assert check.returncode==0, check.stderr
    assert curve.source.sha256 == __import__("hashlib").sha256(source.read_bytes()).hexdigest()
