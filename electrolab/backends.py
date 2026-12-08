from contextlib import contextmanager
from dataclasses import asdict
from importlib.metadata import PackageNotFoundError, version
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import RLock,local
from time import perf_counter
from time import sleep

from .model import Curve, PlotStyle


class OriginError(RuntimeError):
    """Origin automation could not complete the requested action."""


class OriginBackend:
    id = "origin"
    _lock = RLock()
    _task = local()

    @classmethod
    @contextmanager
    def reuse(cls):
        """One tool-owned COM process per export, isolated from all user projects."""
        if sys.platform!="win32":raise OriginError("Origin 自动化需要 Windows。")
        if getattr(cls._task,"folder",None) is not None:
            yield
            return
        with cls._lock, TemporaryDirectory(prefix="electrolab-session-") as temp:
            folder=Path(temp)
            command=([sys.executable,"--origin-session",temp] if getattr(sys,"frozen",False)
                     else [sys.executable,"-m","electrolab.origin_worker","--session",temp])
            with (folder/"worker.log").open("w",encoding="utf-8") as log:
                process=subprocess.Popen(command,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW)
                try:
                    cls._wait_file(folder/"ready.json",process,90)
                    ready=json.loads((folder/"ready.json").read_text(encoding="utf-8"))
                    if "error" in ready:raise OriginError(ready["error"])
                    cls._task.folder=folder;cls._task.process=process;cls._task.sequence=0
                    yield
                finally:
                    cls._task.folder=None
                    (folder/"stop").touch()
                    try:process.wait(timeout=60)
                    except subprocess.TimeoutExpired:
                        process.kill();process.wait()

    @classmethod
    def _wait_file(cls,path,process,timeout):
        deadline=perf_counter()+timeout
        while not path.exists():
            control=getattr(cls._task,"control",None)
            if control:
                if control.cancelled.is_set():(path.parent/"cancel").touch()
                stage=path.parent/"progress.json"
                if stage.exists():
                    try:
                        message=json.loads(stage.read_text(encoding="utf-8"))["stage"]
                        if message!=getattr(cls._task,"last_stage",None):
                            cls._task.last_stage=message;control.progress(message)
                    except (OSError,ValueError,KeyError):pass
            if process.poll() is not None:raise OriginError("Origin 会话工作进程提前退出。")
            if perf_counter()>deadline:raise OriginError("Origin 会话响应超时。")
            sleep(.05)

    def _run(self, request: dict) -> dict:
        folder=getattr(self._task,"folder",None)
        if folder is not None:
            self._task.sequence+=1
            name=str(self._task.sequence)
            pending=folder/(name+".pending")
            pending.write_text(json.dumps(request),encoding="utf-8")
            pending.rename(folder/(name+".request"))
            response=folder/(name+".response")
            self._wait_file(response,self._task.process,600)
            payload=json.loads(response.read_text(encoding="utf-8"))
            control=getattr(self._task,"control",None)
            if control:control.checkpoint("正在整理工程")
            if "error" in payload:raise OriginError(payload["error"])
            return payload
        timeout=600 if request.get("operation") in ("project","template") else 60
        if sys.platform != "win32":
            raise OriginError("Origin 自动化需要 Windows。")
        with self._lock:
            try:
                if getattr(sys, "frozen", False):
                    with TemporaryDirectory(prefix="electrolab-origin-") as temp:
                        job = Path(temp)
                        (job / "request.json").write_text(json.dumps(request), encoding="utf-8")
                        process = subprocess.run([sys.executable, "--origin-worker", str(job)],
                                                 creationflags=subprocess.CREATE_NO_WINDOW, timeout=timeout)
                        response = job / "response.json"
                        if not response.exists():
                            raise OriginError(f"Origin 工作进程退出，代码 {process.returncode}")
                        payload = json.loads(response.read_text(encoding="utf-8"))
                        if process.returncode or "error" in payload:
                            raise OriginError(payload.get("error", "Origin 工作进程失败"))
                        return payload
                result = subprocess.run(
                    [sys.executable, "-m", "electrolab.origin_worker"],
                    input=json.dumps(request), capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=timeout,
                    creationflags=subprocess.CREATE_NO_WINDOW, check=False,
                )
            except subprocess.TimeoutExpired as error:
                raise OriginError(f"Origin 自动化超过 {timeout} 秒。请检查授权及启动对话框。") from error
        if result.returncode:
            detail = result.stderr.strip() or f"退出码 {result.returncode}"
            raise OriginError(f"Origin 自动化失败。{detail}")
        try:
            return json.loads(result.stdout)
        except ValueError as error:
            raise OriginError("Origin 自动化未返回有效结果。") from error

    def diagnose(self) -> dict:
        return self._run({"operation": "diagnose"})

    def render_template(self, request):
        return self._run(request)

    def export(self, data: Curve, style: PlotStyle, directory: Path) -> dict:
        return self._run({
            "operation": "export", "sample": asdict(data.sample),
            "mapping": asdict(data.mapping), "source_hash": data.source.sha256,
            "x": data.x, "y": data.y, "style": asdict(style), "directory": str(directory),
        })


