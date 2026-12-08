from pathlib import Path
import runpy
from PyInstaller.utils.hooks import copy_metadata, collect_submodules
from PyInstaller.utils.win32.versioninfo import (
    VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct, VarFileInfo, VarStruct
)

root = Path(SPECPATH)
version = runpy.run_path(str(root / "electrolab/__init__.py"))["__version__"]
numbers = tuple(map(int, version.split("."))) + (0,)
info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers, OS=0x40004, fileType=1),
    kids=[StringFileInfo([StringTable("040904B0", [StringStruct(k,v) for k,v in {
        "ProductName":"ElectroLab Studio", "FileDescription":"ElectroLab Studio XRD Workbench",
        "OriginalFilename":"ElectroLabStudio.exe", "FileVersion":version, "ProductVersion":version,
    }.items()])]), VarFileInfo([VarStruct("Translation", [1033,1200])])])
icon = str(root / "electrolab/assets/ElectroLabStudio.ico")
a = Analysis([str(root / "packaging/desktop.py")], pathex=[str(root), str(root / "tests")],
             datas=[(icon, "electrolab/assets")] + copy_metadata("originpro"),
             hiddenimports=collect_submodules("OriginExt") + ["pyqtgraph.graphicsItems.ViewBox.axisCtrlTemplate_generic",
                                                             "openpyxl", "xlrd"],
             excludes=["matplotlib", "PyQt5", "PyQt6", "PySide2", "tkinter"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ElectroLabStudio",
          console=False, icon=icon, version=info, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="ElectroLabStudio", upx=False)
