#!/usr/bin/env python3
"""kzlaw — тексты нормативных актов Республики Казахстан для ответа по норме, а не по памяти.

Команды:
  kzlaw.py list                          все акты: из набора и скачанные в кэш
  kzlaw.py catalog <слова>               найти акт в каталоге по названию или теме
  kzlaw.py art <акт> <номер>             статья (или пункт, если акт разбит на пункты)
  kzlaw.py find <акт|--all> <фраза>      абзацы с фразой; --all — по всем актам
  kzlaw.py get <код adilet>              скачать акт в кэш
  kzlaw.py get --law <год> <номер>       закон по году и номеру: get --law 2026 256-VIII
  kzlaw.py get --reg <год> <номер>       приказ или постановление по номеру госрегистрации в Минюсте

<акт> — id из каталога (mfo, tax, koap…) или код adilet (Z1200000056).
Добавьте --refresh к get, чтобы скачать заново. Кэш: ~/.cache/kz-law (или $KZ_LAW_CACHE).

Скрипт работает и без структуры плагина: если рядом с ним лежит catalog.tsv, акты читаются
из файлов *.md в той же папке, в том числе из сборных (несколько актов в одном файле).
Так он запускается, например, в песочнице ChatGPT: python3 /mnt/data/kzlaw.py art mfo 3-2
"""
import datetime
import html
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
FLAT = (HERE / "catalog.tsv").exists()
PACKAGE = HERE if FLAT else HERE.parent
ACTS_DIRECTORY = PACKAGE / "acts"
CATALOG_PATH = PACKAGE / "catalog.tsv"
FRESHNESS_PATH = PACKAGE / "freshness.tsv"
CACHE_DIRECTORY = pathlib.Path(os.environ.get("KZ_LAW_CACHE", "~/.cache/kz-law")).expanduser()

MIRROR_URL = "https://zakon.uchet.kz/rus/docs/{code}"
OFFICIAL_URL = "https://adilet.zan.kz/rus/docs/{code}"
USER_AGENT = "Mozilla/5.0 (kz-law)"
RETRY_PAUSES_SECONDS = (30, 60, 120)
FRESH_DAYS = 7
MAXIMUM_FIND_RESULTS = 30
MAXIMUM_FIND_RESULTS_PER_ACT = 5
MAXIMUM_PARAGRAPH_CHARACTERS = 700

ACT_CODE = re.compile(r"^[A-Z][0-9]{9,10}_?$")
BLOCK_END = re.compile(r"(?i)<\s*(br\s*/?|/p|/h[1-6]|/td|/tr|/li|/div|/table|/article)\s*>")
BLOCK_START = re.compile(r"(?i)<\s*(p|h[1-6]|td|tr|li|div|table)(\s[^>]*)?>")
STRUCTURE_HEADING = re.compile(r"^(Глава|ГЛАВА|Раздел|РАЗДЕЛ|Параграф|ПАРАГРАФ|Подраздел) ")
ARTICLE_HEADING = re.compile(r"(?m)^Статья (\d+(?:-\d+)*)\.(?: |$)")
BARE_STRUCTURE = re.compile(r"^(?:Глава|ГЛАВА|Раздел|РАЗДЕЛ|Параграф|ПАРАГРАФ|Подраздел) [IVXLC\d]+(?:-\d+)?\.?$")
POINT_START = re.compile(r"(?m)^(\d+(?:-\d+)*)\. ")
GLUED_HEADINGS = re.compile(r"^(?P<structure>(?:Глава|ГЛАВА|Раздел|РАЗДЕЛ|Параграф|ПАРАГРАФ) .*?)\s+(?P<article>Статья \d+(?:-\d+)*\. .*)$")
FOOTNOTE_PREFIXES = ("Сноска", "Примечание ИЗПИ", "Примечание РЦПИ")


# ---------- текст акта со страницы зеркала ----------

def page_has_text(page: str) -> bool:
    start = page.find('itemprop="articleBody"')
    return start >= 0 and "<article>" in page[start:] and "</article>" in page[start:]


