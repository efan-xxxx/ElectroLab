"""Fixed-seed synthetic rate schedule, measured through the public analysis function."""
import json
from pathlib import Path
from statistics import median
import sys
from time import perf_counter

import numpy as np
import pandas as pd
from electrolab.battery_analysis import rate_stages

if __name__ == "__main__":
    rng = np.random.default_rng(20261210)
    rates = np.repeat([0.1,1.0,0.1], 5000) * rng.uniform(.99,1.01,15000)
    frame = pd.DataFrame(dict(sample="Synthetic", cell="A", cycle=np.arange(1,15001), rate=rates))
    timings = []
    for _ in range(3):
        start = perf_counter()
        result = rate_stages(frame)
        timings.append(perf_counter()-start)
    assert result.start_cycle.tolist() == [1,5001,10001]
    assert result.end_cycle.tolist() == [5000,10000,15000]
    report = dict(seconds=timings, median_seconds=median(timings), stages=result.to_dict("records"))
    (Path(__file__).parent/"artifacts"/sys.argv[1]).write_text(json.dumps(report,indent=2))
    print(report["median_seconds"])
