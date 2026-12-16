"""Native UI screenshots; explicitly synthetic cells with known means and SD."""
from pathlib import Path
import os
os.environ['ELECTROLAB_DISABLE_LAYOUT_PERSISTENCE']='1'
import pandas as pd
from PySide6 import QtWidgets as W
from electrolab.battery_ui import BatteryWindow
from electrolab.battery_data import BatteryData,BatteryMapping,read_battery_tables

root=Path(__file__).parent/'artifacts';root.mkdir(exist_ok=True)
app=W.QApplication.instance() or W.QApplication([])
w=BatteryWindow();w.resize(1600,1000)
for cell,values in [('Cell 1',[100,100,100,50,50,50,90,90,90]),('Cell 2',[120,120,120,60,60,60,108,108,108])]:
    source=root/f'synthetic-statistics-{cell}.csv'
    pd.DataFrame(dict(Cycle=range(1,10),Q=values,Rate=[.1]*3+[1]*3+[.1]*3)).to_csv(source,index=False)
    raw=next(iter(read_battery_tables(source).values()))
    data=BatteryData(raw,BatteryMapping('Cycle',discharge='Q',rate='Rate'),'SYNTHETIC VALIDATION',cell)
    w.add(data,data.cycles(),dict(mode='summary',aggregation=None,ce_ratio=None))
w.plot_mode.setCurrentIndex(w.plot_mode.findData('replicate'));w.calculate()
assert w.plot_plan.table.y.iloc[0]==110
w.bottom.setCurrentWidget(w.plot_table);w.show();app.processEvents()
w.grab().save(str(root/'battery-replicate-workspace.png'))
w.mode.setCurrentIndex(1);w.plot_mode.setCurrentIndex(w.plot_mode.findData('stage_retention'));w.calculate()
assert w.plot_plan.table.y.tolist()==[100,50,90]*2
app.processEvents();w.grab().save(str(root/'battery-stage-retention-workspace.png'));w.close()
print('Synthetic replicate and stage retention native workspaces passed')
