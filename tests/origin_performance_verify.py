import json
from pathlib import Path
import numpy as np
import pandas as pd
from electrolab.backends import _OriginSession

root=Path(__file__).parent/"artifacts"
before=root/"origin-performance-baseline/result"
after=root/"origin-performance-optimized-final/result"
assert {p.name for p in after.iterdir()}=={"CV_Analysis.opju","Raw_Data.xlsx","Tafel_Fitting.xlsx"}
for filename in ("Raw_Data.xlsx","Tafel_Fitting.xlsx"):
    a=pd.ExcelFile(before/filename);b=pd.ExcelFile(after/filename)
    assert a.sheet_names==b.sheet_names
    for name in a.sheet_names:
        x=a.parse(name);y=b.parse(name)
        assert x.shape==y.shape,(filename,name,x.shape,y.shape)
        for column in x:
            xx=pd.to_numeric(x[column],errors="coerce").to_numpy(dtype=float)
            yy=pd.to_numeric(y[column],errors="coerce").to_numpy(dtype=float)
            assert np.allclose(xx,yy,equal_nan=True),(filename,name,column)
            if name!="Audit" and "id" not in str(column).lower():
                assert x[column].fillna("").astype(str).equals(y[column].fillna("").astype(str)),(filename,name,column)
with _OriginSession()._connection() as (op,_):
    snapshots=[]
    for folder in (before,after):
        assert op.open(str((folder/"CV_Analysis.opju").resolve()),readonly=True)
        books=[(b.lname,[(s.rows,s.cols) for s in b]) for b in op.pages("w")]
        graphs=[[(len(layer.plot_list()),layer.axis("x").title,layer.axis("y").title,
                  [p.color for p in layer.plot_list()]) for layer in g] for g in op.pages("g")]
        snapshots.append((books,graphs))
    assert snapshots[0]==snapshots[1]
    next(op.pages("g"))[0].axis("x").title="Editable verification"
    assert op.save(str((root/"origin-performance-optimized-final/edited.opju").resolve()))
(root/"origin-performance-optimized-final/verification.json").write_text(json.dumps(
    dict(excel_numeric_equivalence=True,origin_structure_and_style_equivalence=True,editable=True)),encoding="utf-8")
print("Numeric data, workbook/graph structure, styles, editable save: passed")
