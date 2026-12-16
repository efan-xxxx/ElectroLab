"""CV export uses the same Curve and Origin template pipeline as XRD."""
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
import json

import pandas as pd

from .model import ColumnMapping, Curve, ProcessingStep, Sample
from . import __version__
from .project_export import table_payload, export_project
from .template_workflow import Binding, render_template
from .cv_data import object_metadata
from .backends import OriginBackend
from functools import wraps
from contextlib import nullcontext


def origin_task(function):
    @wraps(function)
    def run(*args,**kwargs):
        control=kwargs.pop("control",None)
        OriginBackend._task.control=control
        OriginBackend._task.last_stage=None
        try:
            if control:control.checkpoint("正在连接 Origin")
            return execute(*args,**kwargs)
        finally:OriginBackend._task.control=None
    def execute(*args,**kwargs):
        reuse=kwargs.pop("_reuse_origin",True)
        if not reuse:return function(*args,**kwargs)
        if kwargs.get("origin") is False:return function(*args,**kwargs)
        with OriginBackend.reuse():return function(*args,**kwargs)
    return run


def cycle_frame(cycle):
    return pd.DataFrame(dict(Potential_V=cycle.potential,Current=cycle.current,
                             SourceRow=cycle.source_rows,Sample=cycle.sample,
                             ScanRate_V_s=cycle.rate,Cycle=cycle.number,CurrentUnit=cycle.current_unit,
                             **object_metadata(cycle)))


