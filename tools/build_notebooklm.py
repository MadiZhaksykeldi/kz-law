#!/usr/bin/env python3
"""Собирает файлы для блокнота NotebookLM (или любого ИИ, где каждый акт загружается отдельным источником).

  python3 tools/build_notebooklm.py [папка]        по умолчанию ~/Documents/kz-law-notebooklm

В папке будут:
  chat_instructions.txt     текст для настройки чата блокнота
  sources/<название> (<id>).txt   по одному акту на файл; в начале — название, редакция, ссылка на adilet
                                  и предупреждение, если в справочной системе есть редакция новее
"""
import importlib.util
import pathlib
import re
import shutil
import sys

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("kzlaw", ROOT / "plugins" / "kz-law" / "scripts" / "kzlaw.py")
kzlaw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kzlaw)

CHAT_INSTRUCTIONS = (
    "Ты помощник по праву Республики Казахстан. Отвечай только по текстам источников. "
    "Структура ответа: вывод в 1–2 предложениях; норма — акт, статья, пункт и точная цитата; что делать. "
    "Если ответ зависит от фактов, назови их и ответь для каждого варианта. "
    "В конце укажи редакцию акта из начала источника и что это не юридическая консультация. "
    "Если в начале источника есть «ВНИМАНИЕ», скажи, что в тексте может не быть последних изменений, "
    "назови обе даты и предложи сверить норму на adilet.zan.kz или в prg.kz. "
    "Если нормы нет в источниках, так и скажи."
)


def origin(source: str) -> str:
    if "prg.kz" in source:
        return f"из справочной системы prg.kz ({source}), без её служебных пометок"
    return f"с {source} (повторяет adilet.zan.kz)"


def source_text(row: dict, text: str) -> str:
    fields = kzlaw.text_fields(text)
    body = text.split("---", 2)[2].strip()
    lines = [
        fields.get("full_title", row["title"]),
        "",
        f"Редакция: {fields.get('redaction', '—')}. Официальный текст: {fields.get('official', '')}",
        f"Текст снят {fields.get('retrieved', '')} {origin(fields.get('source', ''))}.",
    ]
    if fields.get("repealed") == "да":
        lines.append("ВНИМАНИЕ: акт утратил силу или утрачивает её частями.")
    warning = kzlaw.newer_redaction(fields)
    if warning:
        lines.append(warning)
    return "\n".join(lines) + "\n\n" + body + "\n"


def main(arguments: list) -> None:
    target = pathlib.Path(arguments[0] if arguments else "~/Documents/kz-law-notebooklm").expanduser()
    sources = target / "sources"
    if sources.exists():
        shutil.rmtree(sources)
    sources.mkdir(parents=True)
    (target / "chat_instructions.txt").write_text(CHAT_INSTRUCTIONS + "\n", encoding="utf-8")
    count = 0
    for row in kzlaw.read_catalog():
        path = kzlaw.ACTS_DIRECTORY / f"{row['id']}.md"
        if not path.exists():
            continue
        name = re.sub(r'[\\/:*?"<>|]', " ", row["title"]).strip()
        (sources / f"{name} ({row['id']}).txt").write_text(source_text(row, path.read_text(encoding="utf-8")), encoding="utf-8")
        count += 1
    print(f"Источников: {count} -> {sources}")
    print(f"Настройка чата: {len(CHAT_INSTRUCTIONS)} символов -> {target / 'chat_instructions.txt'}")


if __name__ == "__main__":
    main(sys.argv[1:])
