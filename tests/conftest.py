import pytest

from techpack.config import load_config
from tests.helpers import CONFIG


@pytest.fixture
def config_path():
    return CONFIG


@pytest.fixture
def config():
    return load_config(CONFIG)