@origin_task
def export_cv(session, ids, analyses, destination, *, library=None, template="builtin-cv",
              origin=True, filenames=None, **options):
    internal=not options.pop("_compatibility_files",False)
    from .template_library import TemplateLibrary
    if not origin:
        raise ValueError("标准三文件导出需要 Origin；仅数据或调试输出请调用 export_cv_advanced。")
    destination=Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    ids=list(ids)
    if not ids or any(key not in session.cycles or key in session.exclusions for key in ids):
        raise ValueError("请选择有效且未排除的圈。")
    names=filenames or ("CV_Analysis.opju","Raw_Data.xlsx","Tafel_Fitting.xlsx")
    if len(names)!=3 or len(set(names))!=3:
        raise ValueError("需三个不同文件名。")
    for name,suffix in zip(names,(".opju",".xlsx",".xlsx")):
        if Path(name).name!=name or not name.endswith(suffix) or any(c in name for c in '<>:"/\\|?*'):
            raise ValueError("输出文件名或扩展名无效。")
    selected=set(ids)
    options["mode"]="full"
    active=[]
    for item in analyses:
        references={item["cycle_id"]} if "cycle_id" in item else {
            p["cycle_id"] for p in item.get("peaks",[])}
        if references and not references<=selected:
            raise ValueError("分析包含未选中的圈，请重新计算后导出。")
        active.append(item)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        root=Path(temp)
        bundle=export_cv_advanced(session,ids,active,root/"internal",library=library or TemplateLibrary(),
                                  template=template,origin=True,_internal=internal,**options)
        stage=root/"published"
        stage.mkdir()
        (stage/names[0]).write_bytes((bundle/"xrd.opju").read_bytes())
        control=getattr(OriginBackend._task,"control",None)
        if control:control.checkpoint("正在保存原始数据 Excel")
        with pd.ExcelWriter(stage/names[1],engine="openpyxl") as writer:
            for i,raw in enumerate(session.raw.values(),1):
                original=raw.frame.copy()
                row_cycles={}
                row_objects={}
                for c in session.cycles.values():
                    if c.source == raw.source:
                        for row in c.source_rows:
                            row_cycles.setdefault(row,[]).append(str(c.number))
                            row_objects.setdefault(row,[]).append(c.id)
                original["ProjectCycles"]=[",".join(row_cycles.get(row,[])) for row in raw.lines]
                original["ProjectObjectIDs"]=[",".join(row_objects.get(row,[])) for row in raw.lines]
                original.to_excel(writer,sheet_name=f"Raw_{i}",index=False)
            imports=pd.DataFrame([dict(source=record["source"],sha256=record["sha256"],
                mapping=json.dumps(record["mapping"],ensure_ascii=False),sample=record["sample"],
                start_line=record["start_line"],header=record["header"],input_scan_rate=record["rate"]) for record in session.imports if not record.get('removed')])
            imports.to_excel(writer,sheet_name="Import_Metadata",index=False)
            pd.DataFrame([dict(CycleID=c.id,Sample=c.sample,Rate_V_s=c.rate,Cycle=c.number,
                FirstSourceRow=c.source_rows[0],LastSourceRow=c.source_rows[-1],CurrentUnit=c.current_unit,
                Complete=c.complete,Method=c.method,**object_metadata(c)) for c in session.cycles.values()]).to_excel(
                    writer,sheet_name="Cycle_Metadata",index=False)
            pd.DataFrame([dict(ObjectID=c.id,**object_metadata(c),SegmentIndex=n,
                SegmentStartIndex=c.source_indexes[s.start_index],SegmentEndIndex=c.source_indexes[s.end_index],
                SegmentDirection=s.direction,StartPotential=s.start_potential,EndPotential=s.end_potential,
                SegmentComplete=s.complete,InstrumentLabel=s.label)
                for c in session.cycles.values() for n,s in enumerate(c.segments,1)]).to_excel(
                    writer,sheet_name="Segments",index=False)
            history=json.dumps(session.history,ensure_ascii=False)
            pd.DataFrame({"Audit_JSON_Chunks":[history[i:i+30000] for i in range(0,len(history),30000)]}).to_excel(
                writer,sheet_name="Audit",index=False)
        summaries=[];points=[]
        for item in active:
            if "apparent_tafel_mV_dec" not in item:
                continue
            c=session.cycles[item["cycle_id"]]
            summaries.append(dict(Sample=c.sample,Rate_mV_s=c.rate*1000,Cycle=c.number,Peak=item["peak"],
                Branch=item["direction"],PeakType=item.get("peak_type","未确认"),Range_V=str(item["potential_range"]),
                Apparent_Tafel_Slope_mV_dec=item["apparent_tafel_mV_dec"],Intercept=item["intercept"],
                R2=item["r2"],N=item["n"],StdError_V_dec=item["stderr"],StdError_mV_dec=item["stderr"]*1000,
                CI95_mV_dec=str(item["tafel_ci95_mV_dec"]),Baseline=item["baseline_current"],
                CurrentUnit=c.current_unit,CycleID=c.id,BaselineMethod="constant current offset",
                ExcludedIndexes=str(item["excluded_indexes"]),ExcludeReason=item["exclude_reason"],**object_metadata(c)))
            for k,index in enumerate(item["selected_indexes"]):
                points.append(dict(Sample=c.sample,Peak=item["peak"],Rate_V_s=c.rate,Cycle=c.number,
                    CycleID=c.id,SourceRow=c.source_rows[index],Potential_V=c.potential[index],
                    OriginalCurrent=c.current[index],CorrectedCurrent=item["current"][k],
                    CurrentUnit=c.current_unit,Log10AbsCurrent=item["x"][k],Included=True,
                    PredictedPotential_V=item["fitted"][k],Residual_V=item["y"][k]-item["fitted"][k],**object_metadata(c)))
        if control:control.checkpoint("正在保存分析结果 Excel")
        with pd.ExcelWriter(stage/names[2],engine="openpyxl") as writer:
            pd.DataFrame(summaries,columns=list(summaries[0]) if summaries else
                         ["Sample","Cycle","Peak","Apparent_Tafel_Slope_mV_dec","R2","N"]).to_excel(
                             writer,sheet_name="Summary",index=False)
            pd.DataFrame(points,columns=list(points[0]) if points else
                         ["Sample","Peak","Potential_V","OriginalCurrent","CorrectedCurrent",
                          "Log10AbsCurrent","Included","PredictedPotential_V","Residual_V"]).to_excel(
                              writer,sheet_name="Fitting_Data",index=False)
        summary_frame=pd.DataFrame(summaries)
        data_frame=pd.DataFrame(points)
        if summary_frame.empty:
            summary_frame=pd.DataFrame(columns=["Sample","Cycle","Peak","Apparent_Tafel_Slope_mV_dec"])
        if data_frame.empty:
            data_frame=pd.DataFrame(columns=["Potential_V","OriginalCurrent","Log10AbsCurrent","Residual_V"])
        OriginBackend()._run(dict(operation="project",project=str(stage/names[0]),mode="data",
            organize=True,grouped=True,
            tables=([table_payload("Tafel Summary",summary_frame),
                    table_payload("Tafel Fitting Data",data_frame)] if summaries or points else []),manifest={}))
        if control:control.checkpoint("正在发布正式结果")
        stage.rename(destination)
    return destination


