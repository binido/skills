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

Плагин поставляет хуки проверки комментариев и докстрингов в `.py`-файлах на базе `skills/clean-comments/scripts/scan_comments.py` (`hooks.json` для AGY, `.codex-plugin/plugin.json` + `hooks/claude-codex-hooks.json` для Codex и Claude Code):

- **После правки файла (`PostToolUse`)** — сканирует отредактированные `.py`-файлы и сразу передает агенту найденные нарушения (в Codex/Claude через `additionalContext`, в AGY через `PreInvocation` перед следующим шагом, не перезаписывая вывод тула). В git-репозиториях проверяются только измененные относительно `HEAD` строки (и новые файлы целиком), чтобы не трогать старый код. Если нашлись неудобные символы и в файле нет нетронутых старых символов, в подсказке сразу есть команда `normalize_chars.py --write`.
- **Перед завершением хода (`Stop`)** — повторно проверяет затронутые в сессии `.py`-файлы и блокирует остановку максимум 1 раз за ход, если нарушения остались.

Временно отключить хук можно переменной окружения `COMMENT_HOOK_DISABLE=1`.

## Скилы

| Скил | Что делает |
|------|------------|
| [branch-desc](skills/branch-desc/SKILL.md) | Описание изменений ветки для MR/PR |
| [change](skills/change/SKILL.md) | Общий процесс нетривиального изменения, дополняющий профильные скиллы любого агента |
| [clean-comments](skills/clean-comments/SKILL.md) | Чистка уже написанных комментариев и докстрингов |
| [comment-style](skills/comment-style/SKILL.md) | Сразу пишет комментарии и докстринги в нужном стиле |
| [mentor](skills/mentor/SKILL.md) | Режим наставника: подсказки вместо готового кода, только ручной вызов |
| [verify-endpoint](skills/verify-endpoint/SKILL.md) | Проверка HTTP-ручек на локальном сервере |

## Как добавить скил

1. Создать `skills/<имя>/SKILL.md` с frontmatter `name` (совпадает с именем папки) и `description`.
2. Скрипты и доп. файлы класть рядом, в папку скила.
3. Закоммитить и запушить. Версия плагина берётся из коммита, поэтому поднимать её руками не нужно.
