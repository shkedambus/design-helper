import re
import shutil
import subprocess

import pytest

from techpack.pdf.sheet import LAYERS, LAYERS_MARKER
from techpack.web.routes import ILLUSTRATOR_SCRIPT

SOURCE = ILLUSTRATOR_SCRIPT.read_text(encoding="utf-8")


def _code_lines():
    for line in SOURCE.splitlines():
        stripped = line.lstrip()
        if not stripped.startswith("//"):
            yield line.split("  // ", 1)[0]


def test_code_is_ascii_so_extendscript_reads_it_without_bom():
    # кириллица допустима только в комментариях; в коде — \\uXXXX
    assert [line for line in _code_lines() if not line.isascii()] == []


def test_script_knows_layers_and_marker_from_python():
    names = re.search(r"var LAYERS = (\[.*?\]);", SOURCE).group(1)
    assert names.encode().decode("unicode_escape") == str(list(LAYERS)).replace("'", '"')
    assert f'var MARKER = "{LAYERS_MARKER}";' in SOURCE


@pytest.mark.skipif(shutil.which("node") is None, reason="нет node для проверки синтаксиса")
def test_script_syntax(tmp_path):
    js = tmp_path / "script.js"
    js.write_text(SOURCE, encoding="utf-8")
    result = subprocess.run(["node", "--check", str(js)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
