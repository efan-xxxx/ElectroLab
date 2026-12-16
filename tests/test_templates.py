import hashlib
import json
import os
from pathlib import Path
import pytest

from electrolab.model import ColumnMapping
from electrolab.template_library import TemplateLibrary
from electrolab.template_workflow import Binding, render_template, inspect_template, batch_templates
from electrolab.workflow import load_xrd


def test_cli_template_recipe(tmp_path, monkeypatch, capsys):
    from electrolab.cli import main
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    source = tmp_path / "example.otp"
    source.write_bytes(b"mock template")
    assert main(["template-import", str(source)]) == 0
    key = capsys.readouterr().out.strip()
    (tmp_path / "sample.csv").write_text("angle,A,B\n20,2,5\n30,3,8")
    recipe = tmp_path / "recipe.json"
    recipe.write_text(json.dumps({"template":key, "bindings":[
        {"file":"sample.csv","x":1,"y":2,"slot":1},
        {"file":"sample.csv","x":1,"y":3,"slot":2}]}))
    assert main(["template-render", str(recipe), str(tmp_path / "out"), "--mock"]) == 0
    curves = json.loads((tmp_path / "out/mock-plot.json").read_text(encoding="utf-8"))
    assert [c["y"] for c in curves] == [[2,3],[5,8]]


def test_library_restart_and_mock(tmp_path):
    source = tmp_path / "demo.otpu"
    source.write_bytes(b"mock fixture")
    library = TemplateLibrary(tmp_path / "library")
    key = library.import_file(source)
    library.edit(key, "Paper", "Custom", True)
    library.set_default("XRD", key)
    library = TemplateLibrary(library.root)
    assert library.list()[0].name == "Paper" and library.default("XRD") == key
    curve = load_xrd((Path(__file__).parent / "fixtures" / "synthetic_xrd.csv"), ColumnMapping(0, 1))
    with pytest.raises(ValueError):
        render_template(library, key, [Binding(curve)] * 2, tmp_path / "invalid", mock=True)
    out = render_template(library, key, [Binding(curve)], tmp_path / "mock", mock=True)
    assert json.loads((out / "run.json").read_text(encoding="utf-8"))["backend"] == "mock"
    assert source.read_bytes() == b"mock fixture"
    batch = batch_templates(library, key, [Binding(curve)], [(Path(__file__).parent / "fixtures" / "synthetic_xrd.csv")] * 2,
                            tmp_path / "batch", mock=True)
    assert len(list(batch.glob("*/run.json"))) == 2
    library.delete(key)
    assert library.default("XRD") is None


@pytest.mark.origin
@pytest.mark.skipif(os.getenv("ELECTROLAB_TEST_ORIGIN") != "1", reason="requires Origin")
def test_real_templates(tmp_path):
    from electrolab.backends import _OriginSession
    from PIL import Image, ImageChops
    with _OriginSession()._connection() as (op, _):
        vendor = Path(op.path("e"))
    library = TemplateLibrary(tmp_path / "library")
    raw = (Path(__file__).parent / "fixtures" / "synthetic_xrd.csv")
    curve = load_xrd(raw, ColumnMapping(0, 1))
    bindings = [Binding(curve)]
    for name in ("LINE.otpu", "SCATTER.OTP", "DOUBLEY.OTP"):
        source = vendor / name
        before = hashlib.sha256(source.read_bytes()).hexdigest()
        key = library.import_file(source)
        items = bindings if name != "DOUBLEY.OTP" else [*bindings, Binding(curve, 2, 1, "Inset")]
        output = render_template(library, key, items, tmp_path / source.stem,
                                 formats=("png","pdf","svg","tif"), width=900, dpi=600, rescale=True)
        assert hashlib.sha256(source.read_bytes()).hexdigest() == before
        for fmt in ("png","tif"):
            with Image.open(output / f"xrd.{fmt}") as im:
                assert im.width == 900 and abs(im.info["dpi"][0]-600) < 1
        assert (output / "xrd.pdf").read_bytes().startswith(b"%PDF")
        assert b"<svg" in (output / "xrd.svg").read_bytes()[:2000]
    with Image.open(tmp_path/"LINE/xrd.png") as line, Image.open(tmp_path/"SCATTER/xrd.png") as scatter:
        assert line.size != scatter.size or ImageChops.difference(
            line.convert("RGB"), scatter.convert("RGB")).getbbox() is not None
    project = tmp_path / "DOUBLEY/xrd.opju"
    before = hashlib.sha256(project.read_bytes()).hexdigest()
    key = library.import_file(project)
    assert "2 层" in inspect_template(library, key)["layout"]
    assert library.thumbnail(key).startswith(b"\x89PNG")
    second_file = tmp_path / "样品 B.txt"
    second_file.write_text("20 300\n25 1000\n30 490", encoding="utf-8")
    other = load_xrd(second_file, ColumnMapping(0, 1))
    output = render_template(library, key, [Binding(other), Binding(curve, 2, 1, "Zoom")],
                             tmp_path / "项目 模板")
    assert hashlib.sha256(project.read_bytes()).hexdigest() == before
    assert hashlib.sha256(raw.read_bytes()).hexdigest() == curve.source.sha256
    with _OriginSession()._connection() as (op, _):
        assert op.open(str(project), readonly=True)
        def appearance():
            return [(layer.plot_list()[0].color, layer.axis("x").title, layer.axis("y").title)
                    for layer in next(op.pages("g"))]
        before_style = appearance()
        assert op.open(str(output / "xrd.opju"), readonly=True)
        assert appearance() == before_style
        layers = list(next(op.pages("g")))
        assert len(layers) == 2 and all(len(layer.plot_list()) == 1 for layer in layers)
        for layer, expected in zip(layers, (other, curve)):
            plot = layer.plot_list()[0]
            op.lt_exec(f"range elcheck={plot.lt_range()};")
            assert op.lt_float("elcheck[2]") == expected.y[1]
        target = json.loads((output / "run.json").read_text(encoding="utf-8"))["origin"]["bindings"][1]["sheet"]
        sheet = op.find_sheet("w", target)
        assert sheet.to_list(1)[:len(curve.y)] == list(curve.y)


