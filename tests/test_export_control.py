import os
import pytest
import numpy as np
import pandas as pd
from electrolab.export_control import ExportControl,ExportCancelled
from electrolab.cv_data import CVSession,CVMapping
from electrolab.cv_export import export_cv


def test_pre_cancel_never_starts_export(tmp_path):
    control=ExportControl();control.cancelled.set()
    with pytest.raises(ExportCancelled):export_cv(None,[],[],tmp_path/"result",control=control)
    assert not (tmp_path/"result").exists()


@pytest.mark.origin
@pytest.mark.skipif(os.environ.get("ELECTROLAB_TEST_ORIGIN")!="1",reason="requires Origin")
def test_real_origin_cooperative_cancel(tmp_path):
    e=np.r_[np.linspace(0,1,101),np.linspace(1,0,101)[1:]]
    p=tmp_path/"synthetic.csv";pd.DataFrame(dict(E=e,I=np.exp(e))).to_csv(p,index=False)
    s=CVSession();c=s.add(p,CVMapping(0,1),"Synthetic",.1)[0]
    events=[]
    def progress(stage):
        events.append(stage)
        if stage!="正在连接 Origin":control.cancelled.set()
    control=ExportControl(progress)
    with pytest.raises(ExportCancelled):export_cv(s,[c.id],[],tmp_path/"result",control=control)
    assert len(events)>=2 and not (tmp_path/"result").exists()
    assert {f.name for f in tmp_path.iterdir()}=={"synthetic.csv"}
