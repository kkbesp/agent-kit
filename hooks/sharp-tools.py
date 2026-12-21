#!/usr/bin/env python3
"""PreToolUse-хук на Bash/Write/Edit: держать острые инструменты в руках и в дешёвом режиме.

Три задачи, все три — про токены и точность.

1. Текст vs структура. grep/find/sed — рефлекс из обучающих данных, строчкой в
   CLAUDE.md он не лечится: к середине сессии инструкция тонет, рефлекс остаётся.
   Разница не в скорости. На фикстуре с вызовом в комментарии, в строковом литерале
   и в многострочной форме `rg 'api\\.post\\('` дал 4 попадания (2 ложных, 1 обрезанное),
   `ast-grep -p 'api.post($$$)'` — ровно 2 настоящих, целиком. Regex так не умеет
   в принципе: он не знает про вложенность скобок и про то, что код — не текст.

2. Дешёвый режим по умолчанию. Замеры на одной и той же выборке:
     duckdb дефолт (box) 834 B  →  -csv 148 B          (×5.6)
     difft дефолт (рядом) 1210 B →  --display inline 675 B (×1.8, и дешевле diff -u)
     ast-grep дефолт 1214 B      →  --json=compact 4516 B  (×3.7 ДОРОЖЕ)
   Последнее контринтуитивно и потому вредно: «структурированный вывод» звучит
   правильно, а стоит втрое. JSON оправдан, только если его правда кто-то парсит.
   Дефолтный вывод ast-grep в пайпе уже без цвета и заголовков — флаги не нужны.

3. Кривая обучения вместо долбёжки. Первое срабатывание правила за сессию даёт
   полное объяснение, дальше — однострочник. Урок доходит один раз, а не двадцать.

Правила намеренно узкие — ложное срабатывание дороже пропуска:
  - grep в пайпе (`docker logs | grep err`) — законная фильтрация потока, не трогаем;
  - find с -exec/-delete/-mtime/-size/-perm — настоящая работа find, не трогаем;
  - sed -n '10,40p' — чтение диапазона, это как раз правильно, не трогаем;
  - cat в пайпе, нескольких файлов, с редиректом, heredoc, короткого файла — не трогаем;
  - ast-grep --json, если ниже по пайпу стоит jq/python — законный разбор, не трогаем;
  - если целевой инструмент не установлен, правило молчит;
  - тело heredoc вырезается до разбора, иначе `grep` внутри `<<EOF` ловится как команда.

Отдельно правило переносимости: эти инструменты стоят на ЭТОЙ машине, а не у CI и не
у коллег. Попытка вписать их в Makefile, Dockerfile, workflow или npm-скрипт даёт
«ask» — иногда это осознанно, но молча уезжать в общий репозиторий такое не должно.

Потолок известен: покрывает шелл и запись файлов. Родные Read/Grep/Edit-поиски сюда
не приходят — они и так правильные.

Самопроверка: python3 hooks/sharp-tools.py --self-test
"""

import json
import os
import re
import shlex
import shutil
import sys

BIG_FILE = 200          # строк; выше этого cat целиком — трата контекста
STATE = os.path.expanduser("~/.cache/codex-hooks/sharp-tools-seen.json")
KEEP_SESSIONS = 20

HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")

VALUE_FLAGS = {"-e", "-f", "-m", "-A", "-B", "-C", "-d", "-D", "--regexp", "--file",
               "--max-count", "--after-context", "--before-context", "--context",
               "--include", "--exclude", "--glob", "-g", "-t", "--type", "--replace",
               "-r", "-l", "--lang", "-p", "--pattern", "-c", "-s", "--rewrite"}

PREFIXES = {"sudo", "time", "command", "nice", "env", "nohup", "xargs"}

# инструменты, которых нет у CI и у коллег
LOCAL_ONLY = ("rg", "fd", "sd", "bat", "eza", "dust", "duf", "procs", "delta",
              "hyperfine", "broot", "zoxide", "atuin", "ast-grep", "comby", "difft",
              "tokei", "duckdb", "mlr", "yq", "rga", "gron", "choose", "hexyl")
FENCE = re.compile(
    r"^```[ \t]*(bash|sh|shell|zsh|console|shell-session|)[ \t]*$(?P<body>.*?)^```",
    re.M | re.S)
BREW = {"rg": "ripgrep", "rga": "ripgrep-all", "difft": "difftastic",
        "mlr": "miller", "delta": "git-delta", "choose": "choose-rust",
        "dust": "dust", "procs": "procs"}
SHIPPED = re.compile(
    r"(^|/)(Makefile|Dockerfile|Containerfile|Justfile|package\.json)$"
    r"|\.(sh|bash|zsh)$"
    r"|(^|/)\.github/workflows/[^/]+\.ya?ml$"
    r"|(^|/)\.gitlab-ci\.yml$")
