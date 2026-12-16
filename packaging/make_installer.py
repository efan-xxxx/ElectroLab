"""Build a per-user Windows Installer package with CPython 3.12 on Windows x64."""
from pathlib import Path
import runpy
import shutil
import tempfile
import uuid
import zipfile

import msilib as msi
from msilib import schema, sequence


def guid(key):
    return "{" + str(uuid.uuid5(uuid.NAMESPACE_URL, "urn:electrolab:studio:" + key)).upper() + "}"


def build():
    root = Path(__file__).resolve().parents[1]
    version = runpy.run_path(str(root / "electrolab/__init__.py"))["__version__"]
    release = root / "release"
    stem = f"ElectroLabStudio-{version}-win64"
    archive = release / (stem + ".zip")
    output = release / (stem + ".msi")
    with tempfile.TemporaryDirectory(dir=release) as scratch:
        folder = Path(scratch)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(folder)
        app = folder / "ElectroLabStudio"
        package = folder / output.name
        db = msi.init_database(str(package), schema, "ElectroLab Studio", guid(version),
                               version, "ElectroLab Studio")
        for name in sequence.tables:
            rows = getattr(sequence, name)
            if name.endswith("UISequence"):
                rows = [row for row in rows if row[2] > 0]
            msi.add_data(db, name, rows)
        cabinet = msi.CAB("payload.cab")
        def directory(parent, physical, identifier, target):
            return msi.Directory(db, cabinet, parent, str(physical), identifier, target)
        target = directory(None, folder, "TARGETDIR", "SourceDir")
        local = directory(target, "", "LocalAppDataFolder", ".")
        programs = directory(local, "", "AppPrograms", "Programs")
        install = directory(programs, app, "INSTALLDIR", "ESTUDIO|ElectroLab Studio")
        directory(target, "", "DesktopFolder", ".")
        directory(target, "", "ProgramMenuFolder", ".")
        msi.Feature(db, "Studio", "ElectroLab Studio", "XRD workbench", 1)
        msi.add_data(db, "Property", [("ARPNOMODIFY", "1"), ("UpgradeCode", guid("upgrade"))])
        dirs = {app: install}
        for index, path in enumerate(sorted(app.rglob("*"))):
            parent = dirs[path.parent]
            short_name = parent.make_short(path.name)
            name = f"{short_name}|{path.name}"
            if path.is_dir():
                dirs[path] = directory(parent, path.name, f"D{index}", name)
                continue
            component = f"C{index}"
            file_id = f"F{index}"
            rel = path.relative_to(app).as_posix()
            number, _ = cabinet.append(str(path), path.name, file_id)
            msi.add_data(db, "Component", [(component, guid(rel), parent.logical, 256, None, file_id)])
            msi.add_data(db, "FeatureComponents", [("Studio", component)])
            msi.add_data(db, "File", [(file_id, component, name, path.stat().st_size,
                                       None, None, 512, number)])
            if rel == "ElectroLabStudio.exe":
                for placement in ("DesktopFolder", "ProgramMenuFolder"):
                    msi.add_data(db, "Shortcut", [("Link" + placement, placement,
                        "ELSTUDIO|ElectroLab Studio", component, "[#" + file_id + "]",
                        None, "ElectroLab Studio", None, None, None, 1, "INSTALLDIR")])
        cabinet.commit(db)
        db.Commit()
        del db, dirs, parent, install, local, programs, target
        # Directory instances release the database when their last references are gone.
        import gc
        gc.collect()
        # Create the published file under release/ so it inherits that
        # directory's Windows ACL, rather than the private scratch ACL.
        published = release / (str(uuid.uuid4()) + ".partial")
        try:
            shutil.copyfile(package, published)
            published.replace(output)
        finally:
            published.unlink(missing_ok=True)
    print(output)


if __name__ == "__main__":
    build()
