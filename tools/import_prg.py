#!/usr/bin/env python3
"""Кладёт в набор текст акта из справочной системы prg.kz, когда зеркало adilet отстаёт.

  python3 tools/import_prg.py <id> <файл.txt> --redaction 21.10.2026 --doc-id 38259854 [--full-title "…"]

<файл.txt> — текст акта из prg.kz: абзацы через пустую строку в порядке документа, без оглавления.
Служебные пометки prg убираются: история правок («изложен в редакции…», «внесены изменения…»),
отсылки «См. …» и строка «по состоянию на». Отсылки к будущим изменениям («См. изменения в статью N»,
«О внесении изменений см.») и сроков действия («Статья 54 вводится в действие с …») становятся сносками;
сноска к статье ставится сразу после её заголовка.
Шапка берётся из нынешнего файла акта, полное название нового акта — из --full-title.
update_acts.py такие акты не перекачивает с зеркала, пока их id не названы явно.
"""
import datetime
import importlib.util
import pathlib
import re
import sys

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("update_acts", ROOT / "tools" / "update_acts.py")
update_acts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(update_acts)
kzlaw = update_acts.kzlaw

PRG_URL = "https://prg.kz/document/?doc_id={doc_id}"
PRG_DATE = re.compile(r"от \d\d\.\d\d\.\d\d г\b")
OLD_EDITION_LINK = re.compile(r"\s*\(см\. стар\.? ред\.\)")
STRUCTURE = r"(?:ГЛАВА|Глава|ПАРАГРАФ|Параграф|ПОДРАЗДЕЛ|Подраздел|РАЗДЕЛ|Раздел) [\dIVXLC]+(?:-\d+)*\."
NUMBERS = r"\d+(?:-\d+)*[.)]?(?:(?:, | - | – | и )\d+(?:-\d+)*[.)]?)*[.)]"
NORMATIVE_START = re.compile(rf"^(?:{NUMBERS}(?: |$)|Стать[яи] \d+(?:-\d+)*(?:\.|,| -)|(?:ОБЩАЯ|ОСОБЕННАЯ) ЧАСТЬ|{STRUCTURE})")
GLUED_STRUCTURE = re.compile(rf"\s+(?={STRUCTURE} )")
STATE_LINE = re.compile(r"^\(с изменениями(?: и дополнениями)? (?:по состоянию на|от) \d\d\.\d\d\.\d{4} г\.\)$")
CHANGES_LIST = re.compile(r"^(?:См\. о внесении изменений|О внесении изменений см\.):?$")
CHANGES_ITEM = re.compile(r"^Закон РК от \d\d\.\d\d\.\d\d г\. № ")
ARTICLE_CHANGES = re.compile(r"^См\. изменения в статью (\d+(?:-\d+)*) - (.+)$")
CROSS_REFERENCE = re.compile(r"^См\.|\bсм\. (?:Нормативное|Постановление|комментарий)")
ARTICLE_HEADING = re.compile(r"^Статья (\d+(?:-\d+)*)\.(?: |$)")
EFFECT_NOTE = re.compile(r"^(?:(?:Статья|Статьи|Пункт|Пункты|Подпункт|Подпункты|Часть|Абзац|Параграф|Глава|Приложение|Раздел) [^.]{0,120}?\b(?:введен[аоы]?|вводится|вводятся|действует до)\b|Действие [^.]{0,120}? было приостановлено)")
EFFECT_NOTE_ARTICLE = re.compile(r"^Статья (\d+(?:-\d+)*) ")


def split_glued_structure(paragraph: str) -> list:
    if len(paragraph) < 400 and re.match(rf"^(?:(?:ОБЩАЯ|ОСОБЕННАЯ) ЧАСТЬ|{STRUCTURE})", paragraph):
        return GLUED_STRUCTURE.split(paragraph)
    return [paragraph]


