from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import __version__
from .backends import OriginBackend
from .model import Curve


@dataclass(frozen=True)
class Binding:
    curve: Curve
    layer: int = 1
    slot: int = 1
    sheet: str = "Sample"
    y_error: tuple[float, ...] | None = None


def inspect_template(library, key):
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        template, _ = library.instance(key, folder)
        result = OriginBackend().render_template(dict(operation="inspect", template=str(template),
                                                     directory=str(folder)))
        library.thumbnail(key, (folder / "preview.png").read_bytes())
        return result


def batch_templates(library, key, targets, files, destination, **options):
    from .workflow import load_xrd
    destination = Path(destination)
    if destination.exists():
        raise FileExistsError(destination)
    with TemporaryDirectory(dir=destination.parent) as temp:
        stage = Path(temp) / "batch"
        stage.mkdir()
        for i, path in enumerate(files, 1):
            bindings = [Binding(load_xrd(Path(path), b.curve.mapping, header=b.curve.source.header, start_line=b.curve.source.start_line),
                                b.layer, b.slot, b.sheet) for b in targets]
            render_template(library, key, bindings, stage / f"{i:03d}-{Path(path).stem}", **options)
        stage.rename(destination)
    return destination


def render_template(library, key, bindings, destination, *, graph=1, formats=("png",),
                    width=1800, dpi=300, mock=False, rescale=False, colors=None,plot_book=None,layer_axis_labels=None,
                    omit_y_errors=False,require_columns=False,stage_labels=None):
    """Layer, curve and graph numbers are one-based. Column mappings remain zero-based."""
    destination = Path(destination).resolve()
    bindings = tuple(bindings)
    formats = tuple(dict.fromkeys(("png", *formats)))
    if not bindings or graph < 1 or not 320 <= width <= 10000 or dpi not in (300, 600, 1200):
        raise ValueError("请检查曲线、图页和导出尺寸。")
    if not set(formats) <= {"png", "tif", "pdf", "svg"}:
        raise ValueError("导出格式无效。")
    targets = [(b.layer, b.slot) for b in bindings]
    if len(set(targets)) != len(targets) or any(min(t) < 1 for t in targets):
        raise ValueError("每条曲线须映射到不同的有效图层和曲线序号。")
    if destination.exists():
        raise FileExistsError(f"输出目录已存在：{destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        folder = Path(temp)
        if key in ("builtin-cv","builtin-battery"):
            template, metadata = Path("line"), {"id":key,"name":"Origin built-in line"}
        elif key=="builtin-column":
            template, metadata = Path("column"), {"id":key,"name":"Origin built-in column"}
        else:
            template, metadata = library.instance(key, folder)
        stage = folder / "result"
        stage.mkdir()
        record = dict(template=metadata, graph=graph, formats=formats, width=width, dpi=dpi, rescale=rescale, colors=colors or {},omit_y_errors=omit_y_errors,
                      software_version=__version__, created_at=datetime.now(timezone.utc).isoformat(),
                      backend="mock" if mock else "origin", bindings=[])
        arrays = []
        for b in bindings:
            c = b.curve
            if b.y_error is not None:
                import math
                if len(b.y_error)!=len(c.y) or any(math.isinf(v) or v<0 for v in b.y_error):
                    raise ValueError('Y 误差须与曲线等长且非负，缺少标准差时保留 NaN。')
            item = dict(layer=b.layer, slot=b.slot, sheet=b.sheet, mapping=asdict(c.mapping),
                        column_index_base=0, sample=asdict(c.sample), history=[asdict(h) for h in c.history],
                        source={**asdict(c.source), "path": str(c.source.path)}, points=len(c.x))
            record["bindings"].append(item)
            arrays.append({**item, "x": c.x, "y": c.y})
            if b.y_error is not None:
                arrays[-1]['y_error']=b.y_error
                record['bindings'][-1]['y_error']=b.y_error
            if colors and c.sample.identifier in colors:
                from .model import PlotStyle
                PlotStyle(color=colors[c.sample.identifier])
                arrays[-1]["color"] = colors[c.sample.identifier]
        request = dict(operation="template", template=str(template), directory=str(stage),
                       plot_book=plot_book,
                       layer_axis_labels=layer_axis_labels,
                       omit_y_errors=omit_y_errors, require_columns=require_columns, stage_labels=stage_labels or [],
                       graph=graph, bindings=arrays, formats=formats, width=width, dpi=dpi, rescale=rescale)
        if key == "builtin-cv":
            request["axis_labels"] = ["Potential (V)", f"Current ({bindings[0].curve.mapping.y_unit})"]
        elif key=='builtin-battery':
            request['axis_labels']=['Cycle number',f'Capacity ({bindings[0].curve.mapping.y_unit})']
        if mock:
            (stage / "mock-plot.json").write_text(json.dumps(arrays, ensure_ascii=False), encoding="utf-8")
        else:
            record["origin"] = OriginBackend().render_template(request)
        (stage / "run.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        stage.rename(destination)
    return destination
