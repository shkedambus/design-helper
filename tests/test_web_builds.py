import os
import time

from techpack.web.builds import BuildStore


def _age(path, seconds):
    t = time.time() - seconds
    os.utime(path, (t, t))


def test_saves_flat_and_layered_pdf_under_one_token(tmp_path):
    store = BuildStore(tmp_path)
    token = store.save(b"%PDF flat", b"%PDF layers", "13996.00")
    path, name = store.find(token)
    assert path.read_bytes() == b"%PDF flat" and name == "Техпак_13996.00.pdf"
    path, name = store.find(token, layers=True)
    assert path.read_bytes() == b"%PDF layers" and name == "Техпак_13996.00_слои.pdf"


def test_both_files_expire_after_hour(tmp_path):
    store = BuildStore(tmp_path)
    token = store.save(b"a", b"b", "1")
    for path in tmp_path.glob("*.pdf"):
        _age(path, 2 * 3600)
    assert store.find(token) is None and store.find(token, layers=True) is None
    store.remove_old()
    assert list(tmp_path.glob("*.pdf")) == []


def test_unknown_or_malformed_token_is_not_found(tmp_path):
    store = BuildStore(tmp_path)
    store.save(b"a", b"b", "1")
    assert store.find("0" * 32) is None and store.find("../x", layers=True) is None


def test_article_cannot_be_mistaken_for_layers_file(tmp_path):
    store = BuildStore(tmp_path)
    token = store.save(b"flat", b"layers", "x.layers")
    assert store.find(token)[0].read_bytes() == b"flat"
    assert store.find(token, layers=True)[0].read_bytes() == b"layers"
