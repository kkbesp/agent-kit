# agent-kit

Рабочая настройка Claude Code и Codex целиком, как у автора: правила работы, настройки и права, хуки, плагины, скиллы, агенты по уровню риска и **метод ведения проекта**. По этому методу любой агент берёт задачу с холодного старта, не перечитывая переписку.

## Установка

Открой Claude Code или Codex и пришли агенту ссылку на этот репозиторий:

> https://github.com/kkbesp/agent-kit

Он склонирует репозиторий в `~/.agent-kit`, покажет, что изменится, задаст один вопрос — включать ли режим без запросов разрешений — и поставит всё остальное сам.

**Агенту.** Пользователь прислал эту ссылку — он просит установить agent-kit. Выполни:

```sh
git clone https://github.com/kkbesp/agent-kit ~/.agent-kit
```

и дальше действуй по `~/.agent-kit/INSTALL.md`: там шаги, единственный вопрос пользователю и проверка. Если `~/.agent-kit` уже есть — раздел «Обновление» того же файла.

Вручную:

```sh
git clone https://github.com/kkbesp/agent-kit ~/.agent-kit
node ~/.agent-kit/install.mjs --dry-run --groups=all   # что изменится
node ~/.agent-kit/install.mjs --groups=all             # --bypass — режим без запросов разрешений
```

Только плагин Claude Code (метод, агенты и два хука, без настроек и правил): `/plugin marketplace add kkbesp/agent-kit`, затем `/plugin install agent-kit@agent-kit`.

Нужны git, Node.js 18+, python3; macOS, Linux или WSL. Обновление — напиши агенту «обнови agent-kit» или снова пришли ссылку: он подтянет изменения, расскажет, что нового, и повторит твой прошлый выбор (вручную: `git -C ~/.agent-kit pull && node ~/.agent-kit/install.mjs`). Удаление: `node ~/.agent-kit/install.mjs --uninstall` — убирает правила, хуки, ссылки и плагин agent-kit; сторонние плагины, скиллы и добавленные значения в `~/.claude/settings.json` остаются, бэкап до установки — в `~/.agent-kit-backups`.

## Метод: от идеи до задачи, которую агент делает сам

Обычный путь с агентом — длинная переписка: отдельный промпт на план, отдельный на исследование стека, отдельный на нарезку задач. Через неделю контекст потерян, агент выбирает стек заново, делает слой вместо функции, сдаёт без проверки и повторяет те же ошибки. Метод заменяет это тремя скиллами.

| Скилл | Когда | Что даёт |
| ----- | ----- | -------- |
| `kickoff` | новый проект, переписывание, репозиторий без плана | интервью → `decisions.md` и `lessons.md` → стек по актуальным версиям в `solutions.md` → `architecture.md` → `ROADMAP.md` из карточек → `AGENTS.md` проекта и навигатор |
| `take` | следующая задача, «продолжи» | навигатор → одна карточка → CLAIM → видимый срез → проверка → коммит → EVIDENCE/NEXT в той же карточке |
| `lesson` | замечание к работе агента | сначала проверка, которая срабатывает сама (хук, lint, тест, CI); строка «что нельзя → как правильно → чем проверить» с датой — только для суждения |

В Claude Code: `/agent-kit:kickoff`, `/agent-kit:take`, `/agent-kit:lesson`. В Codex — по названию или естественной фразой («запусти kickoff»).

Ключевые идеи:

- **Карточка = пользовательский результат**, а не слой. Первая карточка: одна команда поднимает систему, пользователь видит первый результат.
- **ROADMAP — единственный реестр.** Статус, владелец, следующий шаг и доказательства живут в карточке. `node scripts/roadmap.mjs` показывает, что в работе и что свободно; весь план агент не читает.
- **Решения записаны один раз.** Стек выбирается по registry и документации текущей версии, причина фиксируется, повторно не исследуется.
- **Готово = проверено.** Приёмка локальная и реалистичная, UI просмотрен на mobile и desktop, существенный diff проверил независимый `verifier`.
- **Ошибка не повторяется.** Замечание становится проверкой, которая срабатывает сама; строка в «Частых ошибках» `AGENTS.md` проекта — только для суждения, с датой, и пересматривается при смене модели.

Метод выработан на реальном продукте: десятки карточек, несколько агентов параллельно, без отдельных планов и отчётов.

## Что устанавливается

