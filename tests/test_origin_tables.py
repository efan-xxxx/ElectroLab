from electrolab.origin_tables import table_book


def test_semantic_categories():
    expected={'Raw CV 1':'Raw_CV','Raw CV 2':'Raw_CV','CV Object Metadata':'Metadata',
              'Processed A C1':'Selected_Cycles','Tafel Summary':'Tafel_Fitting',
              'Tafel Fitting Data':'Tafel_Fitting','Peak Table':'Peak_Data','Analysis 1':'Summary'}
    for name,book in expected.items():assert table_book(dict(name=name))==book
    assert table_book(dict(name='Fit Points 1',analysis_book='B_Value_Fitting'))=='B_Value_Fitting'
