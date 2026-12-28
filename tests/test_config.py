import pytest

from techpack.config import ConfigError, load_config, normalize_color


def _write(tmp_path, text):
    path = tmp_path / "techpack.yaml"
    path.write_text(text, encoding="utf-8")
    return path


VARIANT = """
variants:
  yellow:
    title: Y
    shield: {cmyk: [0, 13, %s, 0]}
    letter: knockout
    swatches: [{cmyk: [0, 13, 100, 0], label: ["Pantone 108 C"]}]
"""


def test_starter_config_loads(config):
    assert set(config.variants) == {"yellow", "white", "black", "engraving"}
    assert config.variants["yellow"].shield.pdf() == (0, 0.13, 1, 0)
    assert config.variants["white"].letter == "knockout"
    assert config.variants["yellow"].letter.pdf() == (0.5, 0.5, 0.5, 1)


def test_variants_for_known_color_and_default(config):
    assert config.variants_for("черный") == ["white", "yellow", "engraving"]
    assert config.variants_for(None) == ["yellow", "white", "black"]
    assert config.variants_for("фиолетовый") == ["yellow", "white", "black"]
    assert config.colors() == ["черный", "белый"]


def test_color_normalization_handles_case_yo_and_spaces(config):
    assert normalize_color("  Чёрный ") == "черный"
    assert config.variants_for(" ЧЁРНЫЙ ") == config.variants_for("черный")


def test_rule_keys_are_normalized(tmp_path):
    cfg = load_config(_write(tmp_path, VARIANT % 100 + 'rules:\n  "Чёрный": [yellow]\n  default: [yellow]\n'))
    assert cfg.colors() == ["черный"]


def test_unknown_variant_in_rules_is_error(tmp_path):
    with pytest.raises(ConfigError, match="pink"):
        load_config(_write(tmp_path, VARIANT % 100 + "rules:\n  default: [yellow, pink]\n"))


def test_missing_default_rule_is_error(tmp_path):
    with pytest.raises(ConfigError, match="default"):
        load_config(_write(tmp_path, VARIANT % 100 + "rules:\n  черный: [yellow]\n"))


def test_cmyk_out_of_range_is_error(tmp_path):
    with pytest.raises(ConfigError, match="0..100"):
        load_config(_write(tmp_path, VARIANT % 120 + "rules:\n  default: [yellow]\n"))


def test_broken_yaml_is_error(tmp_path):
    with pytest.raises(ConfigError):
        load_config(_write(tmp_path, "variants: [unclosed"))


def test_empty_variant_list_for_color_is_error(tmp_path):
    with pytest.raises(ConfigError, match="черный"):
        load_config(_write(tmp_path, VARIANT % 100 + "rules:\n  черный: []\n  default: [yellow]\n"))


def test_more_than_four_swatches_is_error(tmp_path):
    swatch = '{cmyk: [0, 0, 0, 0], label: ["W"]}'
    text = VARIANT.replace("swatches: [", "swatches: [" + (swatch + ", ") * 4)
    with pytest.raises(ConfigError, match="4"):
        load_config(_write(tmp_path, text % 100 + "rules:\n  default: [yellow]\n"))
