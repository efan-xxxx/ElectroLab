"""Actual native CV export dialog and cooperative cancellation, with synthetic data."""
import os,sys,json,time
from pathlib import Path
os.environ['QT_QPA_PLATFORM']='windows'
from PySide6 import QtWidgets as W,QtCore as C
from electrolab.cv_ui import CVWindow
from electrolab.cv_data import CVMapping
root=Path(__file__).resolve().parent/'artifacts/progress-ui'
root.mkdir(exist_ok=True)
os.environ['LOCALAPPDATA']=str(root/'userdata')
source=root/'synthetic.csv'
source.write_text('E,I\n0,1\n0.2,2\n0.4,3\n0.6,4\n0.8,5\n1,6\n0.8,5\n0.6,4\n0.4,3\n0.2,2\n0,1',encoding='utf-8')
app=W.QApplication([]);w=CVWindow()
cs=w.session.add(source,CVMapping(0,1),'Synthetic',.1)
w.rebuild_tree([c.id for c in cs]);w.show()
original_exec=W.QDialog.exec;original_folder=W.QFileDialog.getExistingDirectory
W.QDialog.exec=lambda self:1
W.QFileDialog.getExistingDirectory=lambda *args,**kwargs:str(root)
events=[];captured=False
def stage(text):
    global captured
    events.append(text)
    if text!='正在连接 Origin' and not captured:
        captured=True
        w.export_progress.grab().save(str(root/'actual-progress.png'))
        for button in w.export_progress.findChildren(W.QPushButton):
            if button.text()=='取消':button.click();break
w.export_stage.connect(stage)
try:w.export_selection()
finally:W.QDialog.exec=original_exec;W.QFileDialog.getExistingDirectory=original_folder
deadline=time.monotonic()+150
while w.job and time.monotonic()<deadline:
    app.processEvents();time.sleep(.02)
assert not w.job,'export did not finish'
assert captured and w.export_control.cancelled.is_set()
assert not list(root.glob('CV-*')),'cancelled export published files'
(root/'verification.json').write_text(json.dumps(dict(events=events,cancelled=True,published=False),ensure_ascii=False,indent=2),encoding='utf-8')
w.close();print('Native progress and cancel: passed')
