"""
Находит нарушения стиля в комментариях и докстрингах.

Ничего не меняет - только показывает, что смотреть руками. Механическую часть чинит
normalize_chars.py, остальное требует суждения.
"""

from __future__ import annotations

import ast
import configparser
import fnmatch
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import tomllib  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover
    tomllib = None  # type: ignore[assignment]

sys.path.insert(0, str(Path(__file__).parent))
from _common import comment_spans, docstring_entries, is_public_doc_owner, targets  # noqa: E402

# Неудобные символы заданы кодами, а не литералами. Литерал легко превращается
# в обычную кавычку при копировании через редактор или консоль, и тогда скрипт
# начинает ругаться на нормальный ASCII.
AWKWARD = {
    '\u2014', '\u2013',                       # длинное и среднее тире
    '\u00ab', '\u00bb',                       # елочки
    '\u201c', '\u201d', '\u2018', '\u2019',   # кавычки-запятые
    '\u2026',                                 # многоточие
    '\u2192', '\u2190', '\u2194',             # стрелки
    '\u2264', '\u2265', '\u2260',             # <= >= !=
    '\u00b2', '\u00b3',                       # степени
    '\u20bd',                                 # рубль
    '\u00a0',                                 # неразрывный пробел
    '\u0451', '\u0401',                       # е и Е с точками
}

# Докстринг в повелительном наклонении начинается с инфинитива на -ть или -ти.
IMPERATIVE = re.compile(r'^\s*[«"\']?([А-ЯЁ][а-яё]+(?:ть|ти))\b')

# Существительные и числительные на -ть/-ти, не являющиеся глаголами.
IMPERATIVE_NON_VERBS = frozenset({
    'часть', 'сеть', 'путь', 'память', 'суть', 'власть', 'страсть', 'масть',
    'нить', 'печать', 'смерть', 'нефть', 'плоть', 'ртуть', 'честь', 'весть',
    'лесть', 'месть', 'жесть', 'шерсть', 'горсть', 'кость', 'трость', 'злость',
    'пять', 'шесть', 'девять', 'десять', 'двадцать', 'тридцать',
    'сети', 'пути', 'части', 'дети', 'гости', 'кости', 'вести', 'власти',
    'страсти', 'нити',
})

