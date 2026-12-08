"""Project Explorer organization through documented originpro.pe APIs."""
import re


def organize(op):
    root=op.pe.root_folder().path
    op.pe.cd(root)
    paths={name:op.pe.mkdir(name,True) for name in
           ("01_Raw_Data","02_Processed_Data","03_Analysis","04_Figures","05_Metadata")}
    books=list(op.pages("w"));graphs=list(op.pages("g"))
    graphs.sort(key=lambda g:0 if g.name.endswith('Overlay') or g.lname.endswith('_Overlay') else 1)
    for index,book in enumerate(books,1):
        title=book.lname or book.name
        if not book.lname and book.name.startswith(('Book','Data')) and all(s.to_df().dropna(how='all').empty for s in book):
            book.destroy()
            continue
        if title.startswith("Raw"):category="01_Raw_Data"
        elif title.startswith(("CV Object","Analysis Results","Metadata")):category="05_Metadata"
        elif title.startswith(("CV ","Processed","Selected_Cycles","Battery_")):category="02_Processed_Data"
        else:category="03_Analysis"
        if book.name.startswith("Book"):
            book.name=(re.sub("[^A-Za-z0-9]","",title)[:10] or "Data")+str(index)
        if op.pe.search(book.name).rstrip('/')!=paths[category].rstrip('/'):
            op.pe.move(book.name,paths[category])
        book.show=False
    for index,graph in enumerate(graphs,1):
        if graph.name.startswith("Graph"):
            graph.name="CVOverlay" if index==1 else (re.sub('[^A-Za-z0-9]','',graph.lname)[:20] or f"Analysis{index}")
        if index==1 and (not graph.lname or graph.lname.startswith("Graph")):graph.lname="CV_Overlay"
        if op.pe.search(graph.name).rstrip('/')!=paths["04_Figures"].rstrip('/'):
            op.pe.move(graph.name,paths["04_Figures"])
        graph.show=False
    if graphs:
        op.pe.cd(paths["04_Figures"])
        graphs[0].show=True;graphs[0].activate()
    return dict(folders=paths,main_graph=graphs[0].name if graphs else None)
