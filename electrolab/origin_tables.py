"""Semantic workbook assignment, independent of Origin and GUI."""
def table_book(item):
    name=item['name']
    if name.startswith('Raw Battery'):return 'Raw_Battery'
    if name.startswith('Battery Processed'):return 'Battery_Processed'
    if name.startswith('Raw CV'):return 'Raw_CV'
    if name.startswith(('CV Object','Metadata')):return 'Metadata'
    if name.startswith('Peak'):return 'Peak_Data'
    if name.startswith('Tafel'):return 'Tafel_Fitting'
    if name.startswith('Processed'):return 'Selected_Cycles'
    if name.startswith('Fit Points'):
        return item.get('analysis_book','Fitting_Data')
    return 'Summary'
