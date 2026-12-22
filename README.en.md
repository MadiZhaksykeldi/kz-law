[Русский](README.md) · **English**

# kz-law

Texts of the laws of the Republic of Kazakhstan and a tool for AI assistants: a Claude Code plugin, an MCP server for Claude Desktop, Cursor, Codex and other clients, files for NotebookLM and a custom GPT in ChatGPT, and rules for other agents. The assistant answers questions about Kazakhstan law from the text of the act, not from memory. A script opens the right article, the assistant quotes it and names the version of the act it used.

The catalog covers the Constitution, the codes in force, key business laws, financial market laws and microfinance (MFO) regulation. The acts whose texts are already in the repository are listed in the table below. Any other act can be downloaded by its adilet code or by the year and number of the law.

The act texts are in Russian. You can ask questions in English: the assistant answers in the language of the question and quotes the act in Russian, as in the text.

## Installation

In Claude Code:

```
/plugin marketplace add MadiZhaksykeldi/kz-law
/plugin install kz-law@kz-law
```

Restart Claude Code. You need `python3` (3.9 or newer); no third-party packages.

## How to use

Just ask a question: "Can a collector call a debtor on Saturday?", "What is the fine for working without a cash register?", "Check this microcredit agreement against Kazakhstan law". The skills switch on by themselves:

- `kz-law` — any question about Kazakhstan law and document reviews;
- `kz-mfo` — microcredits, credit bureaus, debt collection, AML/CFT, ARDFM requirements.

The answer has a fixed structure: conclusion, the norm with a quote (act, article, paragraph), what to do, and the version of the act at the end.

## Without an assistant

```bash
S=plugins/kz-law/scripts/kzlaw.py
python3 $S catalog коллектор               # find an act by topic (Russian or English words)
python3 $S art collection 5                # article 5 of the Law on Collection Activities
python3 $S find koap микрофинанс           # paragraphs of the Code of Administrative Offenses with the word
python3 $S find --all исполнительной надписи   # across all acts
python3 $S get --law 2026 256-VIII         # download a law by year and number to the cache ~/.cache/kz-law
python3 $S list                            # what is available and which versions
```

`find` and `art` search the Russian text, so use Russian words or word stems.

## ChatGPT, NotebookLM and other AIs

**No programming: your own NotebookLM notebook (free).** All you need is a Google account.

