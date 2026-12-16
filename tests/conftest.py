from datetime import datetime
from pathlib import Path
import pytest


@pytest.fixture(autouse=True)
def isolate_layout_preferences(monkeypatch):
    # Persistence has its own opt-in tests; unrelated UI cases must not write
    # to or inherit the researcher's personal workspace layout.
    monkeypatch.setenv('ELECTROLAB_DISABLE_LAYOUT_PERSISTENCE','1')


def pytest_configure(config):
    if config.option.basetemp is None:
        parent = Path(__file__).parent / "artifacts"
        parent.mkdir(exist_ok=True)
        config.option.basetemp = str(parent / datetime.now().strftime("pytest-%Y%m%d-%H%M%S-%f"))