# позиция команды: начало строки, пайп, ; && $( `, а также YAML `run:`,
# элемент списка `- `, Dockerfile RUN, xargs/exec/sudo
CMD_POS = re.compile(
    r"(?:^|\||&&|;|\$\(|`|:[ \t]|-[ \t]|\bRUN[ \t]+|\bxargs[ \t]+"
    r"|\bexec[ \t]+|\bsudo[ \t]+)[ \t]*"
    r"(" + "|".join(re.escape(t) for t in LOCAL_ONLY) + r")\b", re.M)


# ---------------------------------------------------------------- разбор шелла

def strip_heredocs(cmd):
    out, pos = [], 0
    for m in HEREDOC.finditer(cmd):
        term = m.group(2)
        nl = cmd.find("\n", m.end())
        if nl == -1:
            continue
        end = cmd.find("\n" + term, nl)
        end = len(cmd) if end == -1 else end + 1 + len(term)
        if m.end() < pos:
            continue
        out.append(cmd[pos:m.end()])
        pos = end
    out.append(cmd[pos:])
    return "".join(out)


def split_segments(cmd):
    """[(сегмент, голова ли пайплайна, есть ли что-то ниже по пайпу)]."""
    segs, buf, head, q, i, n = [], [], True, None, 0, len(cmd)
    piped_into = []
    while i < n:
        c = cmd[i]
        if q:
            buf.append(c)
            if c == "\\" and q == '"' and i + 1 < n:
                buf.append(cmd[i + 1]); i += 2; continue
            if c == q:
                q = None
            i += 1; continue
        if c in "'\"":
            q = c; buf.append(c); i += 1; continue
        if c == "\\" and i + 1 < n:
            buf.append(c); buf.append(cmd[i + 1]); i += 2; continue
        if cmd[i:i + 2] in ("&&", "||"):
            segs.append(("".join(buf), head)); piped_into.append(False)
            buf, head, i = [], True, i + 2; continue
        if c == "|":
            segs.append(("".join(buf), head)); piped_into.append(True)
            buf, head, i = [], False, i + 1; continue
        if c in ";\n":
            segs.append(("".join(buf), head)); piped_into.append(False)
            buf, head, i = [], True, i + 1; continue
        buf.append(c); i += 1
    segs.append(("".join(buf), head)); piped_into.append(False)
    out = []
    for (s, h), dn in zip(segs, piped_into):
        if s.strip():
            out.append((s.strip(), h, dn))
    return out


def tokenize(seg):
    try:
        toks = shlex.split(seg)
    except ValueError:
        return []
    while toks and (toks[0] in PREFIXES or re.fullmatch(r"[A-Za-z_]\w*=.*", toks[0])):
        toks = toks[1:]
    return toks


def base(tok):
    return os.path.basename(tok)


def operands(args):
    out, skip = [], False
    for a in args:
        if skip:
            skip = False; continue
        if a.startswith("-") and len(a) > 1:
            if a in VALUE_FLAGS:
                skip = True
            continue
        out.append(a)
    return out


def has_short(args, letters):
    return any(a.startswith("-") and not a.startswith("--") and any(l in a[1:] for l in letters)
               for a in args)


# ---------------------------------------------------------------- правила
# каждое возвращает (rule_id, полный текст, короткий текст) или None

def rule_grep(toks, head, downstream, solo):
    if base(toks[0]) not in ("grep", "egrep", "fgrep", "rgrep") or not head:
        return None
    if not shutil.which("rg"):
        return None
    args = toks[1:]
    if any(a in ("--help", "-h", "-V", "--version") for a in args):
        return None
    recursive = has_short(args, "rR") or "--recursive" in args or base(toks[0]) == "rgrep"
    if not recursive and len(operands(args)) < 2:
        return None
    return ("grep",
            "grep обходит дерево построчно и без .gitignore.\n\n"
            "  rg <паттерн> [путь]         те же флаги; rg -t ts / -g '!dist' сужают\n"
            "  ast-grep -p 'api.post($$$)' если ищешь конструкцию, а не слово\n\n"
            "Проверено на фикстуре: rg 'api\\.post\\(' дал 4 попадания — два из них "
            "в комментарии и в строке, а многострочный вызов обрезан до 'api.post('. "
            "ast-grep -p 'api.post($$$)' дал ровно 2 настоящих вызова целиком.\n"
            "$A — один узел, $$$ — сколько угодно. Стоит столько же, сколько rg.",
            "grep → rg (или ast-grep -p '...', если ищешь конструкцию).")


