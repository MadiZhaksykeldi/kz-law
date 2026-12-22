#!/usr/bin/env python3
"""MCP-сервер kz-law: команды kzlaw.py как инструменты для ИИ-клиентов (Claude Desktop, Cursor, Codex, Gemini CLI…).

  python3 kzlaw_mcp.py        сервер stdio: его запускает сам клиент, настройка — в README, раздел «MCP»

Python 3.9+, без зависимостей. Протокол: JSON-RPC 2.0, одно сообщение на строку в stdin/stdout.
Всё, что не ответ клиенту, пишется в stderr.
"""
import contextlib
import importlib.util
import io
import json
import pathlib
import sys

sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("kzlaw", HERE / "kzlaw.py")
kzlaw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kzlaw)

SERVER_INFO = {"name": "kz-law", "version": "0.2.0"}
PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
# Клиенты ждут ответа на вызов около минуты, поэтому при 429 зеркала ждём один раз и недолго.
kzlaw.RETRY_PAUSES_SECONDS = (15,)
SKILLS = {"general": HERE.parent / "skills" / "kz-law" / "SKILL.md", "mfo": HERE.parent / "skills" / "kz-mfo" / "SKILL.md"}
COMMAND_NAMES = ("В текстах и подсказках инструментов команды kzlaw.py соответствуют инструментам: catalog — kz_law_catalog, "
                 "art — kz_law_article, find — kz_law_find (find --all — без act), get — kz_law_get, list — kz_law_list.")

INSTRUCTIONS = (
    "kz-law — тексты нормативных актов Республики Казахстан. На вопрос о праве РК отвечай по тексту акта, а не по памяти. "
    "Перед первым ответом прочитай правила: kz_law_rules (general; для микрофинансов ещё mfo). "
    "Порядок: найди акт (kz_law_catalog или kz_law_find без act), открой статью целиком (kz_law_article), цитируй дословно. "
    "Ответ: вывод; норма — акт, статья, пункт и точная цитата; что делать; в конце — редакция акта из первой строки вывода "
    "kz_law_article и что это не юридическая консультация. Если вывод содержит «ВНИМАНИЕ», скажи, что в тексте может не быть "
    "последних изменений, и предложи сверить норму на adilet.zan.kz. " + COMMAND_NAMES
)

READ_ONLY = {"readOnlyHint": True, "openWorldHint": False}
TOOLS = [
    {
        "name": "kz_law_catalog",
        "title": "Найти акт РК в каталоге",
        "description": "Ищет акт в каталоге по теме или названию и возвращает его id, код adilet и есть ли текст в наборе. "
                       "Слова — основы, на русском: «микрокредит», «коллектор», «штраф».",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Слова для поиска через пробел, например «персональные данные»."}},
            "required": ["query"],
        },
        "annotations": READ_ONLY,
    },
    {
        "name": "kz_law_article",
        "title": "Открыть статью или пункт акта РК",
        "description": "Печатает статью целиком (у постановлений и приказов — пункт во всех частях документа) с полным названием "
                       "акта и датой редакции в первой строке. Если есть более новая редакция, чем в тексте, добавляет строку «ВНИМАНИЕ».",
        "inputSchema": {
            "type": "object",
            "properties": {
                "act": {"type": "string", "description": "id из каталога (mfo, koap, tax, civil-special…) или код adilet (Z1200000056)."},
                "number": {"type": "string", "description": "Номер статьи или пункта: «5», «3-2», «77-1»."},
            },
            "required": ["act", "number"],
        },
        "annotations": READ_ONLY,
    },
    {
        "name": "kz_law_find",
        "title": "Найти абзацы с фразой",
        "description": "Абзацы, где есть все слова фразы (поиск по подстроке, регистр не важен, поэтому лучше основы слов). "
                       "Без act ищет по всем актам: до 5 абзацев с акта и число совпадений в каждом. Метка перед абзацем — статья или пункт.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "phrase": {"type": "string", "description": "Слова через пробел, например «исполнительной надписи»."},
                "act": {"type": "string", "description": "id или код adilet; не указывать, чтобы искать по всем актам."},
            },
            "required": ["phrase"],
        },
        "annotations": READ_ONLY,
    },
    {
        "name": "kz_law_get",
        "title": "Скачать акт РК, которого нет в наборе",
        "description": "Скачивает акт с зеркала adilet в кэш (~/.cache/kz-law): по id или коду adilet либо по году и номеру закона "
                       "(kind=law, number «256-VIII») или постановления/приказа (kind=reg, number — номер госрегистрации в Минюсте). "
                       "Печатает название и редакцию: сверь название с тем, что искал. Зеркало ограничивает частоту запросов.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "act": {"type": "string", "description": "id из каталога или код adilet."},
                "kind": {"type": "string", "enum": ["law", "reg"], "description": "Вместо act: law — закон, reg — подзаконный акт."},
                "year": {"type": "string", "description": "Год принятия, четыре цифры."},
                "number": {"type": "string", "description": "Номер закона («256-VIII») или номер госрегистрации («38505»)."},
                "refresh": {"type": "boolean", "description": "Скачать заново, даже если в кэше есть свежая копия."},
            },
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": True},
    },
    {
        "name": "kz_law_list",
        "title": "Список актов и редакций",
        "description": "Все акты каталога и кэша: id, код adilet, название, дата редакции и где лежит текст.",
        "inputSchema": {"type": "object", "properties": {}},
        "annotations": READ_ONLY,
    },
    {
        "name": "kz_law_rules",
        "title": "Правила ответа по праву РК",
        "description": "Правила ответа и проверки документов (topic=general) и карта тем микрофинансовой деятельности с тем, "
                       "где искать норму (topic=mfo). Прочитай перед первым ответом.",
        "inputSchema": {
            "type": "object",
            "properties": {"topic": {"type": "string", "enum": ["general", "mfo"]}},
            "required": ["topic"],
        },
        "annotations": READ_ONLY,
    },
]


