"""Cooperative checkpoints; never interrupt a running COM call."""
from threading import Event


class ExportCancelled(RuntimeError):
    pass


class ExportControl:
    def __init__(self, progress=None):
        self.cancelled=Event()
        self.progress=progress or (lambda stage:None)

    def checkpoint(self,stage):
        if self.cancelled.is_set():raise ExportCancelled("导出已取消；未发布正式结果。")
        self.progress(stage)