def clean_inline(fragment: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", "", fragment)).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def normalize_line(line: str) -> list:
    # Опечатки источника: латинская «C» в «Статья», «Статья 1.Текст», «Статья 2 Текст».
    line = re.sub(r"^[CС][тt][аa]тья (?=\d)", "Статья ", line)
    line = re.sub(r"^Статья (\d+(?:-\d+)*)(?:\.\s*|\s+)(?=[А-ЯЁA-Z«\"(])", r"Статья \1. ", line)
    # Статья без заголовка, как в Конституции: «Статья 1».
    line = re.sub(r"^Статья (\d+(?:-\d+)*)\.?$", r"Статья \1.", line)
    # Заголовок главы и статьи в одной строке: «Глава 4. Сделки Статья 147. Понятие сделки».
    glued = GLUED_HEADINGS.match(line)
    if glued:
        return [glued.group("structure"), glued.group("article")]
    return [line]


def page_to_text(page: str) -> str:
    start = page.find('itemprop="articleBody"')
    body = page[start:]
    fragment = body[body.find("<article>") + len("<article>"):body.find("</article>")]
    fragment = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", "", fragment)
    fragment = BLOCK_START.sub("\n", BLOCK_END.sub("\n", fragment))
    fragment = html.unescape(re.sub(r"<[^>]+>", "", fragment)).replace("\xa0", " ")
    lines = []
    for raw_line in fragment.split("\n"):
        line = re.sub(r"[ \t\r]+", " ", raw_line).strip()
        if not line:
            continue
        for part in normalize_line(line):
            # «Раздел II» и его название отдельной строкой: склеить в один заголовок.
            if lines and BARE_STRUCTURE.match(lines[-1]) and not part.startswith("Статья "):
                lines[-1] = f"{lines[-1].rstrip('.')}. {part}"
            else:
                lines.append(part)
    return "\n\n".join(lines) + "\n"


def page_card(page: str) -> dict:
    name = re.search(r'<h1 itemprop="name">(.*?)</h1>', page, re.S)
    description = re.search(r'<h4 itemprop="description">(.*?)</h4>', page, re.S)
    redaction = re.search(r"с изменениями на: (\d\d\.\d\d\.\d{4})", page)
    status = re.search(r'<span class="text-\w+ text-uc[^"]*">([^<]+)</span>', page)
    return {
        "name": clean_inline(name.group(1)) if name else "",
        "description": clean_inline(description.group(1)).rstrip(".") if description else "",
        "redaction": redaction.group(1) if redaction else "",
        "status": clean_inline(status.group(1)) if status else "",
    }


def is_repealed(card: dict, text: str) -> bool:
    return "утрат" in card["status"].lower() or "утратил силу" in text[:3000].lower()


def render_act(code: str, page: str, act_id: str = "", short_title: str = "", retrieved: "datetime.date | None" = None) -> str:
    card = page_card(page)
    text = page_to_text(page)
    retrieved = retrieved or datetime.date.today()
    full_title = f"{card['description']} «{card['name']}»" if card["description"] else card["name"]
    fields = [
        ("id", act_id or code),
        ("code", code),
        ("title", short_title or card["name"]),
        ("full_title", full_title),
        ("redaction", card["redaction"] or "изменений не вносилось"),
        ("status", card["status"]),
        ("repealed", "да" if is_repealed(card, text) else "нет"),
        ("source", MIRROR_URL.format(code=code)),
        ("official", OFFICIAL_URL.format(code=code)),
        ("retrieved", retrieved.isoformat()),
    ]
    header = "---\n" + "".join(f"{key}: {value}\n" for key, value in fields if value) + "---\n\n"
    return header + text


# ---------- скачивание ----------

def download(code: str) -> "str | None":
    request = urllib.request.Request(MIRROR_URL.format(code=code), headers={"User-Agent": USER_AGENT})
    for pause in (0,) + RETRY_PAUSES_SECONDS:
        if pause:
            print(f"Зеркало ограничило запросы (429), жду {pause} с…", file=sys.stderr)
            time.sleep(pause)
        try:
            with urllib.request.urlopen(request, timeout=300) as response:
                page = response.read().decode("utf-8", errors="replace")
                return page if page_has_text(page) else None
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            if error.code != 429:
                sys.exit(f"Зеркало ответило {error.code} на {code}.")
        except urllib.error.URLError as error:
            sys.exit(f"Зеркало недоступно: {error.reason}.")
    sys.exit("Зеркало не отвечает (429). Повторите через 15 минут или откройте акт на adilet.zan.kz.")


def candidate_codes(letter: str, year: str, number: str) -> list:
    # Законы до 2010 года включительно: 7 цифр номера и «_» (Z950002198_), позже — 8 цифр (Z1200000056).
    digits = re.match(r"\d+", number.strip())
    if not (year.isdigit() and len(year) == 4 and digits):
        sys.exit("Нужны год из четырёх цифр и номер, например: --law 2026 256-VIII или --reg 2026 38505.")
    short_year, value = year[2:], int(digits.group(0))
    old_style, new_style = f"{letter}{short_year}{value:07d}_", f"{letter}{short_year}{value:08d}"
    return [old_style, new_style] if int(year) <= 2010 else [new_style, old_style]


def fetch_to_cache(code: str, refresh: bool) -> "pathlib.Path | None":
    path = CACHE_DIRECTORY / f"{code}.md"
    if path.exists() and not refresh and time.time() - path.stat().st_mtime < FRESH_DAYS * 86400:
        return path
    page = download(code)
    if page is None:
        return None
    CACHE_DIRECTORY.mkdir(parents=True, exist_ok=True)
    path.write_text(render_act(code, page), encoding="utf-8")
    return path


# ---------- каталог и поиск акта ----------

def read_catalog() -> list:
    rows = []
    for line in CATALOG_PATH.read_text(encoding="utf-8").splitlines()[1:]:
        if line.strip():
            act_id, code, kind, title, keywords, note, title_en = (line.split("\t") + [""] * 7)[:7]
            rows.append({"id": act_id, "code": code, "kind": kind, "title": title, "keywords": keywords, "note": note,
                         "title_en": title_en})
    return rows


def header_fields(path: pathlib.Path) -> dict:
    head = path.read_text(encoding="utf-8").split("---", 2)[1]
    return dict(re.findall(r"(?m)^(\w+): (.*)$", head))


def date_key(value: str) -> tuple:
    found = re.match(r"^(\d\d)\.(\d\d)\.(\d{4})$", value.strip())
    return (int(found.group(3)), int(found.group(2)), int(found.group(1))) if found else (0, 0, 0)


def newer_redaction(fields: dict) -> str:
    """Предупреждение, если в справочной системе есть редакция новее, чем в тексте; иначе пустая строка.

    same_as — дата той же редакции на зеркале, если зеркало и справочная система датируют её по-разному.
    amended_by — id изменяющих законов из каталога, где есть правки, которых нет в тексте.
    """
    if not FRESHNESS_PATH.exists():
        return ""
    for line in FRESHNESS_PATH.read_text(encoding="utf-8").splitlines()[1:]:
        act_id, code, newest, checked_on, checked_with, same_as, amended_by = (line.split("\t") + [""] * 7)[:7]
        if code == fields.get("code") and date_key(same_as or newest) > date_key(fields.get("redaction", "")):
            warning = (f"ВНИМАНИЕ: в тексте редакция {fields.get('redaction', '—')}, а в {checked_with} на {checked_on} "
                       f"есть редакция от {newest}. Последних изменений в этом тексте нет")
            titles = {row["id"]: row["title"] for row in read_catalog()}
            amendments = [f"«{titles.get(a, a)}» ({a})" for a in amended_by.split(",") if a.strip()]
            if amendments:
                return (f"{warning}. Они есть в изменяющем законе {', '.join(amendments)}: найдите в нём пункт "
                        f"об этом акте и примените правки к норме. Если правок к нужной статье там нет, сверьте норму на adilet.zan.kz "
                        f"или в {checked_with}.")
            return f"{warning}: сверьте норму на adilet.zan.kz или в {checked_with}, прежде чем на неё опираться."
    return ""


_FLAT_ACTS: dict = {}


def flat_acts() -> dict:
    """Акты из файлов *.md рядом со скриптом; в одном файле может лежать несколько актов подряд."""
    if FLAT and not _FLAT_ACTS:
        for path in sorted(HERE.glob("*.md")):
            text = path.read_text(encoding="utf-8", errors="replace")
            starts = [m.start() for m in re.finditer(r"(?m)^---\nid: ", text)]
            for index, start in enumerate(starts):
                chunk = text[start:starts[index + 1] if index + 1 < len(starts) else len(text)]
                fields = dict(re.findall(r"(?m)^(\w+): (.*)$", chunk.split("---", 2)[1]))
                _FLAT_ACTS[fields.get("id", "")] = chunk
                _FLAT_ACTS[fields.get("code", "")] = chunk
    return _FLAT_ACTS


def act_source(act: str) -> tuple:
    """(где лежит: «набор» или «кэш», текст акта с шапкой) или (None, None).

    Если акт есть и в кэше, и в наборе, берётся текст с более поздней редакцией; при равных — кэш.
    """
    row = next((r for r in read_catalog() if r["id"] == act or r["code"] == act.upper()), None)
    code = row["code"] if row else act.upper()
    found = []
    cached = CACHE_DIRECTORY / f"{code}.md"
    if cached.exists():
        found.append(("кэш", cached.read_text(encoding="utf-8")))
    if row and (ACTS_DIRECTORY / f"{row['id']}.md").exists():
        found.append(("набор", (ACTS_DIRECTORY / f"{row['id']}.md").read_text(encoding="utf-8")))
    else:
        bundled = flat_acts().get(row["id"] if row else code) or flat_acts().get(code)
        if bundled:
            found.append(("набор", bundled))
    if not found:
        return None, None
    return max(found, key=lambda item: date_key(text_fields(item[1]).get("redaction", "")))


def text_fields(text: str) -> dict:
    return dict(re.findall(r"(?m)^(\w+): (.*)$", text.split("---", 2)[1]))


def require_act(act: str) -> tuple:
    where, text = act_source(act)
    if text is None:
        hint = f"Скачайте: {sys.argv[0]} get {act}" if ACT_CODE.match(act.upper()) else f"Найдите id: {sys.argv[0]} catalog <слова>"
        sys.exit(f"Акта «{act}» нет ни в наборе, ни в кэше. {hint}")
    return where, text_fields(text), text.split("---", 2)[2]


def word_stem(word: str) -> str:
    return word.lower().replace("ё", "е")[:5]


# ---------- статьи, пункты, поиск по тексту ----------

def article(body: str, number: str) -> list:
    headers = list(ARTICLE_HEADING.finditer(body))
    found = []
    for index, header in enumerate(headers):
        if header.group(1) == number:
            end = headers[index + 1].start() if index + 1 < len(headers) else len(body)
            found.append(cut_trailing_structure(body[header.start():end]))
    return found


def cut_trailing_structure(fragment: str) -> str:
    # Заголовок следующей главы/раздела относится уже не к статье.
    paragraphs = fragment.strip().split("\n\n")
    while len(paragraphs) > 1 and STRUCTURE_HEADING.match(paragraphs[-1]):
        paragraphs.pop()
    return "\n\n".join(paragraphs)


def points(body: str, number: str) -> list:
    # В приказах и постановлениях пункты нумеруются заново в каждой части (постановление, требования, приложения).
    starts = list(POINT_START.finditer(body))
    found = []
    for index, start in enumerate(starts):
        if start.group(1) == number:
            end = starts[index + 1].start() if index + 1 < len(starts) else len(body)
            section = last_section_title(body[:start.start()])
            found.append((section, cut_trailing_structure(body[start.start():end])))
    return found


def last_section_title(before: str) -> str:
    titles = re.findall(r"(?m)^(Глава \d+[^\n]*|Приложение[^\n]*|[А-ЯЁ][А-ЯЁа-яё ,()-]{10,120}(?:требования|правила|Требования|Правила)[^\n]*)$", before)
    return titles[-1].strip() if titles else "начало документа"


def labelled_paragraphs(body: str):
    by_articles = has_articles(body)
    current = "преамбула" if by_articles else "начало"
    for paragraph in body.split("\n\n"):
        if by_articles:
            header = ARTICLE_HEADING.match(paragraph)
            if header:
                current = f"ст. {header.group(1)}"
        else:
            point = POINT_START.match(paragraph)
            if point:
                current = f"п. {point.group(1)}"
        yield current, paragraph


def has_articles(body: str) -> bool:
    return ARTICLE_HEADING.search(body) is not None


def matches(paragraph: str, words: list) -> bool:
    low = paragraph.lower().replace("ё", "е")
    return all(word in low for word in words)


def shorten(paragraph: str) -> str:
    return paragraph if len(paragraph) <= MAXIMUM_PARAGRAPH_CHARACTERS else paragraph[:MAXIMUM_PARAGRAPH_CHARACTERS] + " …"


# ---------- команды ----------

def command_list() -> None:
    rows = read_catalog()
    for row in rows:
        where, text = act_source(row["id"])
        if text:
            fields = text_fields(text)
            flag = " УТРАТИЛ СИЛУ" if fields.get("repealed") == "да" else ""
            flag += " ЕСТЬ НОВЕЕ" if newer_redaction(fields) else ""
            print(f"{row['id']:20} {row['code']:12} {row['title']}  [ред. {fields.get('redaction', '—')}; {where}]{flag}")
        else:
            print(f"{row['id']:20} {row['code']:12} {row['title']}  [не скачан{'; ' + row['note'] if row['note'] else ''}]")
    known = {row["code"] for row in rows}
    for path in sorted(CACHE_DIRECTORY.glob("*.md")) if CACHE_DIRECTORY.exists() else []:
        if path.stem not in known:
            fields = header_fields(path)
            print(f"{'':20} {path.stem:12} {fields.get('full_title', '')[:150]}  [ред. {fields.get('redaction', '—')}; кэш]")


def command_catalog(words: list) -> None:
    stems = [word_stem(w) for w in words if len(w) > 2]
    if not stems:
        sys.exit("Укажите слова для поиска, например: catalog микрокредит")
    hits = []
    for row in read_catalog():
        haystack = f"{row['id']} {row['title']} {row['title_en']} {row['keywords']}".lower().replace("ё", "е")
        score = sum(stem in haystack for stem in stems)
        if score:
            hits.append((score, row))
    if not hits:
        print("В каталоге не нашлось. Если знаете год и номер закона: get --law <год> <номер>.")
    for _, row in sorted(hits, key=lambda item: -item[0])[:15]:
        bundled = "в наборе" if act_source(row["id"])[1] else "скачать: get " + row["code"]
        print(f"{row['id']:20} {row['code']:12} {row['title']}  [{bundled}]{'  ' + row['note'] if row['note'] else ''}")


def command_art(act: str, number: str) -> None:
    path, fields, body = require_act(act)
    print(f"{fields.get('full_title', fields.get('title', act))} — редакция {fields.get('redaction', '—')}")
    if fields.get("repealed") == "да":
        print("ВНИМАНИЕ: акт утратил силу или утрачивает её частями.")
    if newer_redaction(fields):
        print(newer_redaction(fields))
    if has_articles(body):
        found = article(body, number)
        if not found:
            sys.exit(f"Статья {number} не найдена. Список статей: find {act} \"Статья {number.split('-')[0]}\"")
        print()
        print("\n\n=====\n\n".join(found))
    else:
        found = points(body, number)
        if not found:
            sys.exit(f"Пункт {number} не найден.")
        for index, (section, text) in enumerate(found, 1):
            label = f"[пункт {number}, {section}" + (f"; вхождение {index} из {len(found)}]" if len(found) > 1 else "]")
            print(f"\n{label}\n{text}")


def command_find(act: str, words: list) -> None:
    needles = [w.lower().replace("ё", "е") for w in words]
    if not needles:
        sys.exit("Укажите фразу для поиска.")
    if act == "--all":
        targets = [row["id"] for row in read_catalog() if act_source(row["id"])[1]]
        known = {row["code"] for row in read_catalog()}
        targets += [p.stem for p in sorted(CACHE_DIRECTORY.glob("*.md")) if p.stem not in known] if CACHE_DIRECTORY.exists() else []
    else:
        targets = [act]
    shown = 0
    counts = {}
    stale = []
    for target in targets:
        _, fields, body = require_act(target)
        for label, paragraph in labelled_paragraphs(body):
            if paragraph.startswith(FOOTNOTE_PREFIXES) or not matches(paragraph, needles):
                continue
            counts[target] = counts.get(target, 0) + 1
            if counts[target] == 1 and newer_redaction(fields):
                stale.append(target)
            # По всем актам — не больше нескольких абзацев с акта, чтобы первые кодексы не заняли всю выдачу.
            if shown < MAXIMUM_FIND_RESULTS and (act != "--all" or counts[target] <= MAXIMUM_FIND_RESULTS_PER_ACT):
                prefix = f"[{target} {label}]" if act == "--all" else f"[{label}]"
                print(f"{prefix} {shorten(paragraph)}\n")
                shown += 1
    if not counts:
        print("Совпадений нет. Попробуйте другую форму слова (ищется подстрока: «микрокредит» найдёт и «микрокредита»).")
    elif act == "--all":
        print("Совпадений по актам: " + ", ".join(f"{t} {n}" for t, n in counts.items())
              + (". Все совпадения в одном акте: find <акт> <фраза>." if shown < sum(counts.values()) else "."))
    elif shown < sum(counts.values()):
        print(f"… показаны первые {shown} из {sum(counts.values())} совпадений, уточните фразу.")
    print_stale(stale)


def print_stale(targets: list) -> None:
    if targets:
        print(f"ВНИМАНИЕ: у актов {', '.join(targets)} есть более новая редакция, чем в тексте; подробности — в art.")


def command_get(arguments: list) -> None:
    refresh = "--refresh" in arguments
    arguments = [a for a in arguments if a != "--refresh"]
    if arguments and arguments[0] in ("--law", "--reg") and len(arguments) == 3:
        codes = candidate_codes("Z" if arguments[0] == "--law" else "V", arguments[1], arguments[2])
    elif len(arguments) == 1:
        row = next((r for r in read_catalog() if r["id"] == arguments[0]), None)
        codes = [row["code"] if row else arguments[0].strip().upper()]
        if not ACT_CODE.match(codes[0]):
            sys.exit(f"«{arguments[0]}» не похоже на код adilet (Z1200000056, K1500000375, V2600038505).")
    else:
        sys.exit(__doc__)
    for code in codes:
        path = fetch_to_cache(code, refresh)
        if path is None:
            continue
        fields = header_fields(path)
        print(f"{code}: {fields.get('full_title', '')}")
        print(f"Редакция: {fields.get('redaction', '—')}; статус на зеркале: {fields.get('status', '—')}")
        if fields.get("repealed") == "да":
            print("ВНИМАНИЕ: акт утратил силу или утрачивает её частями. Найдите действующий акт, прежде чем цитировать.")
        if newer_redaction(fields):
            print(newer_redaction(fields))
        print(f"Сверьте название с тем, что искали. Читать: {sys.argv[0]} art {code} <номер>")
        return
    sys.exit(f"На зеркале нет акта с кодом {' или '.join(codes)}.")


def main(arguments: list) -> None:
    if not arguments or arguments[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    command, rest = arguments[0], arguments[1:]
    if command == "list":
        command_list()
    elif command == "catalog":
        command_catalog(rest)
    elif command == "art" and len(rest) == 2:
        command_art(rest[0], rest[1])
    elif command == "find" and len(rest) >= 2:
        command_find(rest[0], rest[1:])
    elif command == "get":
        command_get(rest)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
