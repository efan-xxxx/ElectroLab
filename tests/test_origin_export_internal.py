import json
import numpy as np
import pandas as pd
from electrolab.cv_data import CVSession,CVMapping
from electrolab.cv_analysis import tafel
from electrolab.cv_export import export_cv_advanced


def test_internal_mode_preserves_records_without_compatibility_files(tmp_path):
    e=np.r_[np.linspace(0,1,101),np.linspace(1,0,101)[1:]]
    source=tmp_path/"synthetic.csv"
    pd.DataFrame(dict(E=e,I=np.exp(e))).to_csv(source,index=False)
    session=CVSession();c=session.add(source,CVMapping(0,1),"Synthetic",.1)[0]
    analyses=[dict(operation="apparent-tafel",**tafel(c,1,.2,.8,peak_name="Ox"))]
    normal=export_cv_advanced(session,[c.id],analyses,tmp_path/"advanced")
    internal=export_cv_advanced(session,[c.id],analyses,tmp_path/"internal",_internal=True)
    assert (normal/"cv-data.xlsx").exists() and list(normal.glob("*.csv"))
    assert not list(internal.glob("*.xlsx")) and not list(internal.glob("*.csv"))
    assert not list(internal.glob("*.txt"))
    a=json.loads((normal/"cv-session.json").read_text(encoding="utf-8"))
    b=json.loads((internal/"cv-session.json").read_text(encoding="utf-8"))
    a.pop("created_at");b.pop("created_at")
    assert a==b
