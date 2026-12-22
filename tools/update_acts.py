#!/usr/bin/env python3
"""Пересобирает тексты актов набора (plugins/kz-law/acts) по каталогу и проверяет их.

  python3 tools/update_acts.py                    все акты каталога (скачивает с паузами)
  python3 tools/update_acts.py mfo tax            только эти id
  python3 tools/update_acts.py --html-dir DIR     брать уже скачанные страницы DIR/<код>.html
  python3 tools/update_acts.py --pause 150        пауза между скачиваниями, с (зеркало ограничивает частоту)
  python3 tools/update_acts.py --readme           только обновить таблицу актов в README

Для каждого акта печатает: редакцию, статус на зеркале, полное название (сверить с каталогом),
число статей и пропуски в нумерации. Пропуски надо просмотреть глазами: обычно это исключённые статьи.
Строки каталога с пометкой «не в наборе» пропускаются. Акты, чей текст взят из prg.kz (tools/import_prg.py),
перекачиваются с зеркала, только если их id названы явно.
"""
import importlib.util
import pathlib
import re
import sys
import time

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "plugins" / "kz-law" / "scripts" / "kzlaw.py"
spec = importlib.util.spec_from_file_location("kzlaw", SCRIPT)
kzlaw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kzlaw)


def numbering_report(body: str) -> str:
    numbers = {int(m.group(1)) for m in re.finditer(r"(?m)^Статья (\d+)\.(?: |$)", body)}
    if not numbers:
        points = len(re.findall(r"(?m)^\d+(?:-\d+)*\. ", body))
        return f"статей нет, пунктов {points}"
    low = 406 if min(numbers) >= 406 else 1  # Особенная часть ГК продолжает нумерацию Общей
    missing = [n for n in range(low, max(numbers) + 1) if n not in numbers]
    gaps = f"пропуски {len(missing)}: {missing[:12]}{'…' if len(missing) > 12 else ''}" if missing else "без пропусков"
    return f"статей {len(numbers)} (до {max(numbers)}), {gaps}"


def suspicious_lines(body: str) -> list:
    found = []
    for line in body.split("\n\n"):
        if re.match(r"^(Глава|Раздел|Параграф).*\sСтатья \d+", line) and len(line) < 300:
            found.append(line[:100])
        if re.match(r"^[CСc]т[аa]тья\d", line) or re.match(r"^Cтатья", line):
            found.append(line[:100])
    return found


def main(arguments: list) -> None:
    html_directory = None
    pause = 150
    ids = []
    iterator = iter(arguments)
    for argument in iterator:
        if argument == "--html-dir":
            html_directory = pathlib.Path(next(iterator))
        elif argument == "--pause":
            pause = int(next(iterator))
        else:
            ids.append(argument)
    rows = [r for r in kzlaw.read_catalog() if not r["note"].startswith("не в наборе")]
    if ids:
        rows = [r for r in rows if r["id"] in ids]
    else:
        for row in [r for r in rows if from_prg(r)]:
            print(f"{row['id']:20} {row['code']:12} текст из prg.kz, пропущен: обновить через import_prg.py или назвать id явно")
        rows = [r for r in rows if not from_prg(r)]
    kzlaw.ACTS_DIRECTORY.mkdir(parents=True, exist_ok=True)
    downloaded_before = False
    for row in rows:
        page = None
        local = html_directory / f"{row['code']}.html" if html_directory else None
        if local and local.exists():
            page = local.read_text(encoding="utf-8", errors="replace")
        else:
            if downloaded_before:
                time.sleep(pause)
            page = kzlaw.download(row["code"])
            downloaded_before = True
        if page is None or not kzlaw.page_has_text(page):
            print(f"{row['id']:20} {row['code']:12} НЕТ ТЕКСТА — проверить код")
            continue
        text = kzlaw.render_act(row["code"], page, act_id=row["id"], short_title=row["title"])
        (kzlaw.ACTS_DIRECTORY / f"{row['id']}.md").write_text(text, encoding="utf-8")
        fields = dict(re.findall(r"(?m)^(\w+): (.*)$", text.split("---", 2)[1]))
        body = text.split("---", 2)[2]
        repealed = "  УТРАТИЛ СИЛУ" if fields.get("repealed") == "да" else ""
        repealed += "  ЕСТЬ НОВЕЕ (freshness.tsv)" if kzlaw.newer_redaction(fields) else ""
        print(f"{row['id']:20} {row['code']:12} ред. {fields.get('redaction', '—'):24} [{fields.get('status', '—')}]{repealed}")
        print(f"{'':33} {fields.get('full_title', '')[:200]}")
        print(f"{'':33} {numbering_report(body)}")
        for line in suspicious_lines(body):
            print(f"{'':33} ! {line}")


