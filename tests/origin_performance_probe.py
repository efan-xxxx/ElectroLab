"""Real, unchanged CV content benchmark. Outputs belong only under tests/artifacts."""
import json
import sys
from pathlib import Path
from time import perf_counter
from electrolab.backends import OriginBackend
from electrolab.cv_data import CVSession,CVMapping
from electrolab.cv_analysis import tafel
from electrolab.cv_export import export_cv


def main():
    root=Path(__file__).resolve().parent
    output=root/("artifacts/origin-performance-optimized" if "--optimized" in sys.argv else "artifacts/origin-performance-baseline")
    output=output.with_name(output.name+"-final") if "--final" in sys.argv else output
    output.mkdir(exist_ok=True)
    source=root/"fixtures/corrtest_real_cv.txt"
    start=perf_counter();session=CVSession()
    objects=session.add(source,CVMapping(0,1,cycle=3,current_unit="A/cm2"),"NVPF",.1)
    import_seconds=perf_counter()-start
    selected=[next(c for c in objects if c.complete and c.number==2),objects[-1]]
    start=perf_counter()
    results=[dict(operation="apparent-tafel",**tafel(c,d,3.5,3.6,peak_name=name))
             for c,d,name in zip(selected,(1,-1),("Ox","Red"))]
    analysis_seconds=perf_counter()-start
    original=OriginBackend._run
    calls=[]
    def profiled(self,request):
        start=perf_counter();result=original(self,{**request,"profile":True})
        calls.append(dict(operation=request["operation"],elapsed=perf_counter()-start,
                          connection=result.get("connection_seconds"),timings=result.get("timings"),
                          worker_total=result.get("worker_total_seconds")))
        return result
    OriginBackend._run=profiled
    try:
        start=perf_counter()
        optimized="--optimized" in sys.argv
        destination=export_cv(session,[c.id for c in selected],results,output/"result",width=600,
                              _reuse_origin=optimized,_compatibility_files="--final" not in sys.argv)
        report=dict(import_seconds=import_seconds,analysis_seconds=analysis_seconds,
                    export_seconds=perf_counter()-start,calls=calls,
                    point_counts=[len(c.potential) for c in selected],
                    source_sha256=selected[0].source.sha256,template="builtin-cv",
                    files={p.name:p.stat().st_size for p in destination.iterdir()},
                    note="Tool-owned Origin only; connection reused when optimized. OS cache and other user processes uncontrolled. Timings are inclusive, not additive.")
        (output/"timings.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
        print(json.dumps(report,indent=2))
    finally:OriginBackend._run=original


if __name__=="__main__":main()
