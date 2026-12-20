---
name: telegram-bots
description: Builds and fixes Telegram bots with grammY (TypeScript) and the Bot API — handlers, keyboards and callbacks, bot message text and layout, custom emoji, broadcasts within rate limits, webhooks, payments, idempotent update handling, Mini Apps, and checking how a message renders on a device. Use for any bot code, bot text, mailing or bot bug. Triggers - бот, телеграм, рассылка, кнопки бота, Mini App, оплата в боте.
---

# Telegram bots

The Bot API changes several times a year. Before using a method, field or limit, check `https://core.telegram.org/bots/api` and `https://grammy.dev` for the current version (skill `source-driven-development`); memory is stale here.

## Project rules first

Message style is a product decision. Before writing or changing user-facing bot text, open the project's message rules and build messages only through its helpers (heading/card/rich builders, emoji registry). A hand-written string that bypasses the helper is a defect even if it looks the same.

## Architecture

- Handlers are thin: parse the update, call a domain service, render through the helpers. No business logic, SQL or pricing inside `bot.on(...)`.
- Process each update at most once: store `update_id` or a business idempotency key before side effects. Webhooks retry on timeout, and a retried payment or grant must not apply twice.
- Long work never blocks the update: `answerCallbackQuery` within seconds, a chat action or "working" state, then queue/worker and edit the message.
- Multi-step input uses `@grammyjs/conversations` or sessions with a persistent storage adapter, not global maps.
- `bot.catch` logs update id, chat id and handler name; the user sees a short friendly message, never a stack trace.
- Production webhook: HTTPS on 443/80/88/8443, `secret_token` checked on every request (`X-Telegram-Bot-Api-Secret-Token`), `drop_pending_updates` only on purpose. One process owns a token: two pollers, or a poller plus a webhook, fight each other.

## Messages and buttons

- Escape user content (HTML mode needs `&lt;`, `&amp;`, `&gt;`) or use grammY `fmt`, so a name with `<` or `_` cannot break a message.
- Limits that fail silently: text 4096 chars, caption 1024, `callback_data` 1–64 bytes (keep a short id, look the payload up on the server). Recheck current values in the docs.
- Every callback handler calls `answerCallbackQuery`; a button that starts an action is idempotent and disables itself or edits the message after the first press.
- Custom emoji in bot messages need the bot owner's Telegram Premium; use the project's registered ids and fall back deliberately.
- A plain `@username` inside entities is not reliably clickable: use `https://t.me/username` or a mention entity and verify after sending.
- Photos: ≤10 MB, width+height ≤ 10000, aspect ratio ≤ 20. Text that must stay readable on a phone goes in the message, not into small text on the image.

## Broadcasts

- Free limit about 30 messages/s overall, 1/s per chat, 20/min per group. Use a rate-limited queue (`@grammyjs/transformer-throttler` or the project's sender) and honour `retry_after` on 429.
- `403 bot was blocked`: mark the user inactive, never retry.
- Before a mass send: send the exact message to the owner or a test chat, get explicit approval, store the message id, keep a resumable cursor so a crash does not resend to everyone.

## Payments and Mini Apps

- Digital goods inside Telegram fall under Telegram's payment rules (Stars); external acquirers have their own. Follow the decision recorded in the project and flag conflicts to the owner instead of choosing quietly.
- Payment handlers verify the provider's signature, are idempotent by provider payment id, and grant entitlements in one transaction with the payment record.
- Mini App: validate `initData` on the server (HMAC with the bot token) on every request; never trust a user id sent by the client.

## Verification

Unit tests prove logic, not appearance. For text and layout changes, send the message to a test chat through the real sender path, read it back from the API response (entities, rich message), and look at it in a Telegram client (desktop screenshot or computer use). Report what was checked and where.
