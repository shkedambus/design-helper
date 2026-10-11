# Техпак-генератор

Собирает PDF-техпак Т-Банка по ссылке на товар gifts.ru: весь макет 1:1, щит в центре выбранного места нанесения, плашки «Цвета для печати».

## Запуск

1. Положить шаблон в `template/template.pdf`.
2. (Необязательно) положить шрифты в `assets/fonts/TSans-Regular.otf` и `assets/fonts/TSans-Bold.otf` (`.ttf` тоже подойдёт). Без них подписи набираются Noto Sans.
3. `docker compose up --build`
4. Открыть http://localhost:8000

## Настройка

- `config/techpack.yaml` — варианты щита (CMYK в процентах, подписи плашек) и правила «цвет изделия → варианты». После правки: `docker compose restart`.
- Если в конфиге или шаблоне ошибка, приложение не стартует и пишет причину в `docker compose logs`.
- Шаблон обязан содержать подписи «Макет, M1:1» и «Цвета для печати:». Всё, что лежит в шаблоне между ними (зона макета) и ниже «Цвета для печати:», при сборке стирается.
- `assets/shield.svg` — форма щита: контуры с `id="shield"` и `id="letter"`. Цвета в файле ни на что не влияют, их задаёт конфиг. После замены файла: `docker compose up --build`.

## Разработка

```bash
uv sync
uv run pytest
uv run uvicorn techpack.web.app:create_app_from_env --factory --reload
```

Без `template/template.pdf` тесты PDF пропускаются. В CI запускайте `TECHPACK_REQUIRE_TEMPLATE=1 uv run pytest`: тогда отсутствие шаблона роняет тесты.
