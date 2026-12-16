"""User-scoped battery column mappings, independent of Origin graph templates."""
import json
import sqlite3
from contextlib import closing
from .userdata import data_dir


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
