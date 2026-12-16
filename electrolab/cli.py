import argparse
import json
from pathlib import Path
import sys

from .backends import MockBackend, OriginBackend
from .model import ColumnMapping, PlotStyle, Sample
from .workflow import export_xrd, load_xrd


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="electrolab")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("gui", help="open the desktop workbench")
    commands.add_parser("diagnose", help="test local Origin automation")
    commands.add_parser("cv", help="open the CV Analysis Center")
    project = commands.add_parser("project-export")
    project.add_argument("bundle",type=Path)
    project.add_argument("output",type=Path)
    project.add_argument("--mode",choices=["plot","data","full"],default="full")
    add = commands.add_parser("template-import", help="add an Origin template to the library")
    add.add_argument("source", type=Path)
    add.add_argument("--category", default="XRD")
    commands.add_parser("template-list")
    render = commands.add_parser("template-render", help="render a JSON binding recipe")
    render.add_argument("recipe", type=Path)
    render.add_argument("output", type=Path)
    render.add_argument("--mock", action="store_true")
    export = commands.add_parser("export", help="export an XRD result bundle")
    export.add_argument("source", type=Path)
    export.add_argument("output", type=Path, help="new output directory")
    export.add_argument("--x", type=int, required=True, help="1-based X column")
    export.add_argument("--y", type=int, required=True, help="1-based Y column")
    export.add_argument("--start-line", type=int, default=1, help="通用文本首行（含可选表头），从 1 开始")
    export.add_argument("--header", choices=["auto", "yes", "no"], default="auto")
    export.add_argument("--sample")
    export.add_argument("--x-unit", default="deg")
    export.add_argument("--y-unit", default="")
    export.add_argument("--x-label", default="2θ")
    export.add_argument("--y-label", default="Intensity")
    export.add_argument("--color", default="#197D89")
    export.add_argument("--line-width", type=float, default=1.6)
    export.add_argument("--export-width", type=int, default=2400)
    export.add_argument("--backend", choices=["origin", "mock"], default="origin")
    args = parser.parse_args(argv)
    try:
        if args.command == "project-export":
            from .project_export import export_project
            print(export_project(args.bundle,args.output,args.mode))
            return 0
        if args.command == "cv":
            from PySide6.QtWidgets import QApplication
            from .cv_ui import CVWindow
            app=QApplication(sys.argv[:1])
            window=CVWindow()
            window.show()
            return app.exec()
        if args.command.startswith("template-"):
            from dataclasses import asdict
            from .template_library import TemplateLibrary
            from .template_workflow import Binding, render_template
            library = TemplateLibrary()
            if args.command == "template-import":
                print(library.import_file(args.source, args.category))
            elif args.command == "template-list":
                print(json.dumps([asdict(t) for t in library.list()], ensure_ascii=False, indent=2))
            else:
                recipe = json.loads(args.recipe.read_text(encoding="utf-8-sig"))
                items = []
                for b in recipe["bindings"]:
                    source = args.recipe.parent / b["file"]
                    name = b.get("sample", source.stem)
                    mapping = ColumnMapping(b["x"]-1, b["y"]-1, b.get("x_unit","deg"), b.get("y_unit",""))
                    curve = load_xrd(source, mapping, header=b.get("header"), start_line=b.get("start_line", 1), sample=Sample(name,name))
                    items.append(Binding(curve, b.get("layer",1), b.get("slot",1), b.get("sheet",name)))
                print(render_template(library, recipe["template"], items, args.output, mock=args.mock,
                                      **recipe.get("options", {})))
            return 0
        if args.command == "gui":
            from .gui import run
            return run()
        if args.command == "diagnose":
            print(json.dumps(OriginBackend().diagnose()))
            return 0
        mapping = ColumnMapping(args.x - 1, args.y - 1, args.x_unit, args.y_unit)
        style = PlotStyle(args.x_label, args.y_label, args.color,
                          args.line_width, args.export_width)
        sample = Sample(args.sample, args.sample) if args.sample else None
        curve = load_xrd(args.source, mapping, sample=sample,
                         start_line=args.start_line, header={"auto": None, "yes": True, "no": False}[args.header])
        backend = OriginBackend() if args.backend == "origin" else MockBackend()
        print(export_xrd(curve, style, args.output, backend))
    except (OSError, RuntimeError, ValueError, ImportError, KeyError, TypeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0
