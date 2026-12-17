"""User-scoped battery column mappings, independent of Origin graph templates."""
import json
import sqlite3
from pathlib import Path
from contextlib import closing
from .userdata import data_dir


def read_figure_settings(path):
    """Read only the settings sheets; never load old measurements for a new batch."""
    from openpyxl import load_workbook
    path=Path(path)
    book=load_workbook(path,read_only=True,data_only=True)
    try:
        if 'Workflow' in book.sheetnames:
            return json.loads(book['Workflow']['A2'].value)
        if 'Metadata' not in book.sheetnames:
            raise ValueError('请选择电池工作站导出的 Raw_Data.xlsx。')
        record=json.loads(book['Metadata']['A2'].value)
        plot=record['plot']
        analysis=next((step for step in reversed(record['history']) if step.get('operation')=='battery-analysis'),{})
        kind=analysis.get('kind')
        if kind not in ('Rate','Cycling'):
            raise ValueError('旧结果缺少任务类型，无法恢复绘图设置。')
        options={k:plot[k] for k in ('capacity','plot_mode','dual_axis','inset','reference','initial_stage') if k in plot}
        options['initial']=options.pop('initial_stage',1)
        options['templates']=plot['template']
        options['rescale']=plot.get('rescale') if plot.get('rescale') is not None else plot['template']=='line'
        for source,target in [('activation_end','activation'),('end','end'),('last_n','last_n'),('recovery_stage','recovery'),
                              ('rate_relative_tolerance','rate_tolerance'),('rate_absolute_tolerance','rate_absolute')]:
            if analysis.get(source) is not None:options[target]=analysis[source]
        return dict(schema=1,task=int(kind=='Rate'),options=options)
    finally:
        book.close()


class BatteryPresets:
    def __init__(self, root=None):
        self.path = (root or data_dir()) / "battery-import.sqlite3"

    def names(self):
        if not self.path.exists():
            return []
        with closing(sqlite3.connect(self.path)) as db:
            return [row[0] for row in db.execute("SELECT name FROM presets ORDER BY name")]

    def save(self, name, settings):
        name = name.strip()
        if not name:
            raise ValueError("请输入模板名称。")
        payload = json.dumps(settings, ensure_ascii=False, allow_nan=False)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS presets(name TEXT PRIMARY KEY, settings TEXT NOT NULL)")
            try:
                db.execute("INSERT INTO presets VALUES (?, ?)", (name, payload))
            except sqlite3.IntegrityError as error:
                raise ValueError("该模板名称已存在，请使用新名称。") from error

    def read(self, name):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT settings FROM presets WHERE name=?", (name,)).fetchone()
        if row is None:
            raise ValueError("找不到选定的模板。")
        return json.loads(row[0])

    def remove(self, name):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM presets WHERE name=?", (name,))

class BatteryWorkflows(BatteryPresets):
    """User workflows and internal per-task/schema memories share one atomic store."""
    def __init__(self, root=None):
        self.path = (root or data_dir()) / "battery-workflows.sqlite3"

    def put(self, name, settings):
        if not name.strip():
            raise ValueError("请输入预设名称。")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(settings, ensure_ascii=False, allow_nan=False)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS presets(name TEXT PRIMARY KEY, settings TEXT NOT NULL)")
            db.execute("INSERT OR REPLACE INTO presets VALUES (?,?)", (name, payload))

    def optional(self, name):
        if name in self.names():
            return self.read(name)

    @staticmethod
    def mapping_key(raw):
        import hashlib
        columns = sorted(str(c) for c in raw.frame.columns)
        payload = json.dumps([raw.source.importer,raw.metadata.get('layer'),columns],ensure_ascii=False)
        return "@mapping:" + hashlib.sha256(payload.encode()).hexdigest()