def from_prg(row: dict) -> bool:
    path = kzlaw.ACTS_DIRECTORY / f"{row['id']}.md"
    return path.exists() and "prg.kz" in kzlaw.header_fields(path).get("source", "")


def freshness_rows() -> dict:
    """Код акта -> строка freshness.tsv."""
    rows = {}
    for line in kzlaw.FRESHNESS_PATH.read_text(encoding="utf-8").splitlines()[1:]:
        act_id, code, newest, checked_on, checked_with, same_as, amended_by = (line.split("\t") + [""] * 7)[:7]
        rows[code] = {"newest": newest, "same_as": same_as, "amended_by": amended_by}
    return rows


WORDS = {
    "ru": {"header": "| id | Акт | Редакция в тексте | Сверка с prg.kz |", "title": "title", "same": "совпадает",
           "newer": "есть новее: {}", "prg": "текст из prg.kz", "dated": " (в prg.kz датирована {})", "amended": "; правки в ",
           "none": "изменений не вносилось", "missing": "Есть в каталоге, текст скачивается командой `get <id>`: "},
    "en": {"header": "| id | Act | Version in the text | Check against prg.kz |", "title": "title_en", "same": "up to date",
           "newer": "newer version: {}", "prg": "text from prg.kz", "dated": " (dated {} in prg.kz)", "amended": "; amendments in ",
           "none": "never amended", "missing": "In the catalog, download with `get <id>`: "},
}
READMES = {"ru": "README.md", "en": "README.en.md"}


def readme_table(language: str = "ru") -> str:
    words = WORDS[language]
    lines = [words["header"], "| --- | --- | --- | --- |"]
    for row in kzlaw.read_catalog():
        path = kzlaw.ACTS_DIRECTORY / f"{row['id']}.md"
        if not path.exists():
            continue
        fields = kzlaw.header_fields(path)
        warning = kzlaw.newer_redaction(fields)
        newest = re.search(r"редакция от (\d\d\.\d\d\.\d{4})", warning)
        check = words["newer"].format(newest.group(1)) if newest else words["same"]
        if "prg.kz" in fields.get("source", ""):
            check = words["prg"]
        freshness = freshness_rows().get(fields.get("code"), {})
        if not newest and freshness.get("same_as"):
            check += words["dated"].format(freshness["newest"])
        if newest and freshness.get("amended_by"):
            check += words["amended"] + ", ".join(f"`{a}`" for a in freshness["amended_by"].split(","))
        redaction = fields.get("redaction", "—")
        redaction = words["none"] if redaction == "изменений не вносилось" else redaction
        lines.append(f"| `{row['id']}` | {row[words['title']] or row['title']} | {redaction} | {check} |")
    missing = [row["id"] for row in kzlaw.read_catalog() if not (kzlaw.ACTS_DIRECTORY / f"{row['id']}.md").exists()]
    if missing:
        lines.append("")
        lines.append(words["missing"] + ", ".join(f"`{m}`" for m in missing) + ".")
    return "\n".join(lines)


def update_readme() -> None:
    start, end = "<!-- ACTS -->", "<!-- /ACTS -->"
    for language, name in READMES.items():
        readme = ROOT / name
        if not readme.exists():
            continue
        text = readme.read_text(encoding="utf-8")
        if end not in text:
            text = text.replace(start, f"{start}\n{end}")
        head, rest = text.split(start, 1)
        tail = rest.split(end, 1)[1]
        readme.write_text(f"{head}{start}\n{readme_table(language)}\n{end}{tail}", encoding="utf-8")


if __name__ == "__main__":
    if sys.argv[1:] == ["--readme"]:
        update_readme()
    else:
        main(sys.argv[1:])
        update_readme()
