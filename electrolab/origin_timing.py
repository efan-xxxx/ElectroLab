"""Inclusive wall timings of actual originpro calls, without replacing their behavior."""
from contextlib import contextmanager
from functools import wraps
from time import perf_counter


@contextmanager
def measure_calls(checkpoint=None):
    from originpro.worksheet import WSheet,WBook
    from originpro.graph import GPage,GLayer
    import originpro as op
    timings={};originals=[]
    def install(owner,name,stage):
        original=getattr(owner,name)
        @wraps(original)
        def measured(*args,**kwargs):
            if checkpoint:checkpoint(stage)
            start=perf_counter()
            try:return original(*args,**kwargs)
            finally:
                entry=timings.setdefault(stage,dict(seconds=0.,calls=0))
                entry["seconds"]+=perf_counter()-start;entry["calls"]+=1
        originals.append((owner,name,original));setattr(owner,name,measured)
    try:
        for owner,name,stage in ((op,"new_book","workbook_creation"),(WBook,"add_sheet","worksheet_creation"),
                (op,"new_sheet","worksheet_creation"),(op,"new_graph","template_graph_creation"),
                (op,"open","project_loading"),(op,"save","opju_save"),
                (WSheet,"from_df","dataframe_write"),(WSheet,"from_list","column_write"),
                (GLayer,"add_plot","curve_creation"),(GLayer,"rescale","graph_rescale"),
                (GPage,"save_fig","figure_export")):
            install(owner,name,stage)
        yield timings
    finally:
        for owner,name,original in reversed(originals):setattr(owner,name,original)