def rule_find(toks, head, downstream, solo):
    if base(toks[0]) != "find" or not shutil.which("fd"):
        return None
    args = set(toks[1:])
    actions = {"-exec", "-execdir", "-delete", "-ok", "-okdir", "-newer", "-newermt",
               "-mtime", "-mmin", "-ctime", "-atime", "-size", "-perm", "-user",
               "-group", "-inum", "-links", "-empty", "-prune", "-ls"}
    if args & actions or not (args & {"-name", "-iname", "-path", "-ipath", "-type"}):
        return None
    return ("find",
            "find без действий — это просто поиск файлов по имени.\n\n"
            "  fd '<паттерн>' [путь]   regex по умолчанию, уважает .gitignore\n"
            "  fd -e ts -e tsx         вместо -name '*.ts'\n"
            "  fd -t d / -t f          вместо -type d/f\n"
            "  fd -H -I                если нужны скрытые и игнорируемые\n\n"
            "find с -exec/-delete/-mtime не трогаю — там он на своём месте.",
            "find → fd (-e ext вместо -name, -t d/f вместо -type).")


def rule_sed(toks, head, downstream, solo):
    if base(toks[0]) != "sed":
        return None
    a = toks[1:]
    inplace = any(x.startswith("-i") and not x.startswith("--") for x in a) \
        or any(x == "--in-place" or x.startswith("--in-place=") for x in a)
    if not inplace or not shutil.which("sd"):
        return None
    return ("sed",
            "sed -i правит построчно и требует экранировать половину regex.\n\n"
            "  sd '<что>' '<на что>' <файл>            regex без экранирования, in-place\n"
            "  ast-grep -p '<шаблон>' -r '<замена>' -U структурная замена по AST\n"
            "  comby ':[[a]].then(:[b])' '...' -in-place -matcher .ts\n\n"
            "sed не видит вложенности скобок: на `f(g(x), h(y))` любой regex-шаблон "
            "либо недоберёт, либо перехватит лишнее. ast-grep и comby считают скобки сами.\n"
            "sed -n '10,40p' — чтение диапазона, это правильно, его не трогаю.",
            "sed -i → sd; если правишь код со скобками — ast-grep -r / comby.")


def rule_cat(toks, head, downstream, solo):
    if base(toks[0]) != "cat" or not (head and solo):
        return None
    if any(t in (">", ">>", "<", "2>", "&>") for t in toks):
        return None
    ops = operands(toks[1:])
    if len(ops) != 1:
        return None
    path = os.path.expanduser(ops[0])
    try:
        if not os.path.isfile(path):
            return None
        with open(path, "rb") as f:
            lines = sum(1 for _ in f)
    except Exception:
        return None
    if lines <= BIG_FILE:
        return None
    p = ops[0]
    return ("cat",
            f"{p} — {lines} строк. Целиком это уходит в контекст и остаётся там навсегда.\n\n"
            f"  sed -n '1,80p' {p}              нужный диапазон\n"
            f"  rg -n '<что ищешь>' -C 3 {p}    если ищешь конкретное\n"
            f"  ast-grep -p '...' {p}           если нужна конструкция\n"
            f"  ast-grep --pattern 'function $F($$$) {{ $$$ }}' --files-with-matches\n\n"
            "Родной Read с offset/limit делает то же без шелла.",
            f"{p} — {lines} строк: возьми диапазон (sed -n) или ищи (rg -n), не целиком.")


def rule_rg_structural(toks, head, downstream, solo):
    if base(toks[0]) != "rg" or not shutil.which("ast-grep"):
        return None
    args = toks[1:]
    # Literal searches and explicitly targeted prose/data are not code parsing.
    # Preserve the structural warning for code, directories, and mixed targets.
    if "--fixed-strings" in args or has_short(args, "F"):
        return None
    ops = operands(args)
    explicit_pattern = any(a in ("-e", "--regexp") for a in args)
    paths = ops if explicit_pattern else ops[1:]
    text_suffixes = {".md", ".mdx", ".txt", ".log", ".jsonl", ".ndjson",
                     ".toml", ".yaml", ".yml", ".json", ".csv", ".tsv", ".ini", ".cfg"}
    if paths and all(os.path.splitext(p)[1].lower() in text_suffixes for p in paths):
        return None
    pat = None
    for i, a in enumerate(args):
        if a in ("-e", "--regexp") and i + 1 < len(args):
            pat = args[i + 1]; break
    if pat is None:
        ops = operands(args)
        pat = ops[0] if ops else None
    if not pat:
        return None
    # rg после пайпа фильтрует вывод команды, а альтернатива «имя|вызов\(» — текстовый поиск нескольких мест:
    # ast-grep не заменяет ни то, ни другое (в одном проекте: 314 ложных отказов за 3 дня).
    if not head or re.search(r"(?<!\\)\|", pat):
        return None
    escaped = bool(re.search(r"\\[(){}\[\]]", pat))
    multiline = ("-U" in args or "--multiline" in args) and re.search(r"\.\*|\[\\s\\S\]", pat)
    if not (escaped or multiline):
        return None
    return ("rg-structural",
            f"Паттерн {pat!r} — попытка описать синтаксис кода регекспом.\n\n"
            "  ast-grep -p '$A.foo($$$)'          вызов с любым получателем и аргументами\n"
            "  ast-grep -p 'if ($C) { $$$ }'      конструкция целиком, со вложенностью\n"
            "  ast-grep -p '...' -l ts            язык, если не выводится из путей\n"
            "  ast-grep -p '...' --files-with-matches   только файлы, ×8 дешевле\n\n"
            "$A — один узел, $$$ — любое их число, $$$ARGS — то же с захватом. "
            "Шаблон обязан быть синтаксически валидным кодом. Совпадения внутри "
            "комментариев и строк ast-grep не выдаёт — rg выдаёт.\n"
            "Если паттерн правда текстовый (лог, README) — скажи это, и rg останется прав.",
            f"{pat!r} — это синтаксис кода: ast-grep -p '...' вместо regex.")