def clean(paragraphs: list) -> "tuple[list, dict]":
    kept, dropped, article_notes = [], 0, {}
    index = 0
    while index < len(paragraphs):
        paragraph = OLD_EDITION_LINK.sub("", paragraphs[index])
        index += 1
        if CHANGES_LIST.match(paragraph):
            items = []
            while index < len(paragraphs) and CHANGES_ITEM.match(paragraphs[index]):
                items.append(paragraphs[index].rstrip(";. "))
                index += 1
            kept.append("Сноска. О внесении изменений: " + "; ".join(items) + ".")
            continue
        found = ARTICLE_CHANGES.match(paragraph)
        if found:
            article_notes.setdefault(found.group(1), []).append(f"Изменения в статью {found.group(1)}: {found.group(2).rstrip('. ')}.")
            continue
        if EFFECT_NOTE.match(paragraph) and not PRG_DATE.search(paragraph):
            note = paragraph.rstrip(".") + "."
            article = EFFECT_NOTE_ARTICLE.match(paragraph)
            if article:
                article_notes.setdefault(article.group(1), []).append(note)
            else:
                kept.append(f"Сноска. {note}")
            continue
        if STATE_LINE.match(paragraph) or CROSS_REFERENCE.search(paragraph) or (
                PRG_DATE.search(paragraph) and not NORMATIVE_START.match(paragraph)):
            dropped += 1
            continue
        for part in split_glued_structure(paragraph):
            kept.append(part)
            heading = ARTICLE_HEADING.match(part)
            if heading and heading.group(1) in article_notes:
                kept.extend(f"Сноска. {note}" for note in article_notes.pop(heading.group(1)))
    return kept, {"dropped": dropped, "unplaced": sorted(article_notes)}


def main(arguments: list) -> None:
    options, positional = {}, []
    iterator = iter(arguments)
    for argument in iterator:
        if argument.startswith("--"):
            options[argument[2:]] = next(iterator)
        else:
            positional.append(argument)
    if len(positional) != 2 or "redaction" not in options or "doc-id" not in options:
        sys.exit(__doc__)
    act_id, text_path = positional
    row = next((r for r in kzlaw.read_catalog() if r["id"] == act_id), None)
    if row is None:
        sys.exit(f"В каталоге нет id «{act_id}».")
    act_path = kzlaw.ACTS_DIRECTORY / f"{act_id}.md"
    previous = kzlaw.header_fields(act_path) if act_path.exists() else {}
    full_title = options.get("full-title") or previous.get("full_title")
    if not full_title:
        sys.exit("Акта ещё нет в наборе: укажите --full-title.")
    paragraphs = [p.strip() for p in pathlib.Path(text_path).read_text(encoding="utf-8").split("\n\n") if p.strip()]
    body, report = clean(paragraphs)
    fields = [
        ("id", act_id),
        ("code", row["code"]),
        ("title", row["title"]),
        ("full_title", full_title),
        ("redaction", options["redaction"]),
        ("status", "Действующий"),
        ("repealed", "нет"),
        ("source", PRG_URL.format(doc_id=options["doc-id"])),
        ("official", kzlaw.OFFICIAL_URL.format(code=row["code"])),
        ("retrieved", options.get("retrieved", datetime.date.today().isoformat())),
    ]
    header = "---\n" + "".join(f"{key}: {value}\n" for key, value in fields) + "---\n\n"
    text = "\n\n".join(body) + "\n"
    act_path.write_text(header + text, encoding="utf-8")
    print(f"{act_id:20} {row['code']:12} ред. {options['redaction']}, убрано пометок prg: {report['dropped']}")
    print(f"{'':33} {update_acts.numbering_report(text)}")
    if report["unplaced"]:
        print(f"{'':33} ! не нашлось заголовка для сносок к статьям: {', '.join(report['unplaced'])}")
    for line in update_acts.suspicious_lines(text):
        print(f"{'':33} ! {line}")


if __name__ == "__main__":
    main(sys.argv[1:])
