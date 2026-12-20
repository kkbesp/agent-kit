#!/usr/bin/env node
// Установщик agent-kit для Claude Code и Codex. Идемпотентный: повторный запуск обновляет.
// Меняет только помеченные блоки и собственные ссылки; всё прочее сохраняет, перед правкой делает бэкап.
//
//   node install.mjs                       — Claude Code и Codex, скиллы групп по умолчанию
//   node install.mjs --groups=core,frontend,react,postgres
//   node install.mjs --only=claude | --only=codex
//   node install.mjs --no-skills           — без сторонних скиллов
//   node install.mjs --bypass              — Claude Code стартует в режиме bypass permissions (без запросов разрешений)
//   node install.mjs --dry-run             — только показать действия
//   node install.mjs --uninstall           — убрать блоки, ссылки и плагин (сторонние скиллы остаются)
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const KIT = path.dirname(fileURLToPath(import.meta.url));
const FLAGS = ['home', 'dry-run', 'uninstall', 'only', 'groups', 'no-skills', 'bypass'];
const args = Object.fromEntries(
  process.argv.slice(2).map((a) => {
    const body = a.replace(/^--/, '');
    const eq = body.indexOf('=');
    const [k, v] = eq === -1 ? [body, true] : [body.slice(0, eq), body.slice(eq + 1)];
    if (!a.startsWith('--') || !FLAGS.includes(k)) {
      console.error(`✗ Неизвестный аргумент ${a}. Доступны: ${FLAGS.map((f) => `--${f}`).join(' ')}`);
      process.exit(2);
    }
    return [k, v];
  }),
);
if (args.home === true || args.home === '') {
  console.error('✗ --home требует путь: --home=/путь');
  process.exit(2);
}
const HOME = args.home ? path.resolve(args.home) : os.homedir();
const DRY = Boolean(args['dry-run']);
const UNINSTALL = Boolean(args.uninstall);
const STAMP = new Date().toISOString().replace(/[:.]/g, '-');
const BACKUP = path.join(HOME, '.agent-kit-backups', STAMP);
const BEGIN = '<!-- agent-kit:begin — управляется install.mjs, правки внутри блока будут перезаписаны -->';
const END = '<!-- agent-kit:end -->';
const env = { ...process.env, HOME };
const report = [];
// Выбор прошлой установки: при обновлении без флагов повторяется он, а не значения по умолчанию.
const STATE_FILE = path.join(HOME, '.config', 'agent-kit', 'state.json');
const SAVED = fs.existsSync(STATE_FILE) ? JSON.parse(fs.readFileSync(STATE_FILE, 'utf8')) : {};
const CHOICE = resolveChoice(args, SAVED);

const log = (msg) => console.log(msg);
const done = (msg) => report.push(`✓ ${msg}`);
const warn = (msg) => report.push(`! ${msg}`);
const has = (bin) => spawnSync(process.platform === 'win32' ? 'where' : 'which', [bin], { env }).status === 0;
const exists = (p) => fs.existsSync(p);

function run(cmd, cmdArgs, { allowFail = false } = {}) {
  log(`$ ${cmd} ${cmdArgs.join(' ')}`);
  if (DRY) return { status: 0, stdout: '', stderr: '' };
  const r = spawnSync(cmd, cmdArgs, { env, encoding: 'utf8' });
  if (r.status !== 0 && !allowFail) throw new Error(`${cmd} ${cmdArgs.join(' ')} → exit ${r.status}\n${r.stderr || r.stdout}`);
  return r;
}

function backup(file) {
  if (!exists(file) || DRY) return;
  const target = path.join(BACKUP, path.relative(HOME, file));
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.copyFileSync(file, target);
}

function write(file, content) {
  const before = exists(file) ? fs.readFileSync(file, 'utf8') : null;
  if (before === content) return false;
  log(`${DRY ? '[dry] ' : ''}запись ${file}`);
  if (DRY) return true;
  backup(file);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, content);
  return true;
}

export function upsertBlock(text, body) {
  const begins = text.split(BEGIN.slice(0, 20)).length - 1;
  const ends = text.split(END).length - 1;
  if (begins !== ends || begins > 1)
    throw new Error('блок agent-kit повреждён (begin/end не парные) — исправь файл вручную и запусти снова');
  const re = new RegExp(`${escape(BEGIN.slice(0, 20))}[\\s\\S]*?${escape(END)}\\n*`);
  const stripped = text.replace(re, '');
  if (body === null) return stripped;
  const block = `${BEGIN}\n${body.trim()}\n${END}\n`;
  return stripped.trim() ? `${block}\n${stripped.replace(/^\n+/, '')}` : block;
}
const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

