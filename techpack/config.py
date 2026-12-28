from __future__ import annotations

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator


class ConfigError(Exception):
    """Конфиг не загрузился; текст объясняет, что исправить."""


MAX_SWATCHES = 4  # больше не помещается в подвал листа шириной 297 мм


def normalize_color(value: str) -> str:
    return " ".join(value.lower().replace("ё", "е").split())


class Cmyk(BaseModel):
    cmyk: tuple[float, float, float, float]

    @field_validator("cmyk")
    @classmethod
    def _in_range(cls, value):
        if any(c < 0 or c > 100 for c in value):
            raise ValueError("компоненты CMYK должны быть в диапазоне 0..100")
        return value

    def pdf(self) -> tuple[float, float, float, float]:
        return tuple(c / 100 for c in self.cmyk)


class Swatch(Cmyk):
    label: list[str] = Field(min_length=1, max_length=2)


class Variant(BaseModel):
    title: str
    shield: Cmyk
    letter: Cmyk | Literal["knockout"]
    swatches: list[Swatch] = Field(min_length=1, max_length=MAX_SWATCHES)


class Config(BaseModel):
    variants: dict[str, Variant]
    rules: dict[str, list[str]]

    @model_validator(mode="after")
    def _check_rules(self):
        if "default" not in self.rules:
            raise ValueError("в rules нужен ключ 'default'")
        for color, ids in self.rules.items():
            if not ids:
                raise ValueError(f"rules[{color!r}]: нужен хотя бы один вариант")
            for vid in ids:
                if vid not in self.variants:
                    raise ValueError(f"rules[{color!r}] ссылается на неизвестный вариант {vid!r}")
        self.rules = {k if k == "default" else normalize_color(k): v for k, v in self.rules.items()}
        return self

    def variants_for(self, color: str | None) -> list[str]:
        key = normalize_color(color) if color else "default"
        return self.rules.get(key, self.rules["default"])

    def colors(self) -> list[str]:
        return [k for k in self.rules if k != "default"]


def load_config(path: Path) -> Config:
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        return Config.model_validate(data)
    except (OSError, yaml.YAMLError, ValueError) as e:
        raise ConfigError(f"{path}: {e}") from e