1. On this page, click **Code → Download ZIP** and unpack the archive.
2. At [notebooklm.google.com](https://notebooklm.google.com), create a notebook and upload all files from the `plugins/kz-law/acts` folder (51 files, one act per file). The free plan holds 50 sources, so skip one act you do not need, for example `forest.md` (Forest Code).
3. Open the notebook's chat settings (Configure Chat), choose Custom and paste this text (it is in Russian, answers still come in the language of the question):

   ```
   Ты помощник по праву Республики Казахстан. Отвечай только по текстам источников. Структура ответа: вывод в 1–2 предложениях; норма — акт, статья, пункт и точная цитата; что делать. Если ответ зависит от фактов, назови их и ответь для каждого варианта. В конце укажи редакцию акта из начала источника и что это не юридическая консультация. Если в начале источника есть «ВНИМАНИЕ», скажи, что в тексте может не быть последних изменений, назови обе даты и предложи сверить норму на adilet.zan.kz или в prg.kz. Если нормы нет в источниках, так и скажи.
   ```
4. Ask your questions. To share the notebook, click "Share".

Download the ZIP again every couple of months: the texts in the repository get updated.

**NotebookLM with files built by a script.** NotebookLM answers only from the uploaded texts and links every answer to a paragraph of the source. The script adds the title, the version and a warning about a newer version to the top of each file. Free plan: up to 50 sources per notebook and up to 500,000 words per source. The catalog has 51 acts, so skip one you do not need.

1. Build the files: `python3 tools/build_notebooklm.py` (by default into `~/Documents/kz-law-notebooklm`).
2. At notebooklm.google.com, create a notebook and add all files from `sources/` as sources: one act per file, each starting with its version and a warning if a newer version exists.
3. Paste the text of `chat_instructions.txt` into the notebook's chat settings.
4. Click "Share" and add your colleagues.

**ChatGPT — a custom GPT.** Creating a GPT requires a paid ChatGPT plan; anyone can use it via the link.

1. Build the files: `python3 tools/build_gpt.py` (by default into `~/Documents/kz-law-gpt`).
2. In ChatGPT: GPTs → Create → Configure.
   - **Instructions** — the contents of `instructions.md`.
   - **Knowledge** — all files from the `knowledge/` folder: the script, the catalog and bundled act texts.
   - **Capabilities** — enable Code Interpreter & Data Analysis: this way the GPT runs the script and opens the exact article instead of searching for similar paragraphs.
3. Save it with "Anyone with the link" access and send the link to your colleagues.

After the acts are updated, rebuild the files and replace them in Knowledge.

**Gemini, Claude.ai and other chat assistants.** If the service lets you set instructions and upload files (Gem, Project), use the same `instructions.md` and the files from `knowledge/`. Without running code the assistant searches the files on its own, and accuracy is lower.

**Codex, Cursor, Gemini CLI and other agents that work with the repository.** Clone the repository: their rules are in `AGENTS.md`.

### MCP: Claude Desktop, Cursor, Codex, Gemini CLI, VS Code

The MCP server `plugins/kz-law/scripts/kzlaw_mcp.py` gives any MCP client the same commands as tools:

- `kz_law_catalog` — find an act by topic;
- `kz_law_article` — a whole article or paragraph with the version of the act;
- `kz_law_find` — paragraphs with a phrase in one act or in all of them;
- `kz_law_get` — download an act that is not in the set;
- `kz_law_list` — all acts and their versions;
- `kz_law_rules` — answering rules and the topic map for microfinance.

You need `python3` 3.9 or newer; no third-party packages.

1. Clone the repository: `git clone https://github.com/MadiZhaksykeldi/kz-law.git`.
2. Add the server to the client settings with the full path to `kzlaw_mcp.py`. On Windows, write `python` instead of `python3`. If the client cannot find Python, give the full path to it (`which python3`).

   Claude Desktop (Settings → Developer → Edit Config, file `claude_desktop_config.json`), Cursor (`~/.cursor/mcp.json`), Gemini CLI (`~/.gemini/settings.json`):

   ```json
   {
     "mcpServers": {
       "kz-law": {
         "command": "python3",
         "args": ["/full/path/kz-law/plugins/kz-law/scripts/kzlaw_mcp.py"]
       }
     }
   }
   ```

   Codex (`~/.codex/config.toml`):

   ```toml
   [mcp_servers.kz-law]
   command = "python3"
   args = ["/full/path/kz-law/plugins/kz-law/scripts/kzlaw_mcp.py"]
   ```

   VS Code (`.vscode/mcp.json` in the project): the same as for Claude Desktop, but the top-level key is `"servers"` and the server has `"type": "stdio"`.

   Claude Code: the plugin is more convenient (see "Installation"), but the server also works: `claude mcp add kz-law -- python3 /full/path/kz-law/plugins/kz-law/scripts/kzlaw_mcp.py`.
3. Restart the client. The server passes the answering rules to the assistant itself. If the assistant still answers from memory, ask it to "answer using kz-law".

To update the texts, run `git pull` in the repository folder.

ChatGPT connects only to remote MCP servers by URL, while this server runs on your computer. For ChatGPT, use a custom GPT (see above).

## What is in the set

<!-- ACTS -->
| id | Act | Version in the text | Check against prg.kz |
| --- | --- | --- | --- |
| `constitution` | Constitution of the Republic of Kazakhstan (2026) | never amended | up to date |
| `civil-general` | Civil Code, General Part | 20.08.2026 | up to date |
| `civil-special` | Civil Code, Special Part | 21.10.2026 | up to date |
| `entrepreneur` | Entrepreneurial Code | 21.10.2026 | text from prg.kz |
| `tax` | Tax Code (2025, in force from 01.01.2026) | 01.07.2026 | up to date |
| `labor` | Labor Code | 06.09.2026 | up to date (dated 07.09.2026 in prg.kz) |
| `koap` | Code of Administrative Offenses | 20.08.2026 | up to date |
| `digital` | Digital Code (in force from 12.07.2026) | 21.10.2026 | text from prg.kz |
| `civil-procedure` | Civil Procedure Code | 21.10.2026 | text from prg.kz |
| `admin-procedure` | Administrative Procedure and Process Code | 25.08.2026 | up to date |
| `criminal` | Criminal Code | 20.08.2026 | up to date |
| `criminal-procedure` | Criminal Procedure Code | 12.08.2026 | up to date |
| `criminal-execution` | Penal Enforcement Code | 12.08.2026 | up to date |
| `family` | Code on Marriage (Matrimony) and Family | 25.08.2026 | up to date |
| `social` | Social Code | 06.09.2026 | up to date (dated 07.09.2026 in prg.kz) |
| `health` | Code on Public Health and the Healthcare System | 06.09.2026 | up to date (dated 07.09.2026 in prg.kz) |
| `budget` | Budget Code (2025) | 21.10.2026 | text from prg.kz |
| `customs` | Code on Customs Regulation | 12.07.2026 | up to date |
| `construction` | Construction Code (2026) | 25.08.2026 | up to date |
| `land` | Land Code | 08.09.2026 | up to date |
| `water` | Water Code (2025) | 08.09.2026 | up to date |
| `forest` | Forest Code | 08.09.2026 | up to date |
| `ecology` | Environmental Code | 08.09.2026 | up to date |
| `subsoil` | Code on Subsoil and Subsoil Use | 07.09.2026 | up to date |
| `mfo` | On Microfinance Activities | 21.10.2026 | up to date |
| `credit-bureaus` | On Credit Bureaus and the Formation of Credit Histories | 21.10.2026 | up to date |
| `collection` | On Collection Activities | 21.10.2026 | up to date |
| `aml` | On Countering the Legalization (Laundering) of Proceeds of Crime and the Financing of Terrorism | 13.08.2026 | text from prg.kz |
| `bankruptcy` | On Restoration of Solvency and Bankruptcy of Individuals | 12.07.2026 | up to date |
| `finreg` | On State Regulation, Control and Supervision of the Financial Market and Financial Organizations | 21.10.2026 | up to date |
| `enforcement` | On Enforcement Proceedings and the Status of Bailiffs | 21.10.2026 | up to date |
| `notary` | On Notaries | 08.09.2026 | up to date |
| `banks` | On Banks and Banking Activities (2026) | 21.10.2026 | up to date |
| `fin-infosec` | Minimum Information Security Requirements for the Financial Market (ARDFM No. 81) | never amended | up to date |
| `mfo-requirements` | Requirements for Microfinance Activities (ARDFM No. 92) | 05.12.2026 | text from prg.kz |
| `mfo-risk` | Rules for the Risk Management and Internal Control System of MFOs (ARDFM No. 59) | never amended | up to date |
| `personal-data` | On Personal Data and Their Protection | 14.09.2026 | up to date |
| `consumer` | On Consumer Protection | 20.08.2026 | up to date |
| `payments` | On Payments and Payment Systems | 21.10.2026 | up to date |
| `currency` | On Currency Regulation and Currency Control | 21.10.2026 | up to date |
| `advertising` | On Advertising | 17.05.2026 | up to date |
| `online-platforms` | On Online Platforms and Online Advertising | 02.03.2026 | up to date |
| `llp` | On Limited and Additional Liability Partnerships | 13.08.2026 | up to date |
| `jsc` | On Joint-Stock Companies | 21.10.2026 | up to date |
| `registration` | On State Registration of Legal Entities and Registration of Branches and Representative Offices | 12.07.2026 | up to date |
| `accounting` | On Accounting and Financial Reporting | 21.10.2026 | up to date |
| `communications` | On Communications | 25.08.2026 | up to date |
| `permits` | On Permits and Notifications | 21.10.2026 | up to date |
| `ai` | On Artificial Intelligence | 25.08.2026 | up to date |
| `languages` | On Languages | 12.07.2026 | up to date |
| `copyright` | On Copyright and Related Rights | 20.08.2026 | up to date |
<!-- /ACTS -->

## Where the texts come from and how fresh they are

The texts are taken from the mirror [zakon.uchet.kz](https://zakon.uchet.kz), which copies the official database [adilet.zan.kz](https://adilet.zan.kz). Adilet itself serves the text only to a browser with JavaScript. If the mirror lags behind, the text is taken from the legal reference system [prg.kz](https://prg.kz) ("text from prg.kz" in the table above). Such texts are cleaned of prg's editorial notes on the history of amendments; effective dates and upcoming amendments are kept as footnotes. The header of each act contains:

- `redaction` — the date of the latest amendments;
- `retrieved` — when the text was taken;
- `source` — where it was taken from: the mirror or prg.kz;
- `official` — the link to the act on adilet for checking.

The version dates are checked against prg.kz (`plugins/kz-law/freshness.tsv`). If prg.kz has a newer version than the text, the script and the assistant warn about it. A fresh copy of any act can be downloaded from the mirror with `get <id> --refresh`; if the set has a newer version, the script still uses the text from the set. The mirror limits the request rate: if it answers 429, wait 15 minutes.

## Updating the set

```bash
python3 tools/update_acts.py              # rebuild all acts of the catalog (downloads with pauses)
python3 tools/update_acts.py mfo tax      # only the selected ones
```

The list of acts is in `plugins/kz-law/catalog.tsv`. To add an act, add a line with the id, the adilet code, the title, keywords and the English title (last column), and run `update_acts.py` with this id. The script prints the full title, the version and gaps in article numbering: check the title against what you added and look through the gaps (usually these are repealed articles).

`update_acts.py` skips acts with text from prg.kz unless their ids are given explicitly. A new text from prg.kz is added like this: `python3 tools/import_prg.py <id> <file.txt> --redaction <date> --doc-id <document number in prg.kz>`, where the file is the text of the act with paragraphs separated by blank lines.

## Limitations

- This is a tool for a preliminary check, not a legal opinion. Agree important decisions with a lawyer practicing in Kazakhstan.
- The set has no court practice, commentaries or AIFC acts; bylaws are limited to those in the catalog.
- The texts are in Russian.

The code and skills are under the MIT license (see `LICENSE`). The act texts are official documents of the Republic of Kazakhstan, reproduced as published.