function managedFile(file, body) {
  const text = exists(file) ? fs.readFileSync(file, 'utf8') : '';
  let next;
  try {
    next = upsertBlock(text, body);
  } catch (error) {
    throw new Error(`${file}: ${error.message}`);
  }
  if (body === null && exists(file) && !next.trim() && text !== next) {
    log(`${DRY ? '[dry] ' : ''}удаление пустого ${file}`);
    if (!DRY) {
      backup(file);
      fs.unlinkSync(file);
    }
    return true;
  }
  return write(file, next);
}

const ours = (target) => target === KIT || target.startsWith(KIT + path.sep);

// Включает [features] hooks = true. Неоднозначный конфиг не трогает: возвращает null.
export function enableCodexHooks(config) {
  const lines = config.split('\n');
  const headers = lines.map((l, i) => [l, i]).filter(([l]) => /^\s*\[features\]\s*(#.*)?$/.test(l));
  if (headers.length > 1) return null;
  if (!headers.length) return `${config.trimEnd()}${config.trim() ? '\n\n' : ''}[features]\nhooks = true\n`;
  const start = headers[0][1];
  let end = lines.findIndex((l, i) => i > start && /^\s*\[/.test(l));
  if (end === -1) end = lines.length;
  const key = lines.slice(start + 1, end).find((l) => /^\s*hooks\s*=/.test(l));
  if (key) return /^\s*hooks\s*=\s*true\s*(#.*)?$/.test(key) ? config : null;
  lines.splice(start + 1, 0, 'hooks = true');
  return lines.join('\n');
}

function link(source, target) {
  let current = null;
  try {
    current = fs.readlinkSync(target);
  } catch {
    if (exists(target) && !UNINSTALL) {
      warn(`${target} уже существует и не является ссылкой agent-kit — не тронут`);
      return;
    }
  }
  if (UNINSTALL) {
    if (current && ours(current)) {
      log(`${DRY ? '[dry] ' : ''}удаление ссылки ${target}`);
      if (!DRY) fs.unlinkSync(target);
    }
    return;
  }
  if (current === source) return;
  if (current && !ours(current)) {
    warn(`${target} указывает на ${current} — не тронут`);
    return;
  }
  log(`${DRY ? '[dry] ' : ''}ссылка ${target} → ${source}`);
  if (DRY) return;
  fs.mkdirSync(path.dirname(target), { recursive: true });
  if (current) fs.unlinkSync(target);
  fs.symlinkSync(source, target);
}

export function mergeSettings(user, kit) {
  const out = structuredClone(user);
  for (const [key, value] of Object.entries(kit)) {
    if (key.startsWith('$')) continue;
    if (Array.isArray(value)) out[key] = [...new Set([...(out[key] ?? []), ...value])];
    else if (value && typeof value === 'object') out[key] = mergeSettings(out[key] ?? {}, value);
    else if (!(key in out)) out[key] = value;
  }
  return out;
}

// Свои записи узнаются по marker в команде: по умолчанию имя папки, для Claude Code — полный путь к agent-kit.
export function mergeHooks(user, kit, uninstall = false, marker = 'agent-kit') {
  const out = structuredClone(user ?? {});
  out.hooks ??= {};
  for (const event of Object.keys(out.hooks)) {
    out.hooks[event] = out.hooks[event]
      .map((group) => ({ ...group, hooks: (group.hooks ?? []).filter((h) => !String(h.command).includes(marker)) }))
      .filter((group) => group.hooks.length);
    if (!out.hooks[event].length) delete out.hooks[event];
  }
  if (uninstall) return out;
  for (const [event, groups] of Object.entries(kit.hooks)) out.hooks[event] = [...(out.hooks[event] ?? []), ...groups];
  return out;
}

// Статусная строка и режим разрешений Claude Code. Чужую статусную строку не заменяет;
// при удалении убирает только свою. bypass включается только явным флагом.
export function claudeExtras(settings, { statusLine, bypass = false, uninstall = false }) {
  const out = structuredClone(settings);
  const ownLine = String(out.statusLine?.command ?? '').includes(statusLine.command);
  if (uninstall) {
    if (ownLine) delete out.statusLine;
    return out;
  }
  if (!out.statusLine) out.statusLine = statusLine;
  if (bypass) {
    out.permissions = { ...out.permissions, defaultMode: 'bypassPermissions' };
    out.skipDangerousModePermissionPrompt = true;
  }
  return out;
}

// Флаги командной строки важнее сохранённого выбора; сохранённый — важнее значений по умолчанию.
export function resolveChoice(cli, saved = {}) {
  return {
    groups: typeof cli.groups === 'string' ? cli.groups.split(',') : saved.groups,
    bypass: Boolean(cli.bypass ?? saved.bypass),
  };
}

// Команды, на которые рассчитывают хуки и правила: имя → пакет Homebrew.
const TOOLS = { jq: 'jq', rg: 'ripgrep', fd: 'fd', sd: 'sd', 'ast-grep': 'ast-grep', gh: 'gh', rtk: 'rtk' };
const readJson = (file, fallback = {}) => (exists(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : fallback);
const json = (value) => `${JSON.stringify(value, null, 2)}\n`;

// ---------- Claude Code ----------
function installClaude() {
  const dir = path.join(HOME, '.claude');
  const imports = ['AGENTS.md', 'PERSONAL.md'].map((name) => `@${path.join(KIT, 'rules', name)}`).join('\n');
  if (managedFile(path.join(dir, 'CLAUDE.md'), UNINSTALL ? null : imports))
    done(`~/.claude/CLAUDE.md: ${UNINSTALL ? 'блок удалён' : 'импорт общих и личных правил автора'}`);

  // Свои скиллы вне плагина, скрипт ci и тема — ссылками: обновляются вместе с репозиторием.
  const owned = [[path.join(KIT, 'bin', 'ci'), path.join(HOME, '.local', 'bin', 'ci')]];
  for (const name of fs.readdirSync(path.join(KIT, 'skills'))) owned.push([path.join(KIT, 'skills', name), path.join(dir, 'skills', name)]);
  for (const name of fs.readdirSync(path.join(KIT, 'settings', 'themes'))) owned.push([path.join(KIT, 'settings', 'themes', name), path.join(dir, 'themes', name)]);
  for (const [source, target] of owned) link(source, target);
  done(`Claude: свои скиллы, ~/.local/bin/ci и тема${UNINSTALL ? ' — ссылки удалены' : ''}`);

  const settingsFile = path.join(dir, 'settings.json');
  const statusLine = { type: 'command', command: `bash '${path.join(KIT, 'settings', 'statusline.sh')}'`, padding: 0, refreshInterval: 60 };
  const kitSettings = readJson(path.join(KIT, 'settings', 'claude.json'));
  const kitHooks = JSON.parse(fs.readFileSync(path.join(KIT, 'settings', 'hooks.json'), 'utf8'), (key, value) =>
    typeof value === 'string' ? value.replaceAll('{{KIT}}', KIT) : key.startsWith('$') ? undefined : value,
  );
  const current = readJson(settingsFile);
  if (UNINSTALL) {
    const cleaned = mergeHooks(claudeExtras(current, { statusLine, uninstall: true }), kitHooks, true, KIT);
    if (!Object.keys(cleaned.hooks).length) delete cleaned.hooks;
    if (write(settingsFile, json(cleaned))) done('~/.claude/settings.json: хуки и статусная строка agent-kit убраны');
  } else {
    const merged = mergeHooks(claudeExtras(mergeSettings(current, kitSettings), { statusLine, bypass: CHOICE.bypass }), kitHooks, false, KIT);
    if (write(settingsFile, json(merged))) {
      const parts = ['настройки автора', 'запреты чтения секретов и подтверждение опасных команд', 'хуки'];
      if (merged.statusLine?.command === statusLine.command) parts.push('статусная строка');
      if (CHOICE.bypass) parts.push('режим bypass permissions');
      done(`~/.claude/settings.json: ${parts.join(', ')}`);
    }
    if (current.statusLine && current.statusLine.command !== statusLine.command)
      warn('Claude: у тебя своя статусная строка — оставлена; строка agent-kit: settings/statusline.sh');
    const missing = Object.entries(TOOLS).filter(([bin]) => !has(bin));
    if (missing.length)
      warn(`не найдены ${missing.map(([bin]) => bin).join(', ')} — хуки и правила на них рассчитывают (macOS: brew install ${missing.map(([, pkg]) => pkg).join(' ')})`);
    if (has('rtk')) warn('RTK: если ещё не подключён к Claude Code — выполни rtk init -g (он ставит свой хук и RTK.md)');
    if (!has('ci')) warn('~/.local/bin нет в PATH — добавь, иначе команда ci не найдётся');
  }

  if (!has('claude')) {
    warn('claude CLI не найден — плагин не установлен; после установки Claude Code запусти установщик снова');
    return;
  }
  if (UNINSTALL) {
    run('claude', ['plugin', 'uninstall', 'agent-kit@agent-kit', '--scope', 'user'], { allowFail: true });
    run('claude', ['plugin', 'marketplace', 'remove', 'agent-kit'], { allowFail: true });
    done('Claude: плагин agent-kit удалён');
    return;
  }
  // add и install успешны и для уже установленного плагина, поэтому обновление — всегда.
  run('claude', ['plugin', 'marketplace', 'add', KIT, '--scope', 'user'], { allowFail: true });
  run('claude', ['plugin', 'marketplace', 'update', 'agent-kit'], { allowFail: true });
  const installed = run('claude', ['plugin', 'install', 'agent-kit@agent-kit', '--scope', 'user'], { allowFail: true });
  run('claude', ['plugin', 'update', 'agent-kit@agent-kit', '--scope', 'user'], { allowFail: installed.status === 0 });
  const version = readJson(path.join(dir, 'plugins', 'installed_plugins.json')).plugins?.['agent-kit@agent-kit']?.[0]?.version;
  const head = spawnSync('git', ['-C', KIT, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).stdout.trim();
  if (!DRY && version && head && !head.startsWith(version))
    warn(`Claude: плагин agent-kit остался на версии ${version}, а в репозитории ${head.slice(0, 12)} — выполни claude plugin update agent-kit@agent-kit`);
  else done(`Claude: плагин agent-kit${version ? ` ${version}` : ''} (kickoff, take, lesson, агенты, хуки)`);

  // Сторонние плагины автора — из их собственных маркетплейсов; сбой одного не останавливает установку.
  for (const { source } of Object.values(kitSettings.extraKnownMarketplaces ?? {}))
    run('claude', ['plugin', 'marketplace', 'add', source.repo, '--scope', 'user'], { allowFail: true });
  const failed = Object.keys(kitSettings.enabledPlugins ?? {}).filter(
    (plugin) => run('claude', ['plugin', 'install', plugin, '--scope', 'user'], { allowFail: true }).status !== 0,
  );
  if (failed.length) warn(`плагины не установлены: ${failed.join(', ')} — поставь вручную: claude plugin install <имя>`);
  else done(`Claude: плагины ${Object.keys(kitSettings.enabledPlugins ?? {}).map((plugin) => plugin.split('@')[0]).join(', ')}`);
}

// ---------- Codex ----------
function installCodex() {
  const dir = path.join(HOME, '.codex');
  const rules = fs.readFileSync(path.join(KIT, 'rules', 'AGENTS.md'), 'utf8');
  if (managedFile(path.join(dir, 'AGENTS.md'), UNINSTALL ? null : rules))
    done(`~/.codex/AGENTS.md: ${UNINSTALL ? 'блок удалён' : 'общие правила'}`);

  const skillsDir = path.join(KIT, 'plugins', 'agent-kit', 'skills');
  for (const name of fs.readdirSync(skillsDir)) link(path.join(skillsDir, name), path.join(HOME, '.agents', 'skills', name));
  const agentsDir = path.join(KIT, 'codex', 'agents');
  for (const name of fs.readdirSync(agentsDir)) link(path.join(agentsDir, name), path.join(dir, 'agents', name));
  done(`Codex: скиллы agent-kit в ~/.agents/skills, агенты в ~/.codex/agents${UNINSTALL ? ' — удалены' : ''}`);

  const scripts = path.join(KIT, 'plugins', 'agent-kit', 'hooks', 'scripts');
  const kitHooks = {
    hooks: {
      UserPromptSubmit: [{ hooks: [{ type: 'command', command: `python3 -B '${scripts}/owner-feedback.py'`, timeout: 10 }] }],
      Stop: [{ hooks: [{ type: 'command', command: `python3 -B '${scripts}/done-gate.py'`, timeout: 15 }] }],
    },
  };
  const hooksFile = path.join(dir, 'hooks.json');
  if (write(hooksFile, json(mergeHooks(readJson(hooksFile), kitHooks, UNINSTALL))))
    done(`Codex: хуки ~/.codex/hooks.json${UNINSTALL ? ' удалены' : ''}`);

  if (UNINSTALL) return;
  const configFile = path.join(dir, 'config.toml');
  const config = exists(configFile) ? fs.readFileSync(configFile, 'utf8') : '';
  const next = enableCodexHooks(config);
  if (next === null) warn('Codex: ~/.codex/config.toml — не удалось однозначно включить хуки; добавь в секцию [features] строку hooks = true вручную');
  else if (write(configFile, next)) done('Codex: включены хуки ([features] hooks = true)');
  warn('Codex: при первом запуске проверь доверие к хукам agent-kit (/hooks) — без него они не работают');
}

// ---------- Сторонние скиллы ----------
function installSkills(agents) {
  if (args['no-skills'] || UNINSTALL || !agents.length) return;
  const manifest = readJson(path.join(KIT, 'skills.json'));
  const wanted = CHOICE.groups?.includes('all')
    ? Object.keys(manifest.groups)
    : (CHOICE.groups ?? Object.keys(manifest.groups).filter((g) => manifest.groups[g].default));
  const unknown = wanted.filter((g) => !manifest.groups[g]);
  if (unknown.length) throw new Error(`Неизвестные группы: ${unknown.join(', ')}. Есть: ${Object.keys(manifest.groups).join(', ')}`);
  const bySource = {};
  for (const g of wanted)
    for (const [repo, names] of Object.entries(manifest.groups[g].sources)) {
      bySource[repo] ??= new Set();
      for (const name of names) bySource[repo].add(name);
    }
  for (const [repo, names] of Object.entries(bySource)) {
    const r = run('npx', ['-y', manifest.cli, 'add', repo, '-g', '-y', '-a', ...agents, '-s', ...names], { allowFail: true });
    if (r.status === 0) done(`скиллы ${repo}: ${[...names].join(', ')}`);
    else warn(`скиллы ${repo} не установлены (exit ${r.status}): ${(r.stderr || r.stdout).trim().split('\n').slice(-3).join(' ')}`);
  }
}

function main() {
  if (process.platform === 'win32') throw new Error('Windows не поддерживается напрямую — запусти установщик в WSL');
  if (/\s/.test(KIT)) throw new Error(`путь к agent-kit содержит пробел (${KIT}) — склонируй в ~/.agent-kit`);
  const only = args.only;
  const doClaude = only ? only === 'claude' : true;
  const doCodex = only ? only === 'codex' : has('codex') || exists(path.join(HOME, '.codex'));
  if (!['claude', 'codex', undefined].includes(only)) throw new Error('--only=claude или --only=codex');
  log(`agent-kit: ${KIT}\nHOME: ${HOME}${DRY ? '\nрежим: dry-run' : ''}\n`);
  const head = spawnSync('git', ['-C', KIT, 'rev-parse', 'HEAD'], { encoding: 'utf8' }).stdout.trim();
  if (!UNINSTALL && SAVED.commit && head && SAVED.commit !== head) {
    const news = spawnSync('git', ['-C', KIT, 'log', '--no-merges', '--format=  • %s', `${SAVED.commit}..${head}`], { encoding: 'utf8' });
    if (news.status === 0 && news.stdout.trim()) log(`Что нового с прошлой установки:\n${news.stdout.trimEnd()}\n`);
  }
  if (SAVED.groups || SAVED.bypass) log(`С учётом прошлой установки: группы ${(CHOICE.groups ?? ['по умолчанию']).join(',')}${CHOICE.bypass ? ', bypass' : ''}\n`);
  if (doClaude) installClaude();
  if (doCodex) installCodex();
  installSkills([doClaude && 'claude-code', doCodex && 'codex'].filter(Boolean));
  if (!DRY) {
    if (UNINSTALL) fs.rmSync(STATE_FILE, { force: true });
    else {
      fs.mkdirSync(path.dirname(STATE_FILE), { recursive: true });
      fs.writeFileSync(STATE_FILE, json({ groups: CHOICE.groups, bypass: CHOICE.bypass, commit: head || undefined }));
    }
  }
  log(`\n${report.join('\n') || 'изменений нет'}`);
  if (!DRY && exists(BACKUP)) log(`\nБэкап изменённых файлов: ${BACKUP}`);
  if (UNINSTALL && doClaude) log('\nВ ~/.claude/settings.json остались добавленные правила permissions и attribution — убери вручную, если не нужны (бэкап до установки — в ~/.agent-kit-backups).');
  if (!UNINSTALL) log('\nПерезапусти Claude Code / Codex. Проверка: в новой сессии спроси «какие правила agent-kit ты видишь?» и набери /agent-kit:kickoff');
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  try {
    main();
  } catch (error) {
    console.error(`\n✗ ${error.message}`);
    process.exitCode = 1;
  }
}