URL_RE = re.compile(
    r'(?:https?|ftps?|wss?|redis|rediss|postgres(?:ql)?(?:\+[a-z0-9_]+)?|'
    r'mysql(?:\+[a-z0-9_]+)?|sqlite|mongodb(?:\+srv)?|amqp|amqps|s3|gs|'
    r'file|mailto|urn|tcp|udp|unix):(?://[^\s"\'`<>)\]]+|[^\s"\'`<>)\]]+)',
    re.IGNORECASE,
)
INLINE_CODE_RE = re.compile(r'`[^`]+`')
MIME_PARAM_RE = re.compile(
    r'\b(?:text|application|image|audio|video|multipart)/[A-Za-z0-9.+-]+'
    r'(?:\s*;\s*[A-Za-z0-9_-]+=[^\s,;)]+)+',
    re.IGNORECASE,
)
DICT_KEY_RE = re.compile(r'''['"][^'"]+['"]\s*:\s*''')
TECHNICAL_COLON_RE = re.compile(
    r'(?:::'
    r'|\[\s*[A-Za-z0-9_.-]*:[A-Za-z0-9_.:-]*\s*\]'
    r'|\b\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?\b'
    r'|[A-Za-z0-9_.-]+:[A-Za-z0-9_./-]+'
    r'|\b(?:Content-Type|Authorization|Cache-Control|Accept|User-Agent|Host|'
    r'Location|Set-Cookie|X-[A-Za-z0-9-]+):\s+\S+)',
    re.IGNORECASE,
)
TOOL_DIRECTIVE_RE = re.compile(
    r'^\s*(?:noqa|type|pyright|basedpyright|mypy|pylint|flake8|ruff|fmt|isort|'
    r'pragma|nosec|bandit|coverage|doctest|pyre|ty|cspell|sonar|'
    r'coding|-\*-\s*coding)\b',
    re.IGNORECASE,
)
INLINE_DIRECTIVE_RE = re.compile(
    r'(?:#\s*)?\b(?:noqa|type|pyright|basedpyright|mypy|pylint|flake8|ruff|'
    r'fmt|isort|pragma|doctest)\s*:.*$',
    re.IGNORECASE,
)
DOC_SECTION_HEADER_RE = re.compile(
    r'^\s*(?:'
    r'Args|Arguments|Parameters|Params|Keyword Args|Keyword Arguments|Other Parameters|'
    r'Returns?|Yields?|Raises?|Throws?|Exceptions?|'
    r'Attributes?|Properties|Fields|Methods|'
    r'Examples?|Usage|Notes?|Warnings?|Caution|Important|Tip|'
    r'References?|See Also|Todo|Deprecated|Changelog|History|'
    r'Headers?|Responses?|Query Parameters|Path Parameters|Request Body|'
    r'Параметры|Аргументы|Возвращает|Исключения|Примеры|Пример|Атрибуты|Примечания|Предупреждения'
    r')\s*:\s*$',
    re.IGNORECASE,
)
NUMPY_SECTION_NAME_RE = re.compile(
    r'^\s*(?:Parameters|Returns|Yields|Raises|Attributes|Examples|Notes|'
    r'Warnings|References|See Also|Other Parameters|Methods)\s*$',
    re.IGNORECASE,
)
NUMPY_UNDERLINE_RE = re.compile(r'^\s*-{3,}\s*$')
EXAMPLE_SECTIONS = frozenset({'example', 'examples', 'usage', 'пример', 'примеры'})
ENTRY_SECTIONS = frozenset({
    'args', 'arguments', 'parameters', 'params', 'keyword args',
    'keyword arguments', 'other parameters', 'returns', 'return',
    'yields', 'yield', 'raises', 'throws', 'exceptions', 'attributes',
    'properties', 'fields', 'methods', 'headers', 'responses',
    'query parameters', 'path parameters', 'request body',
    'параметры', 'аргументы', 'возвращает', 'исключения', 'атрибуты',
})
DOC_ENTRY_PREFIX_RE = re.compile(
    r'^\s*(?:\*{0,2}[A-Za-z_][A-Za-z0-9_.\[\], |]*|\d{3}|[A-Za-z0-9_-]+)'
    r'(?:\s*\([^)]*\))?\s*:',
)
NUMPY_PARAM_RE = re.compile(r'^\s*[A-Za-z_*][A-Za-z0-9_*, ]*\s*:\s*\S.*$')
SPHINX_FIELD_RE = re.compile(
    r'^\s*:(?:param|parameter|arg|argument|key|keyword|type|returns?|rtype|'
    r'raises?|except|var|ivar|cvar|vartype|meta)\b[^:]*:',
    re.IGNORECASE,
)
REST_DIRECTIVE_RE = re.compile(r'^\s*\.\.\s+[A-Za-z0-9_-]+::')
REST_OPTION_RE = re.compile(r'^\s*:[A-Za-z0-9_-]+:(?:\s|$)')
LIST_ITEM_RE = re.compile(
    r'^\s*(?:[-*+\u2022]\s+|\d+[.)]\s+|[A-Za-zА-Яа-я][.)]\s+|>>>\s+|```|~~~)',
)
INLINE_NUMBERED_LIST_RE = re.compile(r':\s*1[.)]\s+.+\s+2[.)]\s+')
FENCE_RE = re.compile(r'^\s*(?:```|~~~)')


@dataclass(frozen=True)
class Finding:
    """Одно замечание сканера с уровнем строгости."""

    path: Path
    lineno: int
    kind: str
    message: str
    severity: str = 'error'
    public_doc: bool = False
    awkward: bool = False

    def format(self) -> str:
        """Форматирует замечание в текстовый формат CLI."""
        return f'{self.path}:{self.lineno}  {self.message}'


