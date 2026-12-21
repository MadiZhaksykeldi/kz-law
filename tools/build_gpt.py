#!/usr/bin/env python3
"""Собирает файлы для GPT в ChatGPT (и для любого ИИ, куда можно загрузить файлы).

  python3 tools/build_gpt.py [папка]        по умолчанию ~/Documents/kz-law-gpt

В папке будут:
  instructions.md        текст для поля Instructions (не длиннее 8000 символов)
  knowledge/             файлы для Knowledge: kzlaw.py, catalog.tsv, freshness.tsv и kz-law-acts-NN.md
Тексты актов склеиваются в несколько сборных файлов, чтобы уложиться в лимит числа файлов.
"""
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "kz-law"
MAXIMUM_BUNDLES = 7
INSTRUCTIONS_LIMIT = 8000


def catalog_ids() -> list:
    lines = (PLUGIN / "catalog.tsv").read_text(encoding="utf-8").splitlines()[1:]
    return [line.split("\t")[0] for line in lines if line.strip()]


def bundles(acts: list) -> list:
    total = sum(size for _, size in acts)
    limit = max(max(size for _, size in acts), -(-total // MAXIMUM_BUNDLES))
    while True:
        groups, current, current_size = [], [], 0
        for path, size in acts:
            if current and current_size + size > limit:
                groups.append(current)
                current, current_size = [], 0
            current.append(path)
            current_size += size
        if current:
            groups.append(current)
        if len(groups) <= MAXIMUM_BUNDLES:
            return groups
        limit = int(limit * 1.05) + 1


def main(arguments: list) -> None:
    target = pathlib.Path(arguments[0] if arguments else "~/Documents/kz-law-gpt").expanduser()
    knowledge = target / "knowledge"
    if knowledge.exists():
        shutil.rmtree(knowledge)
    knowledge.mkdir(parents=True)

    instructions = (ROOT / "gpt" / "instructions.md").read_text(encoding="utf-8")
    if len(instructions) > INSTRUCTIONS_LIMIT:
        sys.exit(f"gpt/instructions.md: {len(instructions)} символов, лимит {INSTRUCTIONS_LIMIT}")
    (target / "instructions.md").write_text(instructions, encoding="utf-8")

    for name in ("scripts/kzlaw.py", "catalog.tsv", "freshness.tsv"):
        shutil.copy(PLUGIN / name, knowledge / pathlib.Path(name).name)

    acts = [(PLUGIN / "acts" / f"{i}.md", (PLUGIN / "acts" / f"{i}.md").stat().st_size)
            for i in catalog_ids() if (PLUGIN / "acts" / f"{i}.md").exists()]
    for number, group in enumerate(bundles(acts), 1):
        ids = [path.stem for path in group]
        parts = [f"# kz-law: тексты актов Республики Казахстан, часть {number}\n\nВ файле: {', '.join(ids)}.\n\n"]
        parts += [path.read_text(encoding="utf-8").rstrip("\n") + "\n\n" for path in group]
        (knowledge / f"kz-law-acts-{number:02d}.md").write_text("".join(parts), encoding="utf-8")

    print(f"Instructions: {len(instructions)} символов -> {target / 'instructions.md'}")
    for path in sorted(knowledge.iterdir()):
        print(f"  {path.name:24} {path.stat().st_size / 1_000_000:6.1f} МБ")
    print(f"Файлов для Knowledge: {len(list(knowledge.iterdir()))}")


if __name__ == "__main__":
    main(sys.argv[1:])
