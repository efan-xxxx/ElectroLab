"""Battery three-file publication over the shared template/project pipeline."""
from pathlib import Path
from tempfile import TemporaryDirectory
from dataclasses import asdict
import json
import pandas as pd
from .model import Curve,Sample,ColumnMapping,ProcessingStep
from .template_workflow import Binding,render_template
from .project_export import table_payload,export_project
from .backends import OriginBackend
from .cv_export import origin_task


def _publish_graph(bundle, root, tables, output):
    complete=export_project(bundle,root/'complete','full',tables,grouped=True)
    OriginBackend()._run(dict(operation='project',project=str(complete/'xrd.opju'),mode='plot',
                              tables=[],manifest={},organize=True))
    (complete/'xrd.opju').rename(output)


@origin_task
def export_battery(datasets,frames,results,destination,*,kind='Cycling',template='line',library=None,
                   capacity='discharge',control=None,dual_axis=False,inset=False,rescale=None,
                   plot_mode='capacity',reference=1,initial_stage=1,workflow=None):
    if kind not in ('Cycling','Rate'):raise ValueError('电池任务类型无效。')
    destination=Path(destination).resolve()
    if destination.exists():raise FileExistsError(destination)
    if not datasets or len(datasets)!=len(frames):raise ValueError('请选择数据。')
    if results is None:raise ValueError('请先计算结果。')
    from .battery_plot import battery_plot_plan
    plan=battery_plot_plan(frames,results,mode=plot_mode,capacity=capacity,reference=reference,initial_stage=initial_stage,inset=inset)
    if plot_mode not in ('capacity','rate_labels') and (dual_axis or inset):raise ValueError('统计/保持率图请关闭双轴及活化 Inset。')
    if (dual_axis or inset) and template=='line':raise ValueError('双轴/Inset 请明确选择包含对应原生图层的 Origin 模板。')
    # The decorator owns the live control; it never enters serialized Origin payloads.
    control=getattr(OriginBackend._task,'control',None)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        root=Path(tmp);stage=root/'published';stage.mkdir()
        bindings=[];tables=[];slots={}
        records=[];raw_sources={}
        for index,(data,frame) in enumerate(zip(datasets,frames),1):
            visible=frame.loc[~frame.get('excluded',pd.Series(False,index=frame.index))]
            for (sample,cell),part in (visible.groupby(['sample','cell'],sort=False) if plot_mode in ('capacity','rate_labels') else []):
                activation=part.loc[part.phase=='activation'] if 'phase' in part else part.iloc[:0]
                main=part.loc[part.phase!='activation'] if inset and 'phase' in part else part
                if main.empty:raise ValueError('正式循环主图数据为空。')
                curve=Curve(Sample(data.identifier,f'{sample} · {cell}',kind),data.raw.source,
                    ColumnMapping(0,1,'cycle',str(part.capacity_unit.iloc[0])),
                    tuple(map(float,main.cycle)),tuple(map(float,main[capacity])),
                    (ProcessingStep('battery-cycle-statistics'),))
                slots[1]=slots.get(1,0)+1;bindings.append(Binding(curve,1,slots[1],f'{kind}_{index}'))
                if dual_axis:
                    if 'efficiency' not in main:raise ValueError('缺少已确认口径的库仑效率。')
                    ce=Curve(Sample(data.identifier+'-ce',f'{sample} · {cell} · CE',kind),data.raw.source,
                        ColumnMapping(0,1,'cycle','%'),tuple(map(float,main.cycle)),tuple(map(float,main.efficiency)),curve.history)
                    slots[2]=slots.get(2,0)+1;bindings.append(Binding(ce,2,slots[2],f'CE_{index}'))
                if inset:
                    if activation.empty:raise ValueError('Inset 没有活化阶段数据，请先设置活化边界。')
                    layer=3 if dual_axis else 2
                    small=Curve(Sample(data.identifier+'-activation',f'{sample} · activation',kind),data.raw.source,
                        curve.mapping,tuple(map(float,activation.cycle)),tuple(map(float,activation[capacity])),curve.history)
                    slots[layer]=slots.get(layer,0)+1;bindings.append(Binding(small,layer,slots[layer],f'Activation_{index}'))
            raw_key=data.raw.source
            if raw_key not in raw_sources:
                raw_sources[raw_key]=data.raw
                tables.append(table_payload(f'Raw Battery {len(raw_sources)}',data.raw.frame))
            tables.append(table_payload(f'Battery Processed {index}',frame))
            records.append(dict(dataset_id=data.identifier,sample=data.sample,cell=data.cell,source=str(data.raw.source.path),
                sha256=data.raw.source.sha256,start_line=data.raw.source.start_line,mapping=asdict(data.mapping),history=data.history,
                plot=dict(dual_axis=dual_axis,inset=inset,capacity=capacity,template=template,rescale=rescale,
                          plot_mode=plot_mode,reference=reference,initial_stage=initial_stage)))
        if plot_mode not in ('capacity','rate_labels'):
            for i,(_,part) in enumerate(plan.table.groupby(['sample','cell'],sort=False),1):
                name=part.series.iloc[0]
                data=next((d for d in datasets if 'dataset_id' in part and d.identifier==part.dataset_id.iloc[0]),datasets[0])
                curve=Curve(Sample('battery-stat-'+str(i),str(name),kind),data.raw.source,
                    ColumnMapping(0,1,plan.x_unit,plan.y_unit),tuple(map(float,part.x)),tuple(map(float,part.y)),
                    (ProcessingStep('battery-plot-statistics',(('mode',plot_mode),('sd','ddof=1'))),))
                bindings.append(Binding(curve,1,i,f'Statistics_{i}'))
        tables.append(table_payload('Battery Plot Statistics',plan.table,'analysis'))
        if not bindings:raise ValueError('没有未排除的曲线。')
        origin_results=results.copy()
        for column in origin_results:
            origin_results[column]=origin_results[column].map(lambda v:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list,tuple)) else v)
        if not origin_results.empty:tables.append(table_payload(f'{kind} Results',origin_results,'analysis'))
        tables.append(table_payload('Metadata Battery',pd.DataFrame(dict(
            dataset_id=[d.identifier for d in datasets],record=[json.dumps(r,ensure_ascii=False) for r in records]))))
        from .template_library import TemplateLibrary
        library=library or TemplateLibrary()
        # A registered library key or builtin line graph, with no unconditional custom-style overrides.
        key=template
        if template=='line':
            key='builtin-column' if plot_mode=='stage_bar' else 'builtin-battery'
        labels={'1':[plan.x_label,plan.y_label]}
        if dual_axis:labels['2']=['Cycle number','Coulombic efficiency (%)']
        if inset:labels['3' if dual_axis else '2']=['Cycle number',f'Capacity ({bindings[0].curve.mapping.y_unit})']
        bundle=render_template(library,key,bindings,root/'graph',plot_book='Battery_Plot_Data',
                               rescale=(template=='line') if rescale is None else rescale,layer_axis_labels=labels,
                               stage_labels=plan.labels,omit_y_errors=True,require_columns=plot_mode=='stage_bar')
        _publish_graph(bundle,root,tables,stage/f'{kind}_Analysis.opju')
        if control:control.checkpoint('正在保存原始电池数据 Excel')
        with pd.ExcelWriter(stage/'Raw_Data.xlsx',engine='openpyxl') as writer:
            if workflow is not None:
                pd.DataFrame({'settings':[json.dumps(workflow,ensure_ascii=False)]}).to_excel(writer,sheet_name='Workflow',index=False)
            for i,raw in enumerate(raw_sources.values(),1):raw.frame.to_excel(writer,sheet_name=f'Raw_{i}',index=False)
            plan.table.to_excel(writer,sheet_name='Plot_Data',index=False)
            for i,frame in enumerate(frames,1):frame.to_excel(writer,sheet_name=f'Cycles_{i}',index=False)
            pd.DataFrame(dict(record=[json.dumps(r,ensure_ascii=False) for r in records])).to_excel(writer,sheet_name='Metadata',index=False)
        if not results.empty:
            if control:control.checkpoint('正在保存电池分析结果 Excel')
            with pd.ExcelWriter(stage/f'{kind}_Results.xlsx',engine='openpyxl') as writer:
                results.to_excel(writer,sheet_name='Summary',index=False)
                plan.table.to_excel(writer,sheet_name='Plot_Data',index=False)
                if plan.labels:
                    pd.DataFrame(plan.labels).to_excel(writer,sheet_name='Stage_Labels',index=False)
                for i,frame in enumerate(frames,1):frame.to_excel(writer,sheet_name=f'Cycles_{i}',index=False)
        if control:control.checkpoint('正在发布电池分析结果')
        stage.rename(destination)
    return destination
