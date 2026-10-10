import pytest

from techpack.config import load_config
from techpack.template import load_template
from tests.helpers import CONFIG, TEMPLATE


@pytest.fixture
def config_path():
    return CONFIG


@pytest.fixture
def config():
    return load_config(CONFIG)


@pytest.fixture
def template_info():
    if not TEMPLATE.exists():
        pytest.skip("нет template/template.pdf")
    return load_template(TEMPLATE)
