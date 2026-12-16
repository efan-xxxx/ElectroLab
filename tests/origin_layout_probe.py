import sys,json
from pathlib import Path
from electrolab.backends import _OriginSession
with _OriginSession()._connection() as (op,status):
    assert op.open(str(Path(sys.argv[1]).resolve()),readonly=True)
    records=[]
    for kind in ('w','g'):
        for page in op.pages(kind):
            location=op.pe.search(page.name)
            assert any(p in location for p in ('01_Raw_Data','02_Processed_Data','03_Analysis','04_Figures','05_Metadata')),location
            records.append(dict(name=page.name,title=page.lname,path=location,visible=page.show,kind=kind))
    assert not any(r['visible'] for r in records if r['kind']=='w')
    assert sum(bool(r['visible']) for r in records if r['kind']=='g')==1
    print(json.dumps(dict(origin=status,pages=records),ensure_ascii=False,indent=2))
