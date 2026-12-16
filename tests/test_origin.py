import json
import os
from pathlib import Path
import struct
import subprocess
import sys

import pytest

from electrolab.backends import OriginBackend
from electrolab.model import ColumnMapping, PlotStyle
from electrolab.workflow import export_xrd, load_xrd

pytestmark = [
    pytest.mark.origin,
    pytest.mark.skipif(os.getenv("ELECTROLAB_TEST_ORIGIN") != "1",
                       reason="set ELECTROLAB_TEST_ORIGIN=1 to start real Origin"),
]


def test_origin_export_and_reopen(tmp_path):
    backend = OriginBackend()
    assert backend.diagnose()["origin_version"] > 0
    source = Path(__file__).parent / "fixtures" / "synthetic_xrd.csv"
    curve = load_xrd(source, ColumnMapping(0, 1, "deg", "counts"))
    output = export_xrd(curve, PlotStyle(export_width=800), tmp_path / "中文结果", backend)
    png = (output / "xrd.png").read_bytes()
    assert png.startswith(b"\x89PNG\r\n\x1a\n")
    assert struct.unpack(">I", png[16:20])[0] == 800
    inspection = """
import json
import sys
from electrolab.backends import _OriginSession

with _OriginSession()._connection() as (op, _):
    assert op.open(sys.argv[1], readonly=True)
    sheet = next(book[0] for book in op.pages("w") if book.lname == "XRD Data")
    graph = op.find_graph()
    layer = graph[0]
    result = [sheet.to_list(0), sheet.to_list(1), len(layer.plot_list()),
              layer.axis("x").title, layer.axis("y").title]
print(json.dumps(result))
"""
    result = subprocess.run([sys.executable, "-c", inspection, str(output / "xrd.opju")],
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=60, check=False)
    assert result.returncode == 0, result.stderr
    x, y, plots, x_title, y_title = json.loads(result.stdout)
    assert x[:len(curve.x)] == list(curve.x)
    assert y[:len(curve.y)] == list(curve.y)
    assert plots == 1
    assert (x_title, y_title) == ("2θ (deg)", "Intensity (counts)")

