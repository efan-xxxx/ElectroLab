from pathlib import Path


def _plot_groups(layer):
    """Origin Y error bars are native secondary plots (documented PID 231)."""
    main=[];errors={}
    for index,plot in enumerate(layer.plot_list(),1):
        if layer.get_int(f'plot{index}.pid')==231:
            if not main:raise ValueError('模板误差棒没有对应的主曲线。')
            errors.setdefault(len(main)-1,[]).append((plot,index-1))
        else:main.append(plot)
    return main,errors


def instantiate(op, request):
    template = Path(request["template"])
    directory = Path(request["directory"])
    if template.suffix.lower() == ".opju":
        if not op.open(str(template)):
            raise RuntimeError("Origin 无法打开工程模板副本。")
        pages = list(op.pages("g"))
    else:
        op.new()
        pages = [op.new_graph(template=str(template))]
    if request["operation"] == "inspect":
        if not pages or not all(pages):
            raise ValueError("模板没有可用图页。")
        layout = []
        for number, graph in enumerate(pages, 1):
            counts = [str(len(_plot_groups(layer)[0])) for layer in graph]
            layout.append(f"图页 {number} · {graph.name} · {len(counts)} 层 · 各层已有曲线 {', '.join(counts)}")
        if not pages[0].save_fig(str(directory / "preview.png"), width=640):
            raise RuntimeError("Origin 未返回模板预览。")
        return {"layout": "\n".join(layout)}
    index = request["graph"] - 1
    if not 0 <= index < len(pages) or not pages[index]:
        raise ValueError(f"模板共有 {len(pages)} 张图页，请检查图页序号。")
    page = pages[index]
    if request.get('plot_book'):
        experiment=request['bindings'][0]['sample'].get('experiment','CV')
        page.name=f'{experiment}Overlay'
        page.lname=f'{experiment}_Overlay'
    layers = list(page)
    if request.get('omit_y_errors'):
        for layer in layers:
            for index,plot in reversed(list(enumerate(layer.plot_list(),1))):
                if layer.get_int(f'plot{index}.pid')==231:plot.remove()
    grouped=[_plot_groups(layer) for layer in layers]
    plots = [group[0] for group in grouped]
    targets = {(b["layer"], b["slot"]) for b in request["bindings"]}
    existing = {(i, j) for i, group in enumerate(plots, 1) for j in range(1, len(group) + 1)}
    if existing - targets:
        raise ValueError(f"所选图页仍有未映射的模板曲线（层、曲线）：{sorted(existing-targets)}")
    sheets = {}
    book=op.new_book('w',lname=request['plot_book']) if request.get('plot_book') else None
    actual = []
    for b in sorted(request["bindings"], key=lambda b: (b["layer"], b["slot"])):
        layer_index, slot = b["layer"] - 1, b["slot"] - 1
        if not 0 <= layer_index < len(layers):
            raise ValueError(f"图页包含 {len(layers)} 层。")
        if b["sheet"] not in sheets:
            if book is not None:
                sheet=book[0] if not sheets else book.add_sheet()
                sheet.lname=b['sheet']
                import re
                sheet.name=re.sub('[^A-Za-z0-9]','',b['sheet'])[:20] or 'Sample'
            else:sheet=op.new_sheet("w", lname=b["sheet"])
            sheets[b["sheet"]] = [sheet, 0]
        sheet, col = sheets[b["sheet"]]
        has_error=b.get('y_error') is not None
        sheet.cols = max(sheet.cols, col + (3 if has_error else 2))
        for offset, axis in enumerate(("x", "y")):
            x_name = "Potential" if b["sample"].get("experiment") == "CV" else "2θ"
            if b['sample'].get('experiment') in ('Cycling','Rate'):x_name='Cycle number'
            if b['sample'].get('experiment')=='GCD':x_name='Capacity'
            if b['mapping']['x_unit']=='stage':x_name='Rate stage number'
            sheet.from_list(col + offset, b[axis], lname=x_name if offset == 0 else b["sample"]["name"],
                            units=b["mapping"][axis + "_unit"], axis=axis.upper())
        if has_error:
            sheet.from_list(col+2,b['y_error'],lname='Sample SD (ddof=1)',units=b['mapping']['y_unit'],axis='E')
        sheets[b["sheet"]][1] += 3 if has_error else 2
        group = plots[layer_index]
        if 0 <= slot < len(group):
            errors=grouped[layer_index][1].get(slot,[])
            if errors and not has_error:raise ValueError('模板含误差棒，请提供对应的标准差数据。')
            group[slot].change_data(sheet, x=col, y=col+1)
            if has_error:
                if len(errors)>1:raise ValueError('当前仅支持一组对称 Y 标准差误差棒。')
                if errors:
                    old,error_index=errors[0]
                    theme=old.obj.GetTheme()
                    old.remove()
                    error=layers[layer_index].add_plot(sheet,coly=col+1,colx=col,colyerr=col+2,type=231)
                    if not error:raise RuntimeError('无法重新绑定模板误差棒。')
                    error.obj.PutTheme(theme)
                    error.obj.SetIndex(error_index)
                elif not layers[layer_index].add_plot(sheet,coly=col+1,colx=col,colyerr=col+2,type=231):
                    raise RuntimeError('无法向模板主曲线添加原生误差棒。')
        elif slot == len(group):
            group.append(layers[layer_index].add_plot(sheet, coly=col+1, colx=col, type="?",colyerr=col+2 if has_error else -1))
            if not group[-1]:
                raise RuntimeError("模板无法接收 XY 数据。")
        else:
            raise ValueError("新增曲线请从现有曲线之后连续编号。")
        if request.get("require_columns") and layers[layer_index].get_int(f"plot{slot+1}.pid") != 203:
            raise ValueError("阶段柱状图需要 Origin 柱状图模板，请选择内置图或原生 Column 模板。")
        if b.get("color"):
            group[slot].color = b["color"]
        actual.append(dict(layer=b["layer"], slot=b["slot"], sheet=sheet.lt_range(),
                           x_column=col+1, y_column=col+2,y_error_column=col+3 if has_error else None))
    if template == Path("column") and request.get("require_columns"):
        if len(plots[0]) > 1:
            layers[0].group()
        page.lt_exec("legend -r;")
    if request["rescale"]:
        for index in sorted({b["layer"] - 1 for b in request["bindings"]}):
            layers[index].rescale()
    if request.get("axis_labels"):
        layers[0].axis("x").title, layers[0].axis("y").title = request["axis_labels"]
        page.lt_exec("legend -r;")
    for number,titles in (request.get('layer_axis_labels') or {}).items():
        layer=layers[int(number)-1]
        layer.axis('x').title=titles[0];layer.axis('y').title=titles[1]
    for spec in request.get("stage_labels", []):
        label = layers[0].add_label(spec["text"])
        if label is None:
            raise RuntimeError("Origin 无法创建倍率标注。")
        label.set_int("attach",2)
        label.set_float("x",spec["x"])
        label.set_float("y",spec["y"])
    page.activate()
    if not op.save(str(directory / "xrd.opju")):
        raise RuntimeError("Origin 保存模板实例失败。")
    for fmt in request["formats"]:
        path = directory / f"xrd.{fmt}"
        if fmt in ("png", "tif"):
            # Origin evaluates the path from a string variable, never as script text.
            op.set_lt_str("elOutput$", str(directory))
            page.lt_exec(f'expGraph -sw type:={fmt} filename:="xrd" path:=elOutput$ '
                         f'tr1.unit:=2 tr1.width:={int(request["width"])} '
                         f'tr2.{fmt}.dotsperinch:={int(request["dpi"])};')
        else:
            page.save_fig(str(path), replace=False)
        if not path.is_file() or path.stat().st_size == 0:
            raise RuntimeError(f"Origin 未生成 {fmt.upper()}。")
    result=dict(page=page.name, layers=len(layers), bindings=actual)
    op.new()
    return result