def rule_astgrep_json(toks, head, downstream, solo):
    if base(toks[0]) not in ("ast-grep", "sg"):
        return None
    if not any(a == "--json" or a.startswith("--json=") for a in toks[1:]):
        return None
    if downstream:
        return None  # ниже по пайпу кто-то парсит — законно
    return ("ast-grep-json",
            "--json без потребителя стоит втрое дороже обычного вывода "
            "(замер: 4516 B против 1214 B на той же выборке; --json pretty — 6017 B).\n\n"
            "  ast-grep -p '...'                   дефолт; в пайпе уже без цвета и заголовков\n"
            "  ast-grep -p '...' --files-with-matches   только пути, ×8 дешевле\n"
            "  ast-grep -p '...' --json=compact | jq '...'  если правда надо разбирать\n\n"
            "Читать глазами JSON смысла нет — обычный вывод содержит то же самое.",
            "--json дороже дефолта втрое; убери его или добавь | jq.")


def rule_astgrep_sg(toks, head, downstream, solo):
    if base(toks[0]) != "sg" or not shutil.which("ast-grep"):
        return None
    return ("sg-alias",
            "`sg` объявлен устаревшим и печатает предупреждение в каждый вызов; "
            "вдобавок в Linux `sg` — это setgid из shadow-utils.\n\n"
            "  ast-grep -p '...'   то же самое, без предупреждения",
            "`sg` устарел → ast-grep.")


OUT_MODES = {"-csv", "-json", "-jsonlines", "-list", "-markdown", "-line", "-ascii",
             "-column", "-html", "-quote", "-box", "-newline", "-separator"}


def rule_duckdb_box(toks, head, downstream, solo):
    if base(toks[0]) != "duckdb":
        return None
    args = toks[1:]
    if not any(a in ("-c", "-s", "-cmd", "-f") for a in args):
        return None  # интерактив — не наше дело
    if set(args) & OUT_MODES:
        return None
    return ("duckdb-box",
            "duckdb по умолчанию рисует рамки: 834 B против 148 B на той же выборке "
            "из 8 строк. На сотне строк разница уже в тысячах токенов.\n\n"
            "  duckdb -csv -c \"select ... from 'f.csv'\"      компактнее всего\n"
            "  duckdb -json -c \"...\"                         если ответ пойдёт в код\n"
            "  duckdb -markdown -c \"...\"                     только если это для человека\n\n"
            "Читает csv/json/ndjson/parquet прямо с диска, включая glob: "
            "from 'logs/*.parquet'. Импорт не нужен.",
            "duckdb: добавь -csv, дефолтные рамки в 5.6 раза дороже.")


def rule_difft_side(toks, head, downstream, solo):
    if base(toks[0]) != "difft":
        return None
    args = toks[1:]
    if any(a == "--display" or a.startswith("--display=") for a in args):
        return None
    return ("difft-display",
            "difft по умолчанию печатает две колонки рядом: 1210 B против 675 B "
            "у inline на той же правке. Inline при этом дешевле обычного diff -u (757 B) "
            "и при этом синтаксический.\n\n"
            "  difft --display inline a.ts b.ts\n"
            "  GIT_EXTERNAL_DIFF='difft --display inline' git diff\n\n"
            "Показывает, что изменилось по смыслу, а не какие строки сдвинулись: "
            "переформатирование и переносы он не считает за правку.",
            "difft: добавь --display inline, две колонки вдвое дороже.")