def is_imperative_first_line(first: str) -> bool:
    """Проверяет, начинается ли первая строка докстринга с глагола в инфинитиве."""
    match = IMPERATIVE.match(first)
    if not match:
        return False
    word = match.group(1).lower().replace('\u0451', '\u0435')
    if word.endswith('ость') or word in IMPERATIVE_NON_VERBS:
        return False
    return True


def strip_technical(line: str) -> str:
    """Убирает технические конструкции, URL, директивы и код в бэктиках."""
    cleaned = INLINE_DIRECTIVE_RE.sub('', line)
    cleaned = INLINE_CODE_RE.sub(' ', cleaned)
    cleaned = URL_RE.sub(' ', cleaned)
    cleaned = MIME_PARAM_RE.sub(' ', cleaned)
    cleaned = DICT_KEY_RE.sub(' ', cleaned)
    cleaned = TECHNICAL_COLON_RE.sub(' ', cleaned)
    return cleaned


def prose_colon(line: str) -> bool:
    """Проверяет, есть ли в строке двоеточие, вводящее прозаическое пояснение."""
    if TOOL_DIRECTIVE_RE.match(line.lstrip('#').strip()):
        return False
    if DOC_SECTION_HEADER_RE.match(line) or REST_DIRECTIVE_RE.match(line):
        return False
    if SPHINX_FIELD_RE.match(line):
        line = SPHINX_FIELD_RE.sub('', line, count=1)
    if INLINE_NUMBERED_LIST_RE.search(line):
        return False
    cleaned = strip_technical(line)
    return ':' in cleaned


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(' \t'))


def _next_nonblank_index(lines: list[str], start: int, max_blank: int = 1) -> int | None:
    blanks = 0
    for idx in range(start, len(lines)):
        if lines[idx].strip():
            return idx
        blanks += 1
        if blanks > max_blank:
            return None
    return None


def _is_list_introducer(lines: list[str], idx: int, *, is_docstring: bool) -> bool:
    line = lines[idx]
    stripped = line.rstrip()
    if not stripped.endswith(':'):
        return False
    nxt = _next_nonblank_index(lines, idx + 1, max_blank=1)
    if nxt is None:
        return False
    next_line = lines[nxt]
    if LIST_ITEM_RE.match(next_line):
        return True
    if is_docstring and _indent(next_line) > _indent(line):
        return True
    return False


def _read_toml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        raw = path.read_text(encoding='utf-8')
    except OSError:
        return {}
    if tomllib is not None:
        try:
            data = tomllib.loads(raw)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}


def _code_matches(codes: set[str], target: str) -> bool:
    return bool(codes & {target, target[:2], 'D', 'ALL'})


def _as_str_set(value: Any) -> set[str]:
    if isinstance(value, list):
        return {str(item).strip() for item in value if isinstance(item, str)}
    if isinstance(value, str):
        return {part.strip() for part in re.split(r'[,\s]+', value) if part.strip()}
    return set()


def _ruff_module_policy(table: dict[str, Any], path: Path, root: Path, target: str) -> str | None:
    if not isinstance(table, dict):
        return None
    selected = _as_str_set(table.get('select')) | _as_str_set(table.get('extend-select'))
    ignored = _as_str_set(table.get('ignore')) | _as_str_set(table.get('extend-ignore'))

    per_file = table.get('per-file-ignores')
    if isinstance(per_file, dict):
        try:
            rel = str(path.resolve().relative_to(root.resolve()))
        except (ValueError, OSError):
            rel = path.name
        for pattern, codes in per_file.items():
            if not isinstance(pattern, str):
                continue
            if fnmatch.fnmatch(rel, pattern) or fnmatch.fnmatch(path.name, pattern):
                ignored |= _as_str_set(codes)

    if _code_matches(ignored, target):
        return 'ignored'
    if _code_matches(selected, target):
        return 'required'
    return None


