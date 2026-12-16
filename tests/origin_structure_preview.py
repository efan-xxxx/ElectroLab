"""Bounded, tool-owned visible session for delivery screenshots."""
from pathlib import Path
from time import monotonic,sleep
import sys
from electrolab.backends import _OriginSession
root=Path(__file__).resolve().parent/'artifacts'
source=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else next((root/'pytest-20261206-195905-015243').glob('*group*/result/CV_Analysis.opju'))
release=root/'structure-preview-release'
with _OriginSession()._connection() as (op,_):
    assert op.open(str(source),readonly=True)
    assert op.save(str(root/'Origin_Structure_Preview.opju'))
    op.set_show(True)
    until=monotonic()+150
    while monotonic()<until and not release.exists():sleep(.2)
    op.new()
