"""Read-only NDA integrity and original/generated cycle comparison."""
import sys,json,hashlib,time,logging
from pathlib import Path
import numpy as np
import pandas as pd
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root/'artifacts/nda-probe-deps'))
import NewareNDA
path=Path(sys.argv[1])
before=hashlib.sha256(path.read_bytes()).hexdigest()
start=time.perf_counter()
raw=NewareNDA.read(str(path),software_cycle_number=False)
generated=NewareNDA.read(str(path),software_cycle_number=True)
def cycles(series):
    values=series.to_numpy();changes=np.diff(values.astype(float))
    return dict(min=int(series.min()),max=int(series.max()),unique=int(series.nunique()),
                decreases=int((changes<0).sum()),jumps_over_one=int((changes>1).sum()),
                first_labels=list(map(int,series.drop_duplicates().head(12))),
                last_labels=list(map(int,series.drop_duplicates().tail(12))))
report=dict(file=str(path),bytes=path.stat().st_size,rows=len(raw),columns=list(raw),
            original_cycles=cycles(raw.Cycle),generated_charge_first_cycles=cycles(generated.Cycle),
            cycle_rows_differ=int((raw.Cycle!=generated.Cycle).sum()),
            missing=raw.isna().sum().to_dict(),statuses=raw.Status.value_counts().to_dict(),
            index_duplicates=int(raw.Index.duplicated().sum()),
            index_decreases=int((raw.Index.diff()<0).sum()),
            index_gaps=int((raw.Index.diff()>1).sum()),ranges={})
for column in raw.select_dtypes(include='number'):
    values=raw[column].to_numpy(dtype=float)
    report['ranges'][column]=dict(min=float(np.nanmin(values)),max=float(np.nanmax(values)),
                                  nonfinite=int((~np.isfinite(values)).sum()))
timestamps=pd.to_datetime(raw.Timestamp,errors='coerce')
report['timestamps']=dict(first=str(timestamps.min()),last=str(timestamps.max()),
                          invalid=int(timestamps.isna().sum()),decreases=int((timestamps.diff().dt.total_seconds()<0).sum()))
blocks=raw.loc[raw.Status.ne(raw.Status.shift()),['Index','Cycle','Step','Step_Index','Status']]
report['status_blocks']=dict(total=len(blocks),first=blocks.head(12).to_dict('records'),last=blocks.tail(12).to_dict('records'))
report['cycles_with_charge_discharge']={str(cycle):list(group.Status.unique()) for cycle,group in raw.groupby('Cycle')}
try:report['metadata']=NewareNDA.read_metadata(path)
except Exception as error:report['metadata_error']=str(error)
report['seconds']=time.perf_counter()-start
report['source_sha256']=before
report['source_unchanged']=before==hashlib.sha256(path.read_bytes()).hexdigest()
(root/'artifacts/nda-specific-check.json').write_text(json.dumps(report,ensure_ascii=False,indent=2,default=str),encoding='utf-8')
print(json.dumps({k:v for k,v in report.items() if k not in ('cycles_with_charge_discharge','metadata')},ensure_ascii=False,indent=2,default=str))
