"""Add reproducible data and analysis to an existing editable Origin project."""
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from . import __version__
from .backends import OriginBackend
from .text_import import TextImporter


def table_payload(name, frame, role="data"):
    frame = frame.astype(object).where(frame.notna(), "")
    rows = [[value.isoformat() if isinstance(value, (date, datetime)) else value
             for value in row] for row in frame.values.tolist()]
    return dict(name=name, columns=list(map(str, frame.columns)), rows=rows,role=role)


def export_project(bundle, destination, mode="full", tables=(), *, grouped=False):
    bundle, destination = Path(bundle).resolve(), Path(destination).resolve()
    if mode not in ("plot", "data", "full"):
        raise ValueError("工程模式须为 plot、data 或 full。")
    projects = list(bundle.glob("*.opju"))
    if len(projects) != 1:
        raise ValueError("请选择包含一个真实 OPJU 的绘图结果。")
    if destination.exists():
        raise FileExistsError(destination)
    record = json.loads((bundle / "run.json").read_text(encoding="utf-8"))
    if (bundle / "cv-session.json").exists():
        record["cv_session"] = json.loads((bundle / "cv-session.json").read_text(encoding="utf-8"))
    sheets = list(tables)
    if mode != "plot" and not sheets:
        sources = [record.get("source")] + [b.get("source") for b in record.get("bindings", [])]
        seen = set()
        for source in filter(None, sources):
            read_key = (source["path"], source.get("start_line", 1), source["header"], source["delimiter"])
            if read_key in seen:
                continue
            seen.add(read_key)
            path = Path(source["path"])
            if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
                raise ValueError(f"原始文件已改变，无法导出匹配的原始表。{path}")
            raw = TextImporter().read(path, header=source["header"], delimiter=source["delimiter"],
                                      start_line=source.get("start_line", 1))
            sheets.append(table_payload(f"Raw {path.name}", raw.frame))
        if (bundle / "curve.csv").exists():
            import pandas as pd
            sheets.append(table_payload("Processed Data", pd.read_csv(bundle / "curve.csv")))
    manifest = dict(software_version=__version__, exported_at=datetime.now(timezone.utc).isoformat(),
                    mode=mode, source_run=record)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp) / "export"
        shutil.copytree(bundle, stage)
        result = OriginBackend()._run(dict(operation="project", project=str(stage / projects[0].name),
                                           mode=mode, tables=sheets, manifest=manifest,grouped=grouped))
        manifest["origin"] = result
        (stage / "project-export.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        stage.rename(destination)
    return destination


def augment_project(op, request):
    try:
        return _augment_project(op,request)
    except Exception:
        # Release our project's file handle before temporary publication cleanup.
        # The worker owns this isolated Origin session, never a user's project.
        op.new()
        raise


def _augment_project(op, request):
    import pandas as pd
    path = Path(request["project"])
    if not op.open(str(path)):
        raise RuntimeError("无法打开已有 Origin 绘图工程。")
    if request["mode"] != "plot":
        books={(b.lname or b.name):b for b in op.pages('w')} if request.get('grouped') else {}
        for item in request["tables"]:
            if item.get("role") == "analysis" and request["mode"] != "full":
                continue
            if request.get('grouped'):
                import re
                from .origin_tables import table_book
                name=table_book(item)
                if name not in books:
                    books[name]=op.new_book('w',lname=name)
                    sheet=books[name][0]
                else:sheet=books[name].add_sheet()
                sheet.lname=item['name']
                sheet.name=re.sub('[^A-Za-z0-9]','',item['name'])[:20] or 'Data'
            else:sheet = op.new_sheet("w", lname=item["name"])
            sheet.from_df(pd.DataFrame(item["rows"], columns=item["columns"]))
            if item.get("plot") and request["mode"] == "full":
                graph = op.new_graph(lname=item["name"], template="line")
                layer = graph[0]
                layer.add_plot(sheet, coly=1, colx=0, type="s")
                layer.add_plot(sheet, coly=2, colx=0, type="l")
                layer.axis("x").title = item.get("x_label","x")
                layer.axis("y").title = item.get("y_label","y")
                layer.rescale()
                if not graph.save_fig(str(path.parent / (item["export_name"] + ".png")), width=1800):
                    raise RuntimeError("分析图导出失败。")
    if request["mode"] == "full":
        if request.get('grouped') and 'Metadata' in books:
            sheet=books['Metadata'].add_sheet('Run_Record')
        else:sheet = op.new_sheet("w", lname="Analysis Results")
        # Full structured records remain available even when there are no fitted results.
        sheet.from_list(0, ["Software", "Mode", "Run record"], lname="Parameter")
        sheet.from_list(1, [__version__, "full", json.dumps(request["manifest"], ensure_ascii=False)], lname="Value")
        notes=op.new_notes("ElectroLab Run Record")
        notes.text=json.dumps(request["manifest"], ensure_ascii=False, indent=2)
        notes.show=False
        op.pe.cd(op.pe.root_folder().path)
        op.pe.move(notes.name,op.pe.mkdir("05_Metadata",True))
    layout={}
    if request.get("organize"):
        from .origin_project_layout import organize
        layout=organize(op)
    if not op.save(str(path)) or path.stat().st_size == 0:
        raise RuntimeError("完整 Origin 工程保存失败。")
    result={"worksheets": len(list(op.pages("w"))), "graphs": len(list(op.pages("g")))}
    result.update(layout)
    op.new()
    return result
