"""Isolate Origin COM and its lifecycle from the main application."""

import json
import sys
from time import perf_counter
from time import sleep
from pathlib import Path

from .backends import _OriginSession


def connected_dispatch(op,request):
    if request["operation"]=="project":
        from .project_export import augment_project
        return augment_project(op,request)
    if request["operation"] in ("template","inspect"):
        from .origin_templates import instantiate
        return instantiate(op,request)
    raise ValueError("会话模式只接受模板与工程操作。")


def session_main(folder):
    folder=Path(folder)
    def write(path,value):
        pending=path.with_suffix(".pending")
        pending.write_text(json.dumps(value),encoding="utf-8");pending.replace(path)
    def checkpoint(stage):
        if (folder/"cancel").exists():raise RuntimeError("导出已取消")
        labels={"workbook_creation":"正在创建工作簿","worksheet_creation":"正在创建工作表","dataframe_write":"正在写入数据",
                "column_write":"正在写入数据","template_graph_creation":"正在加载模板并创建图形",
                "curve_creation":"正在创建曲线","graph_rescale":"正在调整坐标范围",
                "opju_save":"正在保存工程","project_loading":"正在打开工程",
                "figure_export":"正在生成图形预览"}
        write(folder/"progress.json",{"stage":labels.get(stage,stage)})
    try:
        with _OriginSession()._connection() as (op,status):
            write(folder/"ready.json",status)
            while not (folder/"stop").exists():
                requests=list(folder.glob("*.request"))
                if not requests:sleep(.05);continue
                path=requests[0]
                try:
                    request=json.loads(path.read_text(encoding="utf-8"))
                    from .origin_timing import measure_calls
                    start=perf_counter()
                    with measure_calls(checkpoint) as timings:result=connected_dispatch(op,request)
                    result={**status,**result,"timings":timings,"worker_total_seconds":perf_counter()-start}
                except Exception as error:
                    result={"error":str(error)}
                    # Release only this worker's project before the caller
                    # removes temporary files or retries another request.
                    try:op.new()
                    except Exception as cleanup_error:result['cleanup_error']=str(cleanup_error)
                path.unlink();write(path.with_suffix(".response"),result)
    except Exception as error:
        write(folder/"ready.json",{"error":str(error)})
        return 1
    return 0


def dispatch(request):
    if request.get("profile"):
        from .origin_timing import measure_calls
        start=perf_counter()
        with measure_calls() as timings:
            result=dispatch({k:v for k,v in request.items() if k!="profile"})
        return {**result,"timings":timings,"worker_total_seconds":perf_counter()-start}
    session = _OriginSession()
    if request["operation"] == "project":
        from .project_export import augment_project
        with session._connection() as (op, status):
            return {**status, **augment_project(op, request)}
    if request["operation"] in ("template", "inspect"):
        from .origin_templates import instantiate
        with session._connection() as (op, status):
            return {**status, **instantiate(op, request)}
    if request["operation"] == "diagnose":
        return session.diagnose()
    if request["operation"] == "export":
        return session.export(request)
    raise ValueError("Unknown Origin worker operation")


def main() -> int:
    if sys.argv[1:2]==["--session"]:return session_main(sys.argv[2])
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        result = dispatch(json.load(sys.stdin))
    except Exception as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