DATA_EXT = (".json", ".xml", ".csv", ".tsv", ".txt", ".yaml", ".yml", ".ndjson",
            ".tar", ".gz", ".tgz", ".zip", ".bz2", ".xz", ".pdf", ".png", ".jpg",
            ".jpeg", ".svg", ".gif", ".webp", ".ico", ".whl", ".deb", ".rpm",
            ".sh", ".exe", ".dmg", ".pkg", ".wasm", ".parquet", ".sql", ".patch")
API_HINT = ("/api/", "/v1/", "/v2/", "/v3/", "/graphql", "/rest/", "/oauth",
            "://api.", "/_search", "/rpc")
LOCAL_HOST = ("://localhost", "://127.0.0.1", "://0.0.0.0", "://[::1]",
              "://192.168.", "://10.", "://host.docker.internal")


def _url(args):
    for a in args:
        if a.startswith("http://") or a.startswith("https://"):
            return a
    return None


def rule_curl_noisy(toks, head, downstream, solo):
    """curl без -sS печатает прогресс-бар в stderr — чистый мусор в контексте."""
    if base(toks[0]) != "curl":
        return None
    args = toks[1:]
    if any(a in ("--version", "-V", "--help", "-h", "--manual") for a in args):
        return None
    silent = has_short(args, "s") or "--silent" in args or "--no-progress-meter" in args
    to_file = has_short(args, "oO") or "--output" in args or "--remote-name" in args         or any(t in (">", ">>") for t in toks)
    if silent or to_file:
        return None
    return ("curl-noisy",
            "curl без -sS печатает прогресс-бар в stderr, и он оседает в контексте: "
            "5841 B против 4925 B на одном и том же ответе — 916 B ни за что.\n\n"
            "  curl -sS <url>        тихо, но ошибки видно\n"
            "  curl -sS -w '%{http_code}' -o /dev/null <url>   только статус\n\n"
            "Голый -s глотает и ошибки тоже — нужен именно -sS.",
            "curl → curl -sS (иначе прогресс-бар ~900 B в контекст).")


def rule_fetch_page(toks, head, downstream, solo):
    """Скачивание веб-страницы в контекст: 35 KB сырого HTML вместо ответа."""
    if base(toks[0]) not in ("curl", "xh", "xhs", "wget", "wget2"):
        return None
    args = toks[1:]
    url = _url(args)
    if not url:
        return None
    low = url.lower()
    if any(h in low for h in LOCAL_HOST) or any(h in low for h in API_HINT):
        return None
    path = low.split("://", 1)[-1]
    path = path.split("?", 1)[0].split("#", 1)[0]
    if path.rsplit("/", 1)[-1].endswith(DATA_EXT):
        return None
    # запись в файл, пайп дальше, HEAD, отправка данных → это не «прочитать страницу»
    if has_short(args, "oOI") or downstream or any(t in (">", ">>") for t in toks):
        return None
    if {"--output", "--remote-name", "--head", "-d", "--data", "--data-raw",
        "--data-binary", "-F", "--form", "-T", "--upload-file",
        "--raw", "--download", "-f", "--form"} & set(args):
        return None
    if any(a in ("-X", "--request", "--method") for a in args):
        return None
    if any(re.search(r"(?i)accept:\s*application/json|authorization:", a) for a in args):
        return None
    if any("=" in a and not a.startswith("-") and not a.startswith("http") for a in args):
        return None  # xh key=value → это API-вызов
    return ("fetch-page",
            f"{url} похож на веб-страницу, а не на API или файл. Сырой HTML "
            "измеряется десятками килобайт — ast-grep.github.io отдаёт 35 014 B, "
            "и всё это осядет в контексте вместе с инлайновым JS.\n\n"
            "  встроенный web open/search — чистый контент страницы\n"
            "  skill firecrawl — если обычное чтение вернуло пустоту (SPA, логин, форма)\n\n"
            "Если это всё-таки API или файл — добавь -o <файл>, или пайп в jq, "
            "или скажи явно, и я скачаю как есть.",
            f"{url} — это страница: встроенное web-чтение вместо сырого HTML в контекст.")


# правила-эвристики просят подтверждения, а не запрещают
ASK_RULES = {"fetch-page"}
# Подсказка агенту без вопроса владельцу: личный ли репозиторий, агент решает сам (решение владельца 22.12.2026).
NOTE_RULES = {"portability", "portability-docs"}

BASH_RULES = (rule_grep, rule_find, rule_sed, rule_cat, rule_rg_structural,
              rule_astgrep_sg, rule_astgrep_json, rule_duckdb_box, rule_difft_side,
              rule_curl_noisy, rule_fetch_page)


