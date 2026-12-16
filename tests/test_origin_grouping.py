import os
import pytest
import numpy as np
import pandas as pd
from electrolab.cv_data import CVSession,CVMapping
from electrolab.cv_export import export_cv
from electrolab.cv_analysis import tafel
from electrolab.backends import _OriginSession,OriginBackend


@pytest.mark.origin
@pytest.mark.skipif(os.environ.get('ELECTROLAB_TEST_ORIGIN')!='1',reason='requires Origin')
def test_grouped_books_and_repeated_organization(tmp_path):
    session=CVSession();selected=[];fits=[]
    for name in ('A','B'):
        e=np.r_[np.linspace(0,1,101),np.linspace(1,0,101)[1:]]
        p=tmp_path/f'{name}.csv';pd.DataFrame(dict(E=e,I=np.exp(e))).to_csv(p,index=False)
        c=session.add(p,CVMapping(0,1),name,.1)[0];selected.append(c.id)
        fits.append(dict(operation='apparent-tafel',**tafel(c,1,.2,.8,peak_name='Ox')))
    result=export_cv(session,selected,fits,tmp_path/'result',width=600)
    project=result/'CV_Analysis.opju'
    request=dict(operation='project',project=str(project),mode='plot',tables=[],manifest={},organize=True)
    first=OriginBackend()._run(request);second=OriginBackend()._run(request)
    assert first['folders']==second['folders']
    with _OriginSession()._connection() as (op,_):
        assert op.open(str(project),readonly=True)
        books={(b.lname or b.name):b for b in op.pages('w')}
        assert set(books)=={'Raw_CV','Selected_Cycles','Metadata','Summary','Tafel_Fitting'}
        # Identical instrument content is stored once; both sample mappings remain separate.
        assert len(books['Raw_CV'])==len(session.raw)==1 and len(books['Selected_Cycles'])==2
        assert not any(b.show for b in books.values())
        graphs=list(op.pages('g'));assert len(graphs)==3 and sum(bool(g.show) for g in graphs)==1
        main=next(g for g in graphs if g.show)
        assert main[0].axis('x').title=='Potential (V)'
        for graph in graphs:
            assert '04_Figures' in op.pe.search(graph.name)
        assert len(graphs[0][0].plot_list())==2
        for sheet in books['Selected_Cycles']:
            assert np.allclose(sheet.to_list(0),e)
        sheets={s.lname:s for s in books['Tafel_Fitting']}
        assert {'Tafel Summary','Tafel Fitting Data'}<=set(sheets)
        assert len(sheets['Tafel Summary'].to_df())==2
        graphs[0][0].axis('x').title='Editable grouped project'
        assert op.save(str(tmp_path/'edited.opju'))


@pytest.mark.origin
@pytest.mark.skipif(os.environ.get('ELECTROLAB_TEST_ORIGIN')!='1',reason='requires Origin')
def test_no_unperformed_analysis_books(tmp_path):
    p=tmp_path/'simple.csv';p.write_text('E,I\n0,1\n.5,2\n1,3\n.5,2\n0,1')
    session=CVSession();c=session.add(p,CVMapping(0,1),'Synthetic',.1)[0]
    result=export_cv(session,[c.id],[],tmp_path/'result',width=600)
    with _OriginSession()._connection() as (op,_):
        assert op.open(str(result/'CV_Analysis.opju'),readonly=True)
        assert {(b.lname or b.name) for b in op.pages('w')}=={'Raw_CV','Selected_Cycles','Metadata'}
        assert len(list(op.pages('g')))==1