def _ini_module_policy(cfg_path: Path, target: str) -> str | None:
    if not cfg_path.is_file():
        return None
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(cfg_path, encoding='utf-8')
    except Exception:
        return None

    for section in ('flake8', 'pydocstyle'):
        if not parser.has_section(section):
            continue
        sec = parser[section]
        selected = _as_str_set(sec.get('select', '')) | _as_str_set(sec.get('extend-select', ''))
        ignored = _as_str_set(sec.get('ignore', '')) | _as_str_set(sec.get('extend-ignore', ''))
        if _code_matches(ignored, target):
            return 'ignored'
        if _code_matches(selected, target) or section == 'pydocstyle':
            return 'required'

    for section in ('MESSAGES CONTROL', 'pylint.messages_control'):
        if not parser.has_section(section):
            continue
        sec = parser[section]
        disabled = _as_str_set(sec.get('disable', ''))
        enabled = _as_str_set(sec.get('enable', ''))
        if disabled & {'missing-module-docstring', 'C0114'}:
            return 'ignored'
        if enabled & {'missing-module-docstring', 'C0114'}:
            return 'required'
    return None


def _has_docs_generator(directory: Path, pyproject_raw: str) -> bool:
    if (directory / 'docs' / 'conf.py').is_file() or (directory / 'conf.py').is_file():
        return True
    if (directory / 'mkdocs.yml').is_file() or (directory / 'mkdocs.yaml').is_file():
        return True
    if pyproject_raw and re.search(r'\b(?:sphinx|mkdocstrings|pdoc)\b', pyproject_raw, re.IGNORECASE):
        return True
    return False


def _has_sibling_module_docstrings(path: Path) -> bool:
    try:
        siblings = sorted(p for p in path.parent.glob('*.py') if p.resolve() != path.resolve())[:12]
    except OSError:
        return False
    checked = 0
    with_doc = 0
    for sibling in siblings:
        try:
            src = sibling.read_text(encoding='utf-8')
            if not src.strip():
                continue
            tree = ast.parse(src)
        except (OSError, SyntaxError):
            continue
        checked += 1
        if ast.get_docstring(tree):
            with_doc += 1
    return with_doc >= 2 or (checked == 1 and with_doc == 1)


def module_docstring_policy(path: Path) -> str:
    """Определяет по конфигам и соседним файлам, нужен ли докстринг модуля."""
    target = 'D104' if path.name == '__init__.py' else 'D100'
    linter_policy: str | None = None
    has_docs = False

    cur = path.resolve().parent
    for _ in range(10):
        for ruff_name in ('ruff.toml', '.ruff.toml'):
            ruff_path = cur / ruff_name
            if ruff_path.is_file() and linter_policy is None:
                data = _read_toml(ruff_path)
                linter_policy = _ruff_module_policy(data.get('lint', {}), path, cur, target)
                if linter_policy is None:
                    linter_policy = _ruff_module_policy(data, path, cur, target)

        pyproject_path = cur / 'pyproject.toml'
        pyproject_raw = ''
        if pyproject_path.is_file():
            try:
                pyproject_raw = pyproject_path.read_text(encoding='utf-8')
            except OSError:
                pyproject_raw = ''
            if linter_policy is None:
                data = _read_toml(pyproject_path)
                ruff = data.get('tool', {}).get('ruff', {}) if isinstance(data.get('tool'), dict) else {}
                if isinstance(ruff, dict):
                    linter_policy = _ruff_module_policy(ruff.get('lint', {}), path, cur, target)
                    if linter_policy is None:
                        linter_policy = _ruff_module_policy(ruff, path, cur, target)
                if linter_policy is None:
                    pylint = data.get('tool', {}).get('pylint', {}) if isinstance(data.get('tool'), dict) else {}
                    if isinstance(pylint, dict):
                        mc = pylint.get('messages_control') or pylint.get('MESSAGES CONTROL') or {}
                        if isinstance(mc, dict):
                            disabled = _as_str_set(mc.get('disable'))
                            enabled = _as_str_set(mc.get('enable'))
                            if disabled & {'missing-module-docstring', 'C0114'}:
                                linter_policy = 'ignored'
                            elif enabled & {'missing-module-docstring', 'C0114'}:
                                linter_policy = 'required'

        if linter_policy is None:
            for ini_name in ('setup.cfg', '.flake8', 'tox.ini', '.pylintrc'):
                found = _ini_module_policy(cur / ini_name, target)
                if found is not None:
                    linter_policy = found
                    break

        if _has_docs_generator(cur, pyproject_raw):
            has_docs = True

        if (cur / '.git').exists() or cur.parent == cur:
            break
        cur = cur.parent

    if linter_policy == 'required':
        return 'required'
    if has_docs:
        return 'docs'
    if linter_policy == 'ignored' and not _has_sibling_module_docstrings(path):
        return 'ignored'
    if _has_sibling_module_docstrings(path):
        return 'convention'
    return 'unknown'


