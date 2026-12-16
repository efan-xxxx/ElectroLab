"""Synthetic multi-stage statistics benchmark through the public Python API."""
import json
import sys
from pathlib import Path
from statistics import median
from time import perf_counter
import numpy as np
import pandas as pd
from electrolab.battery_analysis import rate_statistics

i=np.arange(16000)
frame=pd.DataFrame(dict(sample="Synthetic",cell="A",cycle=i+1,discharge=100+i%17))
stage=np.arange(400)
stages=pd.DataFrame(dict(sample="Synthetic",cell="A",stage=stage+1,rate=np.where(stage%2,1,.1),
                         start_cycle=40*stage+1,end_cycle=40*stage+40))
times=[]
for _ in range(3):
    start=perf_counter()
    result=rate_statistics(frame,stages,last_n=3)
    times.append(perf_counter()-start)
out=dict(median_seconds=median(times),values=result.to_dict("records"))
(Path(__file__).parent/"artifacts"/sys.argv[1]).write_text(json.dumps(out))
print(out["median_seconds"])
