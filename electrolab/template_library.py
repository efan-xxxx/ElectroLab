from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
from pathlib import Path
import sqlite3
from uuid import uuid4

from .userdata import data_dir

CATEGORIES = ("XRD", "XPS", "Raman", "倍率性能", "长循环", "CV", "GCD", "EIS", "GITT", "组图")


@dataclass(frozen=True)
class Template:
    id: str
    name: str
    category: str
    source: str
    digest: str
    favorite: int


class TemplateLibrary:
    def __init__(self, root=None):
        self.root = Path(root or data_dir() / "templates")
        self.root.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS templates(
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
                    source TEXT NOT NULL, digest TEXT NOT NULL, favorite INTEGER DEFAULT 0,
                    contents BLOB NOT NULL, preview BLOB);
                CREATE TABLE IF NOT EXISTS defaults(module TEXT PRIMARY KEY,
                    id TEXT REFERENCES templates(id) ON DELETE CASCADE);
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.root / "library.sqlite3")
        try:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db
        finally:
            db.close()

    def import_file(self, path, category="XRD"):
        path = Path(path).resolve(strict=True)
        if path.suffix.lower() not in (".otp", ".otpu", ".opju"):
            raise ValueError("请选择 OTP、OTPU 或 OPJU 模板。")
        contents = path.read_bytes()
        if not contents:
            raise ValueError("模板为空。")
        key = uuid4().hex
        with self.connection() as db:
            db.execute("INSERT INTO templates(id,name,category,source,digest,contents) VALUES(?,?,?,?,?,?)",
                       (key, path.stem, category, str(path), hashlib.sha256(contents).hexdigest(), contents))
        return key

    def list(self):
        with self.connection() as db:
            return [Template(*row) for row in db.execute(
                "SELECT id,name,category,source,digest,favorite FROM templates ORDER BY favorite DESC,name")]

    def edit(self, key, name, category, favorite):
        if not name.strip() or not category.strip():
            raise ValueError("请输入模板名和分类。")
        with self.connection() as db:
            db.execute("UPDATE templates SET name=?, category=?, favorite=? WHERE id=?",
                       (name.strip(), category.strip(), int(favorite), key))

    def delete(self, key):
        with self.connection() as db:
            db.execute("DELETE FROM templates WHERE id=?", (key,))

    def set_default(self, module, key):
        with self.connection() as db:
            db.execute("INSERT OR REPLACE INTO defaults VALUES(?,?)", (module, key))

    def default(self, module):
        with self.connection() as db:
            row = db.execute("SELECT id FROM defaults WHERE module=?", (module,)).fetchone()
            return row[0] if row else None

    def thumbnail(self, key, image=None):
        with self.connection() as db:
            if image is not None:
                db.execute("UPDATE templates SET preview=? WHERE id=?", (image, key))
            row = db.execute("SELECT preview FROM templates WHERE id=?", (key,)).fetchone()
            return row[0] if row else None

    def instance(self, key, folder):
        with self.connection() as db:
            row = db.execute("SELECT source,contents,digest,name FROM templates WHERE id=?", (key,)).fetchone()
        if not row:
            raise ValueError("所选模板已移除。")
        source, contents, digest, name = row
        path = folder / ("template" + Path(source).suffix.lower())
        if hashlib.sha256(contents).hexdigest() != digest:
            raise ValueError("模板内容校验失败。")
        path.write_bytes(contents)
        return path, dict(id=key, name=name, source=source, sha256=digest)