def export_cv_advanced(session, ids, analyses, destination, *, library=None, template=None,
              origin=False, mode="full", formats=("png","tif"), width=1800, dpi=300, colors=None, _internal=False,rescale=None):
    destination=Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    ids=list(ids)
    if not ids or any(i not in session.cycles for i in ids):
        raise ValueError("请选择有效圈数。")
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        root=Path(temp)
        stage=root/"result"
        stage.mkdir()
        tables=[]
        tables.append(table_payload("CV Object Metadata",pd.DataFrame([
            dict(ObjectID=session.cycles[key].id,**object_metadata(session.cycles[key])) for key in ids])))
        for index,(digest,raw) in enumerate(session.raw.items(),1):
            if not _internal:raw.frame.to_csv(stage/f"raw-{index}.csv",index=False)
            tables.append(table_payload(f"Raw CV {index}",raw.frame))
        processed=[]
        for index,key in enumerate(ids,1):
            cycle=session.cycles[key]
            frame=cycle_frame(cycle)
            if not _internal:frame.to_csv(stage/f"cycle-{index}.csv",index=False)
            if not _internal:frame.to_csv(stage/f"cycle-{index}.txt",index=False,sep="\t")
            if not _internal:tables.append(table_payload(f"Processed {cycle.sample} C{cycle.number} {cycle.rate:g}",frame))
            processed.append((f"Cycle{index}",frame))
        with (nullcontext(None) if _internal else pd.ExcelWriter(stage/"cv-data.xlsx",engine="openpyxl")) as writer:
            for index,raw in enumerate(session.raw.values(),1):
                if writer is not None:raw.frame.to_excel(writer,sheet_name=f"Raw{index}",index=False)
            for name,frame in processed:
                if writer is not None:frame.to_excel(writer,sheet_name=name,index=False)
            for index,item in enumerate(analyses,1):
                if item.get("operation") == "peak-table":
                    peaks=pd.DataFrame(item["peaks"])
                    for name in peaks.columns:
                        if peaks[name].map(lambda v:isinstance(v,(dict,list))).any():
                            peaks[name]=peaks[name].map(lambda v:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v)
                    if not _internal:peaks.to_csv(stage/"peaks.csv",index=False)
                    if writer is not None:peaks.to_excel(writer,sheet_name="Peaks",index=False)
                    tables.append(table_payload("Peak Table",peaks,"analysis"))
                summary = {k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in item.items()}
                result=pd.DataFrame(list(summary.items()),columns=["Parameter","Value"])
                if writer is not None:result.to_excel(writer,sheet_name=f"Analysis{index}",index=False)
                if not _internal:result.to_csv(stage/f"analysis-{index}.csv",index=False)
                tables.append(table_payload(f"Analysis {index}",result,"analysis"))
                if "x" in item and "fitted" in item:
                    points=pd.DataFrame(dict(x=item["x"],y=item["y"],fitted=item["fitted"]))
                    if "selected_indexes" in item:
                        points["CyclePointIndex"]=item["selected_indexes"]
                    if not _internal:points.to_csv(stage/f"fit-points-{index}.csv",index=False)
                    fit_table=table_payload(f"Fit Points {index}",points,"analysis")
                    fit_table.update(plot=True,export_name=f"fit-{index}",
                                     analysis_book={'apparent-tafel':'Tafel_Fitting','b-value':'B_Value_Fitting','diffusion':'Diffusion_Fitting'}.get(item.get('operation'),'Fitting_Data'),
                                     x_label=item.get("x_label","x"),y_label=item.get("y_label","y"))
                    tables.append(fit_table)
                if "potential" in item and "current" in item:
                    mean=pd.DataFrame(dict(Potential_V=item["potential"],Current=item["current"],
                                           Mean=item["current"]))
                    if not _internal:mean.to_csv(stage/f"average-{index}.csv",index=False)
                    if writer is not None:mean.to_excel(writer,sheet_name=f"Average{index}",index=False)
                    mean_table=table_payload(f"Average CV {index}",mean)
                    mean_table.update(plot=True,export_name=f"average-{index}",x_label="Potential (V)",
                                      y_label=f"Mean current ({item['current_unit']})")
                    tables.append(mean_table)
        manifest=dict(operation="cv-export",software_version=__version__,
                      created_at=datetime.now(timezone.utc).isoformat(),imports=session.imports,
                      cycles=[{**asdict(session.cycles[key]),
                               "source":{**asdict(session.cycles[key].source),
                                         "path":str(session.cycles[key].source.path)}} for key in ids],selected_ids=ids,
                      exclusions=session.exclusions,history=session.history,analyses=analyses,
                      current_units={key:session.cycles[key].current_unit for key in ids})
        (stage/"cv-session.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
        if origin:
            if library is None or not template:
                raise ValueError("Origin 导出需要明确选择模板。")
            bindings=[]
            for slot,key in enumerate(ids,1):
                c=session.cycles[key]
                curve=Curve(Sample(c.id,f"{c.sample} {c.rate*1000:g} mV/s {c.object_name}","CV"),c.source,
                            ColumnMapping(0,1,"V",c.current_unit),c.potential,c.current,
                            (ProcessingStep(c.method),))
                bindings.append(Binding(curve,1,slot,f"CV {c.sample}"))
            overrides={key:colors[session.cycles[key].sample] for key in ids
                       if colors and session.cycles[key].sample in colors}
            bundle=render_template(library,template,bindings,root/"graph",formats=formats,width=width,dpi=dpi,
                                   rescale=(template=='builtin-cv') if rescale is None else rescale,
                                   colors=overrides,plot_book='Selected_Cycles' if _internal else None)
            (bundle/"cv-session.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
            complete=export_project(bundle,root/"complete",mode,tables,grouped=_internal)
            for path in complete.iterdir():
                if path.is_file():
                    (stage/path.name).write_bytes(path.read_bytes())
        else:
            (stage/"run.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
        stage.rename(destination)
    return destination

