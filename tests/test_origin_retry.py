"""Failure cleanup preserves errors and permits another tool-owned request."""
import json
import os
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
import pytest
from electrolab import origin_worker


def test_worker_failure_resets_project_before_response(tmp_path,monkeypatch):
    resets=[]
    @contextmanager
    def connection():yield SimpleNamespace(new=lambda:resets.append('reset')),{}
    @contextmanager
    def timing(*args):yield {}
    monkeypatch.setattr(origin_worker,'_OriginSession',lambda:SimpleNamespace(_connection=connection))
    monkeypatch.setattr('electrolab.origin_timing.measure_calls',timing)
    def fail(*args):raise ValueError('synthetic invalid template')
    monkeypatch.setattr(origin_worker,'connected_dispatch',fail)
    (tmp_path/'1.request').write_text(json.dumps(dict(operation='template')),encoding='utf-8')
    replace=Path.replace
    def observe(path,target):
        result=replace(path,target)
        if Path(target).suffix=='.response':
            assert resets==['reset'];(tmp_path/'stop').touch()
        return result
    monkeypatch.setattr(Path,'replace',observe)
    assert origin_worker.session_main(tmp_path)==0
    assert json.loads((tmp_path/'1.response').read_text())['error']=='synthetic invalid template'


@pytest.mark.origin
@pytest.mark.skipif(os.getenv('ELECTROLAB_TEST_ORIGIN')!='1',reason='requires Origin')
def test_real_bad_template_releases_copy_and_retry_succeeds(tmp_path):
    from electrolab.backends import OriginBackend,OriginError
    def request(folder,template='line',graph=1):
        folder.mkdir()
        return dict(operation='template',template=str(template),directory=str(folder),graph=graph,
            bindings=[dict(layer=1,slot=1,sheet='Synthetic',sample=dict(name='Synthetic',identifier='S',experiment='CV'),
                mapping=dict(x_unit='V',y_unit='A'),x=[0,1,2],y=[0,1,0])],formats=['png'],width=600,dpi=300,rescale=True)
    with OriginBackend.reuse():
        backend=OriginBackend();backend._run(request(tmp_path/'first'))
        copy=tmp_path/'template-copy.opju';copy.write_bytes((tmp_path/'first'/'xrd.opju').read_bytes())
        with pytest.raises(OriginError,match='图页'):backend._run(request(tmp_path/'invalid',copy,99))
        copy.unlink()  # Must work while the same Origin connection remains alive.
        backend._run(request(tmp_path/'retried'))
        assert (tmp_path/'retried'/'xrd.opju').stat().st_size>0
