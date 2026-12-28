import os

import pytest

from techpack.config import load_config
from techpack.api import load_assets
from techpack.pdf.template import load_template
from techpack.pdf.shield import load_shield
from tests.helpers import CONFIG, SHIELD, TEMPLATE


def _no_template():
    # шаблон фирменный и не лежит в git; в CI ставьте TECHPACK_REQUIRE_TEMPLATE=1, чтобы PDF-тесты не пропускались молча
    message = f"нет шаблона {TEMPLATE}"
    if os.environ.get("TECHPACK_REQUIRE_TEMPLATE") == "1":
        pytest.fail(message)
    pytest.skip(message)


@pytest.fixture
def config_path():
    return CONFIG


@pytest.fixture
def config():
    return load_config(CONFIG)


@pytest.fixture
def template_info():
    if not TEMPLATE.exists():
        _no_template()
    return load_template(TEMPLATE)


@pytest.fixture
def assets(tmp_path):
    if not TEMPLATE.exists():
        _no_template()
    return load_assets(CONFIG, TEMPLATE, tmp_path / "fonts", SHIELD)


@pytest.fixture
def shield():
    return load_shield(SHIELD)
