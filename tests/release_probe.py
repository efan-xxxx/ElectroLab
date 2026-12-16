"""Exercise the bundled Qt widgets and workflows with synthetic input."""
import hashlib
import json
from pathlib import Path
import traceback
from time import monotonic, sleep
import shutil
import os


def verify(root: Path, origin: bool, unavailable: bool):
    os.environ['ELECTROLAB_DISABLE_LAYOUT_PERSISTENCE']='1'
    from PySide6.QtWidgets import QApplication
    from electrolab.gui import Workbench
    from electrolab.backends import MockBackend, OriginBackend, OriginError
    from electrolab.workflow import export_xrd
    from electrolab.template_library import TemplateLibrary

    root.mkdir(exist_ok=False)
    report = {}
    try:
        app = QApplication([])
        window = Workbench()
        window.show()
        app.processEvents()
        window.library = TemplateLibrary(root / "fixture-library")
        window.reload_templates()
        app.setStyle("Fusion")
        window.grab().save(str(root / "workstation.png"))
        assert window.isVisible()
        from electrolab.cv_ui import CVWindow
        from electrolab.cv_data import CVMapping
        from electrolab.cv_analysis import extract_peak,PeakSpec,b_value
        from electrolab.cv_export import export_cv_advanced as export_cv
        import numpy as np
        import pandas as pd
        from battery_release_probe import verify_battery
        from workspace_release_probe import verify_workspace_state
        report['workspace_layout']=verify_workspace_state(app,root)
        report['battery']=verify_battery(app,root,origin)
        cv=CVWindow()
        records=[]
        for speed in (.1,.2,.4):
            e=np.r_[np.linspace(-1,1,101),np.linspace(1,-1,101)[1:]]
            current=np.r_[np.exp(-((e[:101]-.3)/.15)**2),
                           -np.exp(-((e[101:]+.3)/.15)**2)]*np.sqrt(speed*.001)
            records.extend((float(x),float(y),speed,1) for x,y in zip(e,current))
        synthetic=root/"synthetic-CV.csv"
        pd.DataFrame(records,columns=["E","I","Rate","Cycle"]).to_csv(synthetic,index=False)
        from electrolab.cv_import_dialog import CVImportDialog
        synthetic.write_bytes(b"instrument preamble\n" + synthetic.read_bytes())
        mapping=CVImportDialog(synthetic)
        mapping.start_line.setValue(2)
        mapping.columns["Scan Rate"].setCurrentIndex(3)
        cycles=cv.session.add_table(mapping.table,**mapping.parameters())
        assert cycles[0].source_rows[0]==3
        mapping.close()
        report["cv_start_line"]=2
        cv.rebuild_tree([c.id for c in cycles])
        peaks=[extract_peak(c,PeakSpec("Ox",1,.1,.5)) for c in cycles]
        fit=b_value(peaks)
        assert abs(fit["b"]-.5)<1e-8
        cv.show()
        app.processEvents()
        cv.grab().save(str(root/"cv-workstation.png"))
        export_cv(cv.session,[c.id for c in cycles],[dict(operation="b-value",**fit)],root/"CV Tables")
        report["cv_data_and_b"]="passed"
        if origin:
            export_cv(cv.session,[c.id for c in cycles],[dict(operation="b-value",**fit)],
                      root/"CV Origin",origin=True,library=cv.library,template="builtin-cv",width=700)
            report["cv_origin"]="passed"
        cv.close()
        if os.environ.get("ELECTROLAB_CV_TEST_FILE"):
            from electrolab.cv_import_dialog import CVImportDialog
            vendor=Path(os.environ["ELECTROLAB_CV_TEST_FILE"])
            mapping=CVImportDialog(vendor)
            real=CVWindow()
            original_hash=hashlib.sha256(vendor.read_bytes()).hexdigest()
            imported=real.session.add(vendor,**mapping.parameters())
            assert len([c for c in imported if c.complete])==mapping.table.metadata["declared_cycles"]
            assert len({r for c in imported for r in c.source_rows})==len(mapping.table.frame)
            assert imported[0].current_unit=="A/cm2"
            real.rebuild_tree([c.id for c in imported])
            real.show()
            app.processEvents()
            real.grab().save(str(root/"corrtest-actual-import.png"))
            report["corrtest_actual_file"]=dict(points=len({r for c in imported for r in c.source_rows}),
                                               cycles=len([c for c in imported if c.complete]),objects=len(imported),unit=imported[0].current_unit,
                                               rate_V_s=imported[0].rate)
            assert hashlib.sha256(vendor.read_bytes()).hexdigest()==original_hash
            real.close()
            mapping.close()
        if unavailable:
            try:
                OriginBackend().diagnose()
            except OriginError as error:
                report["unavailable"] = str(error)
            else:
                raise AssertionError("Origin diagnosis unexpectedly succeeded")
        for ext, sep in (("csv", ","), ("txt", "\t")):
            source = root / f"合成 样品.{ext}"
            rows = [["counts", "angle", "background"], [2, 20, 5], [9, 25, 4], [3, 30, 7]]
            source.write_text("instrument preamble\n"+"\n".join(sep.join(map(str, row)) for row in rows), encoding="utf-8")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            window.load(source)
            window.start_line.setValue(2)
            window.x.setCurrentIndex(1)
            window.y.setCurrentIndex(0)
            window.color.setText("#aa4433")
            window.width.setValue(2.5)
            window.refresh()
            x, y = window.line.getData()
            assert list(x) == [20, 25, 30] and list(y) == [2, 9, 3]
            assert window.line.opts["pen"].color().name() == "#aa4433"
            window.preview.setXRange(22, 27, padding=0)
            assert window.preview.viewRange()[0] == [22, 27]
            path = export_xrd(window.curve, window.style, root / ext, MockBackend())
            record = json.loads((path / "run.json").read_text(encoding="utf-8"))
            assert record["source"]["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest() == digest
            report[ext] = "passed"
        if origin:
            backend = OriginBackend()
            report["diagnosis"] = backend.diagnose()
            path = export_xrd(window.curve, window.style, root / "Origin 导出", backend)
            assert all((path / name).stat().st_size for name in ("xrd.opju", "xrd.png", "run.json"))
            from electrolab.backends import _OriginSession
            with _OriginSession()._connection() as (op, _):
                assert op.open(str(path / "xrd.opju"), readonly=True)
                sheet = next(book[0] for book in op.pages("w") if book.lname == "XRD Data")
                assert sheet.to_list(0)[:3] == [20, 25, 30]
                assert sheet.to_list(1)[:3] == [2, 9, 3]
                assert len(op.find_graph()[0].plot_list()) == 1
            report["reopen_opju"] = "passed"
            key = window.library.import_file(path / "xrd.opju")
            window.reload_templates(key)
            window.apply_template()
            deadline = monotonic() + 90
            while window.job and monotonic() < deadline:
                app.processEvents()
                sleep(.02)
            assert window.last_result and window.tabs.currentIndex() == 1, window.log.toPlainText()
            shutil.copytree(window.last_result, root / "template-result")
            window.grab().save(str(root / "template-workstation.png"))
            report["desktop_template"] = "passed"
        window.close()
    except Exception:
        report["error"] = traceback.format_exc()
    (root / "verification.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return int("error" in report)
