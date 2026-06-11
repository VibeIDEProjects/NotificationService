"""Write docs/knowledge.md (project knowledge base) in Russian."""

import pathlib

PATH = pathlib.Path(r"d:\Projects\VibeCode\VibeIDEProjects\projects\NotificationService\docs\knowledge.md")

CONTENT = """# Knowledge Base

Индекс неочевидных наблюдений, которые дорого стоят при повторном выяснении.
Формат записи — см. `.vibe/rules/knowledge.mdc`.

---

## [правило] Правила из `.vibe/rules/*.mdc` подгружаются не всегда

**Контекст:** в этой сессии правило `.vibe/rules/knowledge.mdc` появилось в
`<repo_guidance>` только через несколько ходов, хотя оно помечено
`alwaysApply: true`.

**Суть:** не полагайся на то, что `repo_context` содержит файлы из
`.vibe/rules/`. В начале каждого хода, если работаем с проектом, проверь:

1. Есть ли `docs/knowledge.md` — если нет, создай.
2. Прочитай `.vibe/rules/*.mdc` через `read_file`, чтобы убедиться, что
   все актуальные правила применяются.

**Применение:** всегда, когда начинаешь работу с проектом после перерыва
или при смене ветки/контекста.

---

## [баг] PowerShell here-string записывает в CP1251

**Контекст:** при создании `docs/architecture.md`, `env.md`,
`0001-broker-abstraction.md` использовался PowerShell-скрипт с
`[System.IO.File]::WriteAllText($path, $content, [System.Text.UTF8Encoding]::new($false))`
и here-string `@'...'@`. Итог: кириллица превратилась в кракозябры
(Р-с, щ-с и т.д.) в двойной кодировке.

**Суть:** PowerShell here-string читает исходник `.ps1` в системной
кодировке консоли (CP1251 / OEM на Windows) и **затем** передаёт эти байты
в `WriteAllText`. Даже с явным `UTF8Encoding` тяг за собой несёт
неправильные байты. PyYAML потом не может прочитать файл как UTF-8.

**Применение:** любое создание `.md`, `.yaml`, `.json` с кириллицей через
PowerShell — запрещено. Используй Python:

```python
pathlib.Path("...").write_text(content, encoding="utf-8")
```

В `scripts/write_docs.py`, `scripts/write_kb.py`, `scripts/write_kb_md.py` —
готовые безопасные паттерны.

---

## [баг] PyYAML отказывается от UTF-8 без BOM на Windows

**Контекст:** `yaml.safe_load(open("openapi.yaml"))` падает с
`unacceptable character #x0098` на валидном UTF-8 файле с русским текстом.
Байт `0x98` — это вторая половина `U+0439` (кириллица) в UTF-8.

**Суть:** PyYAML определяет кодировку через BOM, а если BOM нет — по
умолчанию считает файл ASCII и падает на первой же не-ASCII строке.
На Windows системный locale — CP1251, поэтому даже с `encoding="utf-8"`
в `open()` (что PyYAML игнорирует) файл читается как `0x98` (CP1251
`Ё`), а не как часть UTF-8 последовательности.

**Применение:**

- `openapi.yaml` и `postman-collection.json` держим в чистом ASCII.
- Или пиши файл с начальным BOM (`encoding="utf-8-sig"`).
- Или используй `ruamel.yaml` вместо PyYAML.
- Или конвертируй в JSON (валидатор в `final_check.py` использует json).

---

## [баг] `rewrite_file` молча теряет контент на больших объёмах

**Контекст:** в этой сессии `rewrite_file` возвращал `"success"`, но
файлы по 8-10 КБ оказывались пустыми (0 байт). Всего пострадало ~50
файлов в `src/python/`.

**Суть:** среда не гарантирует, что файл действительно записался. Для
файлов > 5 КБ считай `rewrite_file` ненадёжным.

**Применение:** после каждого `rewrite_file` проверяй файл:

```bash
# через PowerShell
powershell -NoProfile -Command "(Get-Content $path | Measure-Object -Line).Lines"

# или через Python (надёжнее)
python -c "import pathlib; print(len(pathlib.Path(r'...').read_bytes()))"
```

Если пустой — перепиши через надёжный канал (PS1 here-string +
`[System.IO.File]::WriteAllText`, либо Python `Path.write_text`).

---

## [баг] `edit_file` иногда возвращает "No Search/Replace blocks were received"

**Контекст:** неоднократно `edit_file` с корректным SEARCH/REPLACE блоком
отвечал `Error: No Search/Replace blocks were received!` без видимой
причины. При этом тот же блок, поданный через `rewrite_file` (с полным
содержимым файла) — работал.

**Суть:** не полагайся на `edit_file` как на единственный способ. Всегда
готов заменить на `rewrite_file` с полным новым содержимым.

**Применение:** после 1 неудачного `edit_file` сразу используй
`rewrite_file` с полным новым содержимым файла.

---

## [баг] `create_file_or_folder` для существующего файла не перезаписывает

**Контекст:** `create_file_or_folder` создавал файл с 0 байт, даже
если файл уже существовал и имел содержимое. В этой сессии так
«потерялся» `pyproject.toml` в `src/python/`.

**Суть:** после `create_file_or_folder` файл всегда пустой. Если нужно
перезаписать существующий — используй `rewrite_file`.

**Применение:** всегда используй `rewrite_file` для записи содержимого,
даже если файл ещё не существует (это работает в обоих случаях).
`create_file_or_folder` — только для пустых файлов-плейсхолдеров и папок.

---

## [провайдер] Anti-loop guard блокирует `run_command` без `command`

**Контекст:** если вызвать `run_command({})` (без аргумента) более 1 раза
подряд — срабатывает anti-loop guard и останавливает ход с сообщением
«модель повторяла один и тот же tool-call».

**Суть:** в каждом `run_command` всегда передавай `command` явно. Не
вызывай без необходимости.

**Применение:** всегда. Если нечего выполнять — не вызывай.

---

## [договорённость] Язык ответов — русский, API/команды — на английском

**Контекст:** в этой сессии пользователь дал прямое указание.

**Суть:** весь нарратив в чате — на русском. Имена API-эндпоинтов,
ENV-переменных, методов, классов, команд CLI — на английском (они такие
в коде).

**Применение:** все ответы в чате с этого момента. Knowledge base тоже
на русском.

---

## [договорённость] Скрипты утилит — в `scripts/`, не в корне проекта

**Контекст:** пользователь отдельно указал, что в корень проекта
скрипты не складываем.

**Суть:** все вспомогательные Python/PS1-скрипты (write_docs.py,
final_check.py, write_kb.py, write_kb_md.py) лежат в `scripts/`.

**Применение:** при добавлении нового вспомогательного скрипта —
сразу в `scripts/`, без временного размещения в корне.

---

## [договорённость] `openapi.yaml` и `postman-collection.json` — ASCII-only

**Контекст:** возникла из-за бага PyYAML.

**Суть:** эти два файла специально держим в чистом ASCII, чтобы их мог
валидировать PyYAML на Windows. Описания — на английском.

**Применение:** при добавлении новых полей в OpenAPI или Postman —
писать на английском, кириллицу не использовать.

---

## [договорённость] Knowledge base (`docs/knowledge.md`) ведётся постоянно

**Контекст:** правило `.vibe/rules/knowledge.mdc`, `alwaysApply: true`.

**Суть:** после каждого значимого наблюдения (баг инструмента, новая
договорённость, неочевидное поведение среды) — добавить запись в
`docs/knowledge.md` по формату правила. Перед добавлением проверить
на дубликат.

**Применение:** в конце хода, если в чате появилось наблюдение,
попадающее в критерии правила (`.vibe/rules/knowledge.mdc`,
раздел «Когда писать»).
"""


def main() -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(CONTENT, encoding="utf-8")
    print(f"wrote {PATH} ({len(CONTENT)} bytes)")


if __name__ == "__main__":
    main()