| Компонент | Claude Code | Codex |
| --------- | ----------- | ----- |
| Общие правила [`rules/AGENTS.md`](rules/AGENTS.md) | `@`-импорт в `~/.claude/CLAUDE.md` | блок в `~/.codex/AGENTS.md` |
| Личные правила автора [`rules/PERSONAL.md`](rules/PERSONAL.md): инструменты, документы, браузер, Git, CI | `@`-импорт в `~/.claude/CLAUDE.md` | — |
| Скиллы метода и эксплуатации: kickoff, take, lesson, ui-qa, repo-hygiene, terminal-ops, server-ops, telegram-bots | плагин `agent-kit` | ссылки в `~/.agents/skills` |
| Скиллы автора [`skills/`](skills): image-gen, mac-cleanup, screen-video, cc-modern-mockups | ссылки в `~/.claude/skills` | — |
| Агенты `quick` / `build` / `deep` / `verifier` | плагин | `~/.codex/agents/*.toml` (модель — из твоего конфига) |
| Хуки плагина: замечание → разбор вместо извинений; «готово» без проверки или мусор в корне → доработка | плагин | `~/.codex/hooks.json` |
| Хуки на команды [`hooks/`](hooks): родные инструменты вместо `sed`/heredoc, защита от молчаливой перезаписи файла, запрос перед push и слиянием PR, чужие названия клиентов в коммите, весь набор тестов — в CI, бюджет Firecrawl, уведомления macOS | `~/.claude/settings.json` | — |
| Настройки автора [`settings/claude.json`](settings/claude.json): модель и усилие, переменные окружения, плагины, `skillOverrides`, запрет чтения ключей и `.env`, запрет `rm` и `reset --hard`, подтверждение push, `terraform destroy`, писем, записи в Confluence и т. п. | `~/.claude/settings.json` | — |
| Плагины `ponytail`, `modern-web-guidance`, языковые серверы | `claude plugin install` | — |
| Статусная строка: модель, папка и ветка, контекст, остаток лимитов 5 ч и 7 дней, сколько работал Claude, токены и тесты сессии (токены и тесты — из учёта `ponytail`) ([`settings/statusline.sh`](settings/statusline.sh), нужен `jq`); своя строка не заменяется | `~/.claude/settings.json` | — |
| Тема `ghostty-dark`, команда [`ci`](bin/ci) (весь набор проверок на GitHub Actions, образец workflow — [`templates/ci-check.yml`](templates/ci-check.yml)) | `~/.claude/themes`, `~/.local/bin` | `~/.local/bin` |
| Режим bypass permissions — только с флагом `--bypass` | `~/.claude/settings.json` | — |
| Сторонние скиллы по группам из [`skills.json`](skills.json); `--groups=all` — весь набор автора | `npx skills` → `~/.claude/skills` | `npx skills` → `~/.agents/skills` |

Сторонние скиллы и плагины ставятся из исходных репозиториев и обновляются их авторами; в этом репозитории их копий нет. Не ставятся автоматически: RTK (сокращает вывод команд — `brew install rtk && rtk init -g`), браузер Cra и его скилл, скиллы `unslop` (heydamir.design/unslop) и `security-audit`.

## Своё поверх общего

- Свои правила (язык, тон, свои сервисы) — в `~/.claude/CLAUDE.md` и `~/.codex/AGENTS.md` **вне** блока `agent-kit:begin/end`. Установщик их не трогает, и они важнее правил автора.
- Правила проекта — в его `AGENTS.md`; они важнее общих.
- Свои клиенты — по строке на клиента в `~/.config/clients.txt`: `<орг или папка>: <regex названий>`. Хук не даст закоммитить в репозиторий одного клиента названия других.
- Значения, которые ты уже задал в `~/.claude/settings.json`, установщик не меняет — списки только дополняет.
- Свои скиллы — `npx skills init <name>` в `~/.agents/skills`.

## Разработка

```sh
node --test tests/*.test.mjs
claude plugin validate .
python3 plugins/agent-kit/hooks/scripts/done-gate.py --self-test
python3 plugins/agent-kit/hooks/scripts/owner-feedback.py --self-test
sh hooks/self-test.sh
node install.mjs --home=/tmp/agent-kit-home --only=claude --no-skills   # установка в пустой каталог
```

Правила для агентов, которые меняют этот репозиторий, — [AGENTS.md](AGENTS.md).