class _OriginSession:
    id = "origin"
    @contextmanager
    def _connection(self):
        if sys.platform != "win32":
            raise OriginError("Origin 自动化需要 Windows。")
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Origin.Application\CLSID"):
                pass
        except FileNotFoundError as error:
            raise OriginError("未找到 Origin COM 注册。请安装或修复 Origin。") from error

        try:
            package_version = version("originpro")
            import originpro as op
        except (PackageNotFoundError, ImportError, OSError) as error:
            raise OriginError(f"无法加载 originpro，请检查自动化依赖。{error}") from error
        if not op.oext:
            raise OriginError("请使用外部 Python 运行，避免修改当前 Origin 项目。")
        try:
            connection_start=perf_counter()
            try:
                origin_version = op.lt_float("@V")
                if not math.isfinite(origin_version) or origin_version <= 0:
                    raise RuntimeError(f"Origin @V = {origin_version}")
            except Exception as error:
                raise OriginError(f"Origin 连接失败，请检查安装、授权及首次启动提示。{error}") from error
            yield op, {"connected": True, "origin_version": origin_version,
                       "originpro_version": package_version,"connection_seconds":perf_counter()-connection_start}
        finally:
            op.exit()

    def diagnose(self) -> dict:
        with self._connection() as (_, status):
            return status

    def export(self, request: dict) -> dict:
        directory = Path(request["directory"])
        project = directory / "xrd.opju"
        image = directory / "xrd.png"
        with self._connection() as (op, status):
            try:
                self._write_graph(op, request, project, image)
            except Exception as error:
                raise OriginError(f"Origin 绘图、保存或导出失败。{error}") from error
        return {**status, "artifacts": [project.name, image.name]}

    @staticmethod
    def _write_graph(op, request: dict, project: Path, image: Path):
        from .model import ColumnMapping

        style = PlotStyle(**request["style"])
        mapping = ColumnMapping(**request["mapping"])
        sample = request["sample"]
        op.new()
        sheet = op.new_sheet("w", lname="XRD Data")
        comments = f"Sample: {sample['identifier']} | Source SHA-256: {request['source_hash']}"
        sheet.from_list(0, request["x"], lname=style.x_label, units=mapping.x_unit,
                        comments=comments, axis="X")
        sheet.from_list(1, request["y"], lname=sample["name"], units=mapping.y_unit,
                        comments=comments, axis="Y")
        graph = op.new_graph(lname="XRD Pattern", template="line")
        layer = graph[0]
        plot = layer.add_plot(sheet, coly=1, colx=0, type="l")
        plot.color = style.color
        plot.set_cmd(f"-w {round(style.line_width * 500)}")
        for axis, label_name, title in zip(("x", "y"), ("xb", "yl"), style.titles(mapping)):
            if layer.label(label_name) is None:
                layer.axis(axis).title = "Axis"
            layer.label(label_name).text = title
        layer.rescale()
        if not op.save(str(project)) or not project.is_file() or not project.stat().st_size:
            raise RuntimeError("未生成有效的 OPJU 文件。")
        if not graph.save_fig(str(image), type="png", width=style.export_width, replace=False):
            raise RuntimeError("Origin 未返回 PNG 导出路径。")
        with image.open("rb") as stream:
            header = stream.read(24)
        if (len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n"
                or struct.unpack(">I", header[16:20])[0] != style.export_width):
            raise RuntimeError("PNG 签名或像素宽度与请求不符。")


class MockBackend:
    id = "mock"

    def export(self, data: Curve, style: PlotStyle, directory: Path) -> dict:
        artifact = directory / "mock-plot.json"
        artifact.write_text(json.dumps({
            "mock": True, "style": asdict(style), "axis_titles": style.titles(data.mapping),
            "sample": asdict(data.sample), "points": list(zip(data.x, data.y)),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"artifacts": [artifact.name], "mock": True}
