# skills

Мои скилы для AI-агентов.

## Установка

**Antigravity (AGY)** (плагин со скилами и хуками):

```bash
agy plugin install https://github.com/binido/skills
```

Или из локального клона: `agy plugin install /path/to/skills`.

**Codex** (плагин со скилами и хуками):

```bash
codex plugin marketplace add binido https://github.com/binido/skills.git
codex plugin add binido-skills@binido
```

После установки или обновления хуков в Codex нужно подтвердить их один раз через `/hooks`.

**Claude Code** (плагин):

```
/plugin marketplace add binido/skills
/plugin install binido-skills@binido
```

Скилы вызываются как `/binido-skills:<имя>`. Обновить: `/plugin marketplace update binido`, либо включить автообновление в `/plugin` → Marketplaces.

**Другие агенты** (Cursor, Gemini CLI и др. — только скилы, без хуков):

```bash
npx skills@latest add binido/skills -g
```

Установщик спросит, какие скилы ставить и в какие агенты. Claude Code, AGY и Codex в списке сними, если ставишь их как плагин — иначе скилы задвоятся. Обновлять той же командой, а не `npx skills update`: update ставит скилы во все найденные на машине агенты.

## Хуки

Плагин поставляет два набора хуков (`hooks.json` для AGY, `.codex-plugin/plugin.json` + `hooks/claude-codex-hooks.json` для Codex и Claude Code):

**Проверка комментариев (`hooks/comment_check.py`)** на базе `skills/clean-comments/scripts/scan_comments.py`:

- **После правки файла (`PostToolUse`)** — сканирует отредактированные `.py`-файлы и сразу передает агенту найденные нарушения (в Codex/Claude через `additionalContext`, в AGY через `PreInvocation` перед следующим шагом, не перезаписывая вывод тула). В git-репозиториях проверяются только измененные относительно `HEAD` строки (и новые файлы целиком), чтобы не трогать старый код. Если нашлись неудобные символы и в файле нет нетронутых старых символов, в подсказке сразу есть команда `normalize_chars.py --write`.
- **Перед завершением хода (`Stop`)** — повторно проверяет затронутые в сессии `.py`-файлы и блокирует остановку максимум 1 раз за ход, если нарушения остались.

Временно отключить: `COMMENT_HOOK_DISABLE=1`.

**Контроль тестов (`hooks/test_check.py`)** для любого языка:

- **После правки файла (`PostToolUse`)** — запоминает временные тесты (`**/tests/tmp/**`, `**/test/tmp/**`, `**/__tests__/tmp/**`, `**/spec/tmp/**`, `*_tmp_test.*`, `*.tmp.test.*`, `*.tmp.spec.*`) без помех во время работы; в измененных строках постоянных тестов ловит `.only`, безусловный `skip`/`ignore`, `assert True`, пустые новые тестовые файлы без проверок и мягко напоминает о `test-style` при резком раздувании файла или избыточных проверках моков.
- **Перед завершением хода (`Stop`)** — проверяет оставшиеся временные тестовые файлы (включая созданные через shell, по `git status`), пустые папки `tmp` и незакрытые жесткие дефекты постоянных тестов, блокируя остановку максимум 1 раз за ход.

Временно отключить: `TEST_HOOK_DISABLE=1`.

## Скилы

| Скил | Что делает |
|------|------------|
| [branch-desc](skills/branch-desc/SKILL.md) | Описание изменений ветки для MR/PR |
| [change](skills/change/SKILL.md) | Общий процесс нетривиального изменения, дополняющий профильные скиллы любого агента |
| [clean-comments](skills/clean-comments/SKILL.md) | Чистка уже написанных комментариев и докстрингов |
| [clean-tests](skills/clean-tests/SKILL.md) | Чистка раздутых, дублирующих и забытых временных тестов |
| [clean-ui](skills/clean-ui/SKILL.md) | По запросу проверяет и упрощает существующие веб-, настольные и мобильные интерфейсы. Убирает визуальный шум, согласует спорные правки и сравнивает результат с исходным экраном. |
| [comment-style](skills/comment-style/SKILL.md) | Сразу пишет комментарии и докстринги в нужном стиле |
| [deslop-ui](skills/deslop-ui/SKILL.md) | Убирает визуальный шум, лишние подписи и рамки. Автор — [Grant Evans (@gwevans)](https://github.com/gwevans). Оригинал — [gwevans/skills](https://github.com/gwevans/skills). |
| [mentor](skills/mentor/SKILL.md) | Режим наставника: подсказки вместо готового кода, только ручной вызов |
| [test-style](skills/test-style/SKILL.md) | Точечные постоянные тесты и временные проверки в `tmp` с удалением после задачи |
| [verify-endpoint](skills/verify-endpoint/SKILL.md) | Проверка HTTP-ручек на локальном сервере |

## Обновление deslop-ui

Файл `SKILL.md` скопирован без изменений из [версии `bccaa78`](https://github.com/gwevans/skills/blob/bccaa78faec6bbc4ea8eb2b726323bed6b570739/skills/deslop-ui/SKILL.md). В этой версии автор не указал лицензию.

[Сравнить с текущей версией автора](https://github.com/gwevans/skills/compare/bccaa78faec6bbc4ea8eb2b726323bed6b570739...main). При обновлении замени файл целиком и обнови обе ссылки в этом разделе.

## Как добавить скил

1. Создать `skills/<имя>/SKILL.md` с frontmatter `name` (совпадает с именем папки) и `description`.
2. Скрипты и доп. файлы класть рядом, в папку скила.
3. Закоммитить и запушить. Версия плагина берётся из коммита, поэтому поднимать её руками не нужно.