class ToolError(Exception):
    pass


def text_argument(arguments: dict, name: str, required: bool = True) -> str:
    value = arguments.get(name)
    if value is None or (isinstance(value, str) and not value.strip()):
        if required:
            raise ToolError(f"Не указан параметр {name}.")
        return ""
    return str(value).strip()


def rules(topic: str) -> None:
    path = SKILLS.get(topic)
    if path is None or not path.exists():
        raise ToolError("topic: general или mfo.")
    print(COMMAND_NAMES + "\n")
    print(path.read_text(encoding="utf-8").split("---", 2)[2].strip())


def get(arguments: dict) -> None:
    flags = ["--refresh"] if arguments.get("refresh") else []
    if text_argument(arguments, "act", required=False):
        kzlaw.command_get([text_argument(arguments, "act")] + flags)
    elif arguments.get("kind") in ("law", "reg"):
        kzlaw.command_get([f"--{arguments['kind']}", text_argument(arguments, "year"), text_argument(arguments, "number")] + flags)
    else:
        raise ToolError("Укажите act или kind, year и number.")


def call_tool(name: str, arguments: dict) -> dict:
    handlers = {
        "kz_law_catalog": lambda: kzlaw.command_catalog(text_argument(arguments, "query").split()),
        "kz_law_article": lambda: kzlaw.command_art(text_argument(arguments, "act"), text_argument(arguments, "number")),
        "kz_law_find": lambda: kzlaw.command_find(text_argument(arguments, "act", required=False) or "--all",
                                                  text_argument(arguments, "phrase").split()),
        "kz_law_get": lambda: get(arguments),
        "kz_law_list": kzlaw.command_list,
        "kz_law_rules": lambda: rules(text_argument(arguments, "topic")),
    }
    output = io.StringIO()
    failure = ""
    try:
        with contextlib.redirect_stdout(output):
            handlers[name]()
    except ToolError as error:
        failure = str(error)
    except SystemExit as error:
        failure = str(error.code) if error.code not in (None, 0) else ""
    except Exception as error:  # ошибка в скрипте не должна ронять сервер
        failure = f"Ошибка kz-law: {type(error).__name__}: {error}"
    text = "\n".join(part for part in (output.getvalue().strip(), failure) if part) or "Пустой ответ."
    return {"content": [{"type": "text", "text": text}], "isError": bool(failure)}


def handle(message: dict) -> "dict | None":
    method, request_id = message.get("method"), message.get("id")
    params = message.get("params") or {}
    if request_id is None:
        return None  # уведомления (initialized, cancelled) ответа не требуют
    if method == "initialize":
        requested = params.get("protocolVersion")
        result = {
            "protocolVersion": requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
            "instructions": INSTRUCTIONS,
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        name = params.get("name")
        if name not in {tool["name"] for tool in TOOLS}:
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32602, "message": f"Unknown tool: {name}"}}
        result = call_tool(name, params.get("arguments") or {})
    else:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def main() -> None:
    sys.argv[0] = "kzlaw.py"
    stdout = sys.stdout.buffer
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            if isinstance(message, list):
                reply = [r for r in (handle(m) for m in message if isinstance(m, dict)) if r] or None
            elif isinstance(message, dict):
                reply = handle(message)
            else:
                reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
        if reply:
            stdout.write((json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8"))
            stdout.flush()


if __name__ == "__main__":
    main()