def check_bash(cmd):
    clean = strip_heredocs(cmd)
    segs = split_segments(clean)
    solo = len(segs) == 1
    for seg, head, downstream in segs:
        toks = tokenize(seg)
        if not toks:
            continue
        if any(arg in ("--help", "-h", "--version", "-V") for arg in toks[1:]):
            continue  # Tool discovery is not an inefficient execution.
        for rule in BASH_RULES:
            hit = rule(toks, head, downstream, solo)
            if hit:
                return hit
    return None


def check_write(path, content):
    """Локальные инструменты, уезжающие в общий репозиторий."""
    if not path or not content or not SHIPPED.search(path):
        return None
    found = sorted({m.group(1) for m in CMD_POS.finditer(content)})
    if not found:
        return None
    return ("portability",
            f"{os.path.basename(path)} — файл, который поедет к другим: в CI, в образ "
            f"или коллеге. В нём {', '.join(found)}, а это стоит на ЭТОЙ машине "
            "и больше нигде.\n\n"
            "В общем файле — POSIX: grep -r, find -name, sed -i, cat.\n"
            "Острые инструменты — для интерактивной работы здесь и сейчас.\n\n"
            "Если репозиторий личный или у всех участников это точно есть — оставь как есть, "
            "владельца не спрашивай.",
            f"{os.path.basename(path)} поедет к другим, а {', '.join(found)} есть "
            "только здесь — в общем файле нужен POSIX.")


def in_repo(path):
    """Файл лежит в git-репозитории → он общий. Заметка на Рабочем столе — нет."""
    try:
        d = os.path.dirname(os.path.abspath(os.path.expanduser(path))) or "/"
        while True:
            if os.path.isdir(os.path.join(d, ".git")):
                return True
            parent = os.path.dirname(d)
            if parent == d:
                return False
            d = parent
    except Exception:
        return False


def check_docs(path, content):
    """Локальные инструменты в командных блоках markdown внутри репозитория.

    Проза не трогается: срабатывает только внутри ``` с шелловым (или пустым)
    языком и только в позиции команды. README вне репозитория — личная заметка,
    её не сторожим.
    """
    if not path or not content or not path.endswith(".md") or not in_repo(path):
        return None
    found = set()
    for m in FENCE.finditer(content):
        found |= {x.group(1) for x in CMD_POS.finditer(m.group("body"))}
    if not found:
        return None
    tools = ", ".join(sorted(found))
    one = sorted(found)[0]
    formula = BREW.get(one, one)
    return ("portability-docs",
            f"{os.path.basename(path)} лежит в репозитории, и в командном блоке "
            f"стоит {tools} — у читателя этого не будет, он получит "
            "«command not found».\n\n"
            "В инструкции для других — POSIX: grep -r, find -name, sed -i, cat.\n"
            f"Либо рядом строкой назвать зависимость: «нужен {one} "
            f"(brew install {formula})».\n\n"
            "Проза не трогается, дело только в блоке, который скопируют и запустят.",
            f"{os.path.basename(path)}: в командном блоке {tools} — у читателя "
            "этого нет, нужен POSIX или явное указание зависимости.")


# ---------------------------------------------------------------- состояние

def already_seen(session, rule_id):
    """True, если это правило уже объясняли в этой сессии. Ошибки — не мешать работе."""
    try:
        try:
            with open(STATE) as f:
                st = json.load(f)
        except Exception:
            st = {}
        seen = st.get(session, [])
        hit = rule_id in seen
        if not hit:
            seen.append(rule_id)
            st[session] = seen
            if len(st) > KEEP_SESSIONS:
                for k in list(st)[:-KEEP_SESSIONS]:
                    st.pop(k, None)
            os.makedirs(os.path.dirname(STATE), exist_ok=True)
            with open(STATE, "w") as f:
                json.dump(st, f)
        return hit
    except Exception:
        return False


# ---------------------------------------------------------------- самопроверка