def _group_comment_blocks(spans: list[tuple[int, int, str]]) -> list[list[tuple[int, str]]]:
    blocks: list[list[tuple[int, str]]] = []
    for lineno, _col, text in spans:
        if blocks and blocks[-1][-1][0] + 1 == lineno:
            blocks[-1].append((lineno, text))
        else:
            blocks.append([(lineno, text)])
    return blocks


def _scan_lines(
    path: Path,
    indexed_lines: list[tuple[int, str]],
    *,
    is_docstring: bool,
    public_doc: bool,
) -> list[Finding]:
    findings: list[Finding] = []
    texts = [text for _, text in indexed_lines]
    base_severity = 'warning' if public_doc else 'error'

    in_fenced = False
    in_doctest = False
    rest_literal_indent: int | None = None
    doc_section_name: str | None = None
    doc_section_indent: int | None = None

    for idx, (lineno, raw) in enumerate(indexed_lines):
        content = raw if is_docstring else raw.lstrip()[1:] if raw.lstrip().startswith('#') else raw
        stripped = content.strip()
        cur_indent = _indent(content)

        if is_docstring and FENCE_RE.match(content):
            in_fenced = not in_fenced
            continue

        if in_fenced:
            continue

        if is_docstring:
            if rest_literal_indent is not None:
                if stripped and cur_indent <= rest_literal_indent:
                    rest_literal_indent = None
                else:
                    continue

            if stripped.startswith('>>>'):
                in_doctest = True
                continue
            if in_doctest:
                if not stripped:
                    in_doctest = False
                continue

            if doc_section_indent is not None and stripped and cur_indent <= doc_section_indent:
                doc_section_name = None
                doc_section_indent = None

            if DOC_SECTION_HEADER_RE.match(content):
                doc_section_name = stripped.rstrip(':').strip().lower()
                doc_section_indent = cur_indent
                continue

            if (
                NUMPY_SECTION_NAME_RE.match(content)
                and idx + 1 < len(texts)
                and NUMPY_UNDERLINE_RE.match(texts[idx + 1])
            ):
                doc_section_name = stripped.lower()
                doc_section_indent = cur_indent
                continue

            if doc_section_name in EXAMPLE_SECTIONS and doc_section_indent is not None:
                continue

            if stripped.endswith('::') and not REST_DIRECTIVE_RE.match(content):
                rest_literal_indent = cur_indent
                continue

            if REST_DIRECTIVE_RE.match(content):
                rest_literal_indent = cur_indent
                continue

            if REST_OPTION_RE.match(content):
                continue

        # Проверяем неудобные символы до снятия технических фрагментов.
        bad = sorted({ch for ch in raw if ch in AWKWARD})
        if bad:
            names = ', '.join(
                f'{ch!r} ({unicodedata.name(ch, "?")})' if ch != '\u00a0'
                else 'неразрывный пробел' for ch in bad
            )
            findings.append(Finding(
                path=path,
                lineno=lineno,
                kind='awkward_chars',
                message=f'символы: {names}',
                severity=base_severity,
                public_doc=public_doc,
                awkward=True,
            ))

        if not stripped:
            continue

        if not is_docstring and TOOL_DIRECTIVE_RE.match(stripped):
            continue

        prose_part = content
        if is_docstring:
            if SPHINX_FIELD_RE.match(prose_part):
                prose_part = SPHINX_FIELD_RE.sub('', prose_part, count=1)
            elif doc_section_name in ENTRY_SECTIONS and doc_section_indent is not None:
                if DOC_ENTRY_PREFIX_RE.match(prose_part):
                    prose_part = DOC_ENTRY_PREFIX_RE.sub('', prose_part, count=1)
                elif NUMPY_PARAM_RE.match(prose_part):
                    continue

        cleaned = strip_technical(prose_part)
        if ';' in cleaned:
            findings.append(Finding(
                path=path,
                lineno=lineno,
                kind='semicolon',
                message=f'точка с запятой  "{raw.strip()[:64]}"',
                severity=base_severity,
                public_doc=public_doc,
            ))

        if ':' in cleaned:
            if INLINE_NUMBERED_LIST_RE.search(prose_part):
                continue
            block_texts = (
                texts if is_docstring
                else [t.lstrip()[1:] if t.lstrip().startswith('#') else t for t in texts]
            )
            if _is_list_introducer(block_texts, idx, is_docstring=is_docstring):
                continue
            findings.append(Finding(
                path=path,
                lineno=lineno,
                kind='prose_colon',
                message=f'двоеточие прозой  "{raw.strip()[:64]}"',
                severity=base_severity,
                public_doc=public_doc,
            ))

    return findings


