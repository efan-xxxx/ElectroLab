"""Measure normal CV import through the window using the authorized CorrTest fixture."""
import hashlib
import json
import os
from pathlib import Path
import sys
from time import perf_counter
from unittest.mock import patch

import numpy as np
from PySide6 import QtCore, QtWidgets
from electrolab.cv_ui import CVImportDialog, CVWindow

if __name__ == "__main__":
    os.environ["ELECTROLAB_DISABLE_LAYOUT_PERSISTENCE"] = "1"
    tests = Path(__file__).parent
    app = QtWidgets.QApplication([])
    window = CVWindow()
    beats = []
    timer = QtCore.QTimer()
    timer.timeout.connect(lambda: beats.append(perf_counter()))
    timer.start(25)
    start = perf_counter()
    with patch.object(CVImportDialog, "exec", return_value=True):
        window.load_files([tests/"fixtures/corrtest_real_cv.txt"])
    end = perf_counter()
    cycles = list(window.session.cycles.values())
    assert len(cycles) == 5
    digest = hashlib.sha256()
    for c in cycles:
        for vector in (c.source_rows, c.potential, c.current):
            digest.update(np.asarray(vector).tobytes())
    times = [start, *beats, end]
    report = dict(seconds=end-start, event_ticks=len(beats),
                  max_event_gap=max(b-a for a,b in zip(times,times[1:])),
                  count=sum(len(c.current) for c in cycles),
                  types=[c.object_type for c in cycles], digest=digest.hexdigest())
    (tests/"artifacts"/sys.argv[1]).write_text(json.dumps(report,indent=2))
    print(report)
    window.close()