def selftest():
    fails = 0

    def want(cmd, blocked, what):
        nonlocal fails
        got = check_bash(cmd) is not None
        if got != blocked:
            print(f"FAIL: {what}\n      {cmd}\n      blocked={got}, ждали {blocked}")
            fails = 1

    have = {t: bool(shutil.which(t)) for t in ("rg", "fd", "sd", "ast-grep")}
    miss = [t for t, ok in have.items() if not ok]
    if miss:
        print(f"  ВНИМАНИЕ: нет {', '.join(miss)} — их правила молчат, тесты ослаблены")

    if have["rg"]:
        want("grep -rn 'foo' src/", True, "рекурсивный grep")
        want("grep 'foo' app.ts", True, "grep по файлу")
        want("docker logs api | grep -i error", False, "grep фильтрует поток")
        want("kubectl get pods | grep -v Running | wc -l", False, "grep в середине пайпа")
        want("ps aux | grep -c node", False, "grep не голова пайплайна")
        want("echo 'grep -r foo .' > note.txt", False, "grep внутри строки")
        want("cat > f.sh <<'EOF'\ngrep -r foo .\nEOF", False, "grep в теле heredoc")
    if have["fd"]:
        want("find . -name '*.ts'", True, "find по имени")
        want("find src -type d", True, "find по типу")
        want("find . -name '*.log' -mtime +7 -delete", False, "find с -delete")
        want("find . -name '*.o' -exec rm {} +", False, "find с -exec")
        want("find /tmp -size +100M", False, "find по размеру")
    if have["sd"]:
        want("sed -i '' 's/foo/bar/' app.ts", True, "sed -i")
        want("sed -i.bak 's/a/b/g' f.txt", True, "sed -i.bak")
        want("sed -n '10,40p' app.ts", False, "sed -n диапазон — правильное чтение")
        want("cat f | sed 's/a/b/'", False, "sed фильтром в пайпе")
    if have["ast-grep"]:
        want(r"rg 'useState\('", True, "rg с экранированной скобкой")
        want(r"rg -U 'function .* \{.*\}' src/", True, "rg multiline по коду")
        want("rg -t ts 'useState' src/", False, "обычный текстовый rg")
        want("rg -n TODO", False, "поиск слова")
        want(r"rg '\d+\.\d+' versions.txt", False, "regex без скобок")
        want(r"rg -n '^(##|###)|\]\(' SKILL.md", False, "Markdown links are prose")
        want(r"rg 'failed \(0 tools\)' session.log", False, "log message parentheses")
        want(r"rg '\[\[skills\.config\]\]' config.toml", False, "TOML section")
        want(r"rg -e '\[error\]' session.jsonl", False, "explicit regexp with data file")
        want(r"rg -F 'useState(' app.ts", False, "literal code search")
        want(r"rg 'useState\(' README.md app.ts", True, "mixed targets retain code guidance")
        want(r"rg 'useState\(' src/", True, "directory retains code guidance")
        want(r"rg 'useState\(' app.ts", True, "code regex retains guidance")
        want(r"pnpm test 2>&1 | rg 'Error|expect\('", False, "rg фильтром вывода в пайпе")
        want(r"rg -n 'openPayment|enqueue\(' app/", False, "альтернатива имён — текстовый поиск")
        want("ast-grep -p 'foo($$$)' --json", True, "--json без потребителя")
        want("ast-grep -p 'foo($$$)' --json=compact | jq length", False, "--json с jq")
        want("ast-grep -p 'foo($$$)' src/", False, "обычный вызов ast-grep")
        want("sg -p 'foo($$$)'", True, "устаревший алиас sg")
    want('duckdb -c "select 1"', True, "duckdb без режима вывода")
    want('duckdb -csv -c "select 1"', False, "duckdb -csv")
    want('duckdb -json -c "select 1" | jq .', False, "duckdb -json")
    want("duckdb mydb.db", False, "интерактивный duckdb")
    for tool in ("difft", "duckdb", "ast-grep", "curl", "grep", "find"):
        want(tool + " --help", False, "help remains available: " + tool)
    want("difft a.ts b.ts", True, "difft без --display")
    want("difft --display inline a.ts b.ts", False, "difft inline")

    want("curl https://api.github.com/repos/a/b", True, "curl без -sS")
    want("curl -sS https://api.github.com/repos/a/b", False, "curl -sS")
    want("curl -s https://x.dev/api/v1/y", False, "curl -s")
    want("curl -O https://x.dev/f.tar.gz", False, "скачивание в файл")
    want("curl --version", False, "curl --version")
    want("curl -sS https://ast-grep.github.io/", True, "страница в контекст")
    want("curl -sS https://ast-grep.github.io/ -o page.html", False, "страница в файл")
    want("curl -sS https://ast-grep.github.io/ | rg title", False, "страница в пайп")
    want("curl -sS https://api.github.com/repos/a/b", False, "api. поддомен")
    want("curl -sS https://x.dev/api/v1/users", False, "путь /api/")
    want("curl -sS https://x.dev/data.json", False, "файл .json")
    want("curl -sS http://localhost:3000/", False, "локальный сервер")
    want("curl -sS -X POST https://x.dev/login", False, "явный метод — не чтение")
    want("curl -sS -H 'Accept: application/json' https://x.dev/thing", False, "json-заголовок")
    want("xh https://x.dev/blog/post", True, "xh тянет страницу")
    want("xh POST https://x.dev/thing name=test", False, "xh с key=value — API")
    want("wget https://x.dev/archive.zip", False, "wget качает архив")

    import tempfile
    with tempfile.TemporaryDirectory() as d:
        big, small = os.path.join(d, "big.ts"), os.path.join(d, "small.ts")
        open(big, "w").write("x\n" * (BIG_FILE + 50))
        open(small, "w").write("x\n" * 10)
        want(f"cat {big}", True, "cat длинного файла")
        want(f"cat {small}", False, "cat короткого файла")
        want(f"cat {big} | head -20", False, "cat в пайпе")
        want(f"cat {big} {small}", False, "склейка файлов")
        want(f"cat {big} > /dev/null", False, "cat с редиректом")
        want("cat /нет/такого/файла", False, "несуществующий файл")

    def wantw(path, content, blocked, what):
        nonlocal fails
        got = check_write(path, content) is not None
        if got != blocked:
            print(f"FAIL: {what} — {path}: blocked={got}, ждали {blocked}")
            fails = 1

    wantw(".github/workflows/ci.yml", "run: rg -n TODO src/", True, "rg в CI")
    wantw("Makefile", "lint:\n\tfd -e ts | xargs eslint", True, "fd в Makefile")
    wantw("scripts/build.sh", "#!/bin/sh\nduckdb -csv -c 'select 1'", True, "duckdb в .sh")
    wantw("scripts/build.sh", "#!/bin/sh\ngrep -r foo .", False, "POSIX в .sh — норма")
    wantw("src/app.ts", "// rg is great", False, "исходник не отгружаемый скрипт")
    wantw("notes.md", "запусти rg -n TODO", False, "заметка — не скрипт")
    wantw("README.md", "rg -n TODO", False, "README не исполняется")
    wantw(".github/workflows/ci.yml", "run: npm test", False, "чистый CI без локальных тулов")

    with tempfile.TemporaryDirectory() as d:
        repo = os.path.join(d, "repo")
        os.makedirs(os.path.join(repo, ".git"))
        os.makedirs(os.path.join(repo, "docs"))
        loose = os.path.join(d, "notes")
        os.makedirs(loose)

        def wantd(rel, content, blocked, what, root=repo):
            nonlocal fails
            fp = os.path.join(root, rel)
            got = check_docs(fp, content) is not None
            if got != blocked:
                print(f"FAIL: {what} — {rel}: blocked={got}, ждали {blocked}")
                fails = 1

        wantd("README.md", "Запуск:\n\n```bash\nrg -n TODO src/\n```\n",
              True, "rg в bash-блоке README")
        wantd("docs/dev.md", "```\nfd -e ts | xargs eslint\n```",
              True, "fd в блоке без языка")
        wantd("README.md", "Мы используем rg и fd, они удобные.",
              False, "проза не трогается")
        wantd("README.md", "Ставь так:\n\n```bash\nnpm install\nnpm test\n```",
              False, "чистый блок без локальных тулов")
        wantd("README.md", "```python\nimport rg\n```",
              False, "не шелловый блок")
        wantd("README.md", "Смотри вывод `rg -n TODO` в консоли",
              False, "инлайн-код вне блока")
        wantd("README.md", "```bash\nrg -n TODO\n```", False,
              "тот же README вне репозитория", root=loose)

    segs = split_segments("a | b && c ; d")
    if [h for _, h, _ in segs] != [True, False, True, True]:
        print(f"FAIL: головы пайплайна: {[h for _, h, _ in segs]}"); fails = 1
    if [dn for _, _, dn in segs] != [True, False, False, False]:
        print(f"FAIL: downstream: {[dn for _, _, dn in segs]}"); fails = 1
    if len(split_segments("echo 'a | b'")) != 1:
        print("FAIL: пайп внутри кавычек разбил команду"); fails = 1

    print("self-test: OK" if not fails else "self-test: ЕСТЬ ПАДЕНИЯ")
    return fails


# ---------------------------------------------------------------- вход

def main():
    if "--self-test" in sys.argv:
        sys.exit(selftest())
    try:
        data = json.load(sys.stdin)
    except Exception:
        print("{}"); return

    tool = data.get("tool_name")
    ti = data.get("tool_input") or {}
    try:
        if tool == "Bash":
            hit = check_bash(ti.get("command", "") or "")
        elif tool in ("Write", "Edit", "NotebookEdit"):
            body = ti.get("content") or ti.get("new_string") or ti.get("new_source") or ""
            fp = ti.get("file_path", "") or ""
            hit = check_write(fp, body) or check_docs(fp, body)
        else:
            hit = None
    except Exception:
        print("{}"); return          # хук не роняет работу собственной ошибкой

    if not hit:
        print("{}"); return

    rule_id, full, short = hit
    session = str(data.get("session_id") or "default")
    reason = short if already_seen(session, rule_id) else full
    if rule_id in NOTE_RULES:
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "additionalContext": reason,
        }}, ensure_ascii=False))
        return
    decision = "ask" if rule_id in ASK_RULES else "deny"

    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason,
    }}, ensure_ascii=False))


if __name__ == "__main__":
    main()