def scan_file(path: Path) -> list[Finding]:
    """Сканирует файл и возвращает структурированный список замечаний."""
    src = path.read_text(encoding='utf-8')
    findings: list[Finding] = []

    entries = docstring_entries(src)
    for node, owner in entries:
        text = node.value
        public_doc = is_public_doc_owner(owner)

        if isinstance(owner, ast.Module):
            policy = module_docstring_policy(path)
            non_empty = [line for line in text.splitlines() if line.strip()]
            if policy == 'required':
                if len(non_empty) > 1:
                    findings.append(Finding(
                        path=path,
                        lineno=node.lineno,
                        kind='module_header',
                        message='шапка модуля - линтер требует докстринг модуля, оставь одну строку',
                        severity='warning',
                    ))
            elif policy == 'ignored':
                findings.append(Finding(
                    path=path,
                    lineno=node.lineno,
                    kind='module_header',
                    message='шапка модуля - по правилам убирается',
                    severity='error',
                ))
            else:
                findings.append(Finding(
                    path=path,
                    lineno=node.lineno,
                    kind='module_header',
                    message='шапка модуля - по правилам убирается, если не требуется линтером или документацией проекта',
                    severity='warning',
                ))

        first_offset, first = next(
            ((off, ln.strip()) for off, ln in enumerate(text.splitlines()) if ln.strip()),
            (0, ''),
        )
        if is_imperative_first_line(first):
            findings.append(Finding(
                path=path,
                lineno=node.lineno + first_offset,
                kind='imperative',
                message=f'повелительное наклонение  "{first[:64]}"',
                severity='warning' if public_doc else 'error',
                public_doc=public_doc,
            ))

        doc_lines = [(node.lineno + offset, line) for offset, line in enumerate(text.splitlines())]
        findings.extend(_scan_lines(path, doc_lines, is_docstring=True, public_doc=public_doc))

    for block in _group_comment_blocks(comment_spans(src)):
        findings.extend(_scan_lines(path, block, is_docstring=False, public_doc=False))

    return findings


def report(path: Path) -> list[str]:
    """Собирает нарушения по одному файлу в строковом формате."""
    return [item.format() for item in scan_file(path)]


def main() -> int:
    """Печатает найденные нарушения и отдает код возврата."""
    files = targets(sys.argv[1:])
    if not files:
        print('нечего проверять')
        return 0
    total = 0
    for path in files:
        found = report(path)
        if found:
            print(f'\n--- {path}')
            for line in found:
                print(f'  {line}')
            total += len(found)
    print(f'\nвсего нарушений: {total} в {len(files)} файлах')
    return 1 if total else 0


if __name__ == '__main__':
    raise SystemExit(main())
