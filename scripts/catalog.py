"""Rebuild the library index or check the published Markdown links."""

import argparse
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "library"
INDEX = LIBRARY / "README.md"
LINK = re.compile(r"\[([^\]\n]+)\]\(([^)\s]+)\)")
ANCHOR = re.compile(r'<a id="([^"]+)"></a>')
CARD = re.compile(r"\*\*(\d+) · (P[01]) · ([^*]+)\*\* (.+)")


def build_index():
    weeks = []
    entries = []
    seen = set()
    for path in sorted(LIBRARY.glob("[0-9][0-9].md")):
        body = path.read_text(encoding="utf-8")
        title = body.splitlines()[0].removeprefix(f"# Неделя {path.stem}. ")
        week_entries = []
        for line in body.splitlines():
            if not re.match(r"\*\*\d+", line):
                continue
            match = CARD.fullmatch(line)
            if not match:
                raise ValueError(f"{path.name}: неверный формат карточки\n{line}")
            number, priority, kind, description = match.groups()
            label, separator, _ = description.partition(" — ")
            titles = LINK.findall(label)
            if not separator or not titles or not all(url.startswith("https://") for _, url in titles):
                raise ValueError(f"{path.name}: проверьте название и ссылку карточки {number}")
            anchor = f'<a id="r{number}"></a>'
            if int(number) in seen or f"{anchor}\n\n{line}" not in body or body.count(anchor) != 1:
                raise ValueError(f"{path.name}: номер или якорь карточки {number} повторён или неверен")
            seen.add(int(number))
            names = " / ".join(name for name, _ in titles)
            week_entries.append((names, number, priority, kind, path.name))
        if not week_entries:
            raise ValueError(f"{path.name}: нет карточек")
        weeks.append((path, title, len(week_entries)))
        entries.extend(week_entries)

    required = sum(priority == "P0" for _, _, priority, _, _ in entries)
    lines = [
        "# Каталог материалов",
        "",
        f"Всего материалов — {len(entries)}. Основная программа (P0) — {required}, "
        f"углублённое чтение (P1) — {len(entries) - required}. "
        "Номер карточки сохраняется при обновлении ссылки или издания.",
        "",
        "| Тема | Материалов |",
        "| --- | ---: |",
    ]
    for path, title, count in weeks:
        lines.append(f"| [{path.stem}. {title}]({path.name}) | {count} |")
    lines += [
        "",
        "## Алфавитный указатель",
        "",
        "Ссылка ведёт к аннотации и первоисточнику. Для поиска по названию используйте поиск браузера на этой странице.",
        "",
        "| Название | № | Приоритет | Формат |",
        "| --- | ---: | --- | --- |",
    ]
    for names, number, priority, kind, filename in sorted(entries, key=lambda row: row[0].casefold()):
        lines.append(f"| [{names}]({filename}#r{number}) | {number} | {priority} | {kind} |")
    lines += [
        "",
        "[На главную](../README.md) · [Маршруты по ролям](../ROLES.md) · "
        "[Дорожная карта](../ROADMAP.md) · [Источники для мониторинга](monitoring.md)",
    ]
    return "\n".join(lines) + "\n"


def check_links():
    pages = {path: path.read_text(encoding="utf-8") for path in ROOT.rglob("*.md")}
    targets = {}
    for path, body in pages.items():
        ids = set(ANCHOR.findall(body))
        for heading in re.findall(r"^#{1,6}\s+(.+)$", body, re.MULTILINE):
            ids.add(re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-"))
        targets[path] = ids
    for path, body in pages.items():
        for _, url in LINK.findall(body):
            link = urlsplit(url)
            if link.scheme or link.netloc:
                continue
            dest = (path.parent / unquote(link.path)).resolve() if link.path else path
            if dest.is_dir():
                dest = dest / "README.md"
            if not dest.is_file() or (link.fragment and unquote(link.fragment) not in targets.get(dest, set())):
                raise ValueError(f"{path.relative_to(ROOT)}: ссылка не найдена: {url}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="проверить указатель и внутренние ссылки")
    args = parser.parse_args()
    index = build_index()
    if args.check:
        if not INDEX.exists() or INDEX.read_text(encoding="utf-8") != index:
            raise SystemExit("Обновите указатель командой python3 scripts/catalog.py")
        check_links()
        print("Указатель и внутренние ссылки проверены.")
    else:
        INDEX.write_text(index, encoding="utf-8")


if __name__ == "__main__":
    main()
