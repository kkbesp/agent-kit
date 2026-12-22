import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import { claudeExtras, enableCodexHooks, mergeHooks, mergeSettings, resolveChoice, upsertBlock } from '../install.mjs';

test('обновление без флагов повторяет прошлый выбор, флаги его меняют', () => {
  const saved = { groups: ['core', 'vue'], bypass: true };
  assert.deepEqual(resolveChoice({}, saved), { groups: ['core', 'vue'], bypass: true });
  assert.deepEqual(resolveChoice({ groups: 'core,react' }, saved), { groups: ['core', 'react'], bypass: true });
  assert.deepEqual(resolveChoice({}, {}), { groups: undefined, bypass: false });
});

test('блок правил добавляется, обновляется и удаляется, личный текст сохраняется', () => {
  const personal = '# Мои правила\n\nОтвечай кратко.\n';
  const once = upsertBlock(personal, '@/kit/rules/AGENTS.md');
  assert.match(once, /^<!-- agent-kit:begin[^\n]*\n@\/kit\/rules\/AGENTS.md\n<!-- agent-kit:end -->\n\n# Мои правила/);
  const twice = upsertBlock(once, '@/other/AGENTS.md');
  assert.equal(twice.match(/agent-kit:begin/g).length, 1);
  assert.match(twice, /@\/other\/AGENTS.md/);
  assert.ok(twice.endsWith(personal));
  assert.equal(upsertBlock(twice, null), personal);
  assert.equal(upsertBlock('', 'x'), upsertBlock(upsertBlock('', 'x'), 'x'));
});

test('настройки: списки объединяются, значения пользователя не перезаписываются', () => {
  const user = { model: 'opus', attribution: { commit: 'mine' }, permissions: { ask: ['Bash(rm:*)'] } };
  const kit = { $comment: 'x', attribution: { commit: '', pr: '' }, permissions: { ask: ['Bash(rm:*)', 'Bash(dd:*)'], deny: ['Read(.env)'] } };
  const merged = mergeSettings(user, kit);
  assert.deepEqual(merged, {
    model: 'opus',
    attribution: { commit: 'mine', pr: '' },
    permissions: { ask: ['Bash(rm:*)', 'Bash(dd:*)'], deny: ['Read(.env)'] },
  });
  assert.deepEqual(mergeSettings(merged, kit), merged);
});

test('статусная строка ставится, чужая сохраняется; bypass только по флагу; uninstall убирает только своё', () => {
  const line = { type: 'command', command: "bash '/kit/settings/statusline.sh'" };
  const plain = claudeExtras({ permissions: { ask: ['x'] } }, { statusLine: line });
  assert.deepEqual(plain, { permissions: { ask: ['x'] }, statusLine: line });
  const bypass = claudeExtras(plain, { statusLine: line, bypass: true });
  assert.deepEqual(bypass.permissions, { ask: ['x'], defaultMode: 'bypassPermissions' });
  assert.equal(bypass.skipDangerousModePermissionPrompt, true);
  const own = { statusLine: { type: 'command', command: '~/my.sh' } };
  assert.deepEqual(claudeExtras(own, { statusLine: line }), own);
  assert.deepEqual(claudeExtras(own, { statusLine: line, uninstall: true }), own);
  assert.equal(claudeExtras(plain, { statusLine: line, uninstall: true }).statusLine, undefined);
});

test('хуки Codex: повторная установка не дублирует, чужие хуки сохраняются, uninstall убирает только свои', () => {
  const user = { hooks: { Stop: [{ hooks: [{ type: 'command', command: 'notify.sh' }] }] } };
  const kit = { hooks: { Stop: [{ hooks: [{ type: 'command', command: "python3 '/x/agent-kit/done-gate.py'" }] }] } };
  const once = mergeHooks(user, kit);
  const twice = mergeHooks(once, kit);
  assert.deepEqual(twice, once);
  assert.equal(once.hooks.Stop.length, 2);
  assert.deepEqual(mergeHooks(twice, kit, true), user);
});

test('хуки Claude: свои записи узнаются по пути установки, а не по имени папки', () => {
  const user = { model: 'opus', hooks: { PreToolUse: [{ matcher: 'Bash', hooks: [{ type: 'command', command: 'rtk hook claude' }] }] } };
  const kit = { hooks: { PreToolUse: [{ matcher: 'Bash', hooks: [{ type: 'command', command: "python3 -B '/opt/kit/hooks/sharp-tools.py'" }] }] } };
  const once = mergeHooks(user, kit, false, '/opt/kit');
  assert.deepEqual(mergeHooks(once, kit, false, '/opt/kit'), once);
  assert.equal(once.hooks.PreToolUse.length, 2);
  assert.equal(once.model, 'opus');
  assert.deepEqual(mergeHooks(once, kit, true, '/opt/kit'), user);
});

test('повреждённый блок (begin без end) не дублируется, а останавливает установку', () => {
  const broken = upsertBlock('', 'x').replace('<!-- agent-kit:end -->', '');
  assert.throws(() => upsertBlock(broken, 'y'), /повреждён/);
});

test('config.toml Codex: хуки включаются, неоднозначный конфиг не трогается', () => {
  assert.equal(enableCodexHooks(''), '[features]\nhooks = true\n');
  assert.equal(enableCodexHooks('model = "x"\n'), 'model = "x"\n\n[features]\nhooks = true\n');
  assert.equal(enableCodexHooks('[features]  # флаги\nfoo = 1\n\n[tui]\nx = 1\n'), '[features]  # флаги\nhooks = true\nfoo = 1\n\n[tui]\nx = 1\n');
  const on = '[features]\nhooks = true\n';
  assert.equal(enableCodexHooks(on), on);
  assert.equal(enableCodexHooks('[features]\nhooks = false\n'), null);
  assert.equal(enableCodexHooks('[features]\na=1\n[features]\nb=2\n'), null);
  assert.equal(enableCodexHooks('[tui]\nhooks = true\n'), '[tui]\nhooks = true\n\n[features]\nhooks = true\n');
});

test('агенты Claude и Codex получают один и тот же текст', () => {
  for (const name of ['build', 'deep', 'quick', 'verifier']) {
    const md = fs.readFileSync(new URL(`../plugins/agent-kit/agents/${name}.md`, import.meta.url), 'utf8');
    const toml = fs.readFileSync(new URL(`../codex/agents/${name}.toml`, import.meta.url), 'utf8');
    const body = md.split(/^---$/m).slice(2).join('---').trim();
    assert.equal(toml.match(/developer_instructions = """\n([\s\S]*?)"""/)[1].trim(), body, name);
  }
});

test('шаблон настроек: основная модель — opus, Fable не упоминается', () => {
  const text = fs.readFileSync(new URL('../settings/claude.json', import.meta.url), 'utf8');
  assert.equal(JSON.parse(text).model, 'opus');
  assert.doesNotMatch(text, /fable/i);
});
