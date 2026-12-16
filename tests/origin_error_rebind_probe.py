"""Inspect real originpro error-bar binding against a disposable project copy."""
from pathlib import Path
from electrolab.backends import _OriginSession

roots=sorted((Path(__file__).parent/'artifacts').glob('pytest-*/test_origin_editable_errorbars0/edited.opju'),key=lambda p:p.stat().st_mtime)
source=roots[-1]
with _OriginSession()._connection() as (op,_):
    for designation in ('theme-replace',):
        op.open(str(source),readonly=True)
        graph=next(op.pages('g'));sheet=op.new_sheet('w',lname='Rebinding probe')
        sheet.from_list(0,[1,2],axis='X');sheet.from_list(1,[120,130],axis='Y');sheet.from_list(2,[28,30],axis='E')
        plots=graph[0].plot_list()
        theme=plots[1].obj.GetTheme()
        print('THEME',type(theme),flush=True)
        plots[0].change_data(sheet,x=0,y=1)
        plots[1].remove()
        new=graph[0].add_plot(sheet,coly=1,colx=0,colyerr=2,type=231)
        result=new.obj.PutTheme(theme)
        plots=graph[0].plot_list();name=plots[1].obj.GetDatasetName()
        print(designation,result,name,op.lt_float(name+'[1]'),flush=True)
        del graph,sheet,plots
        op.new()
