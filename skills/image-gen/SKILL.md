---
name: image-gen
description: Generates and edits images (illustration, icon, banner, cover, hero visual, sticker, logo draft, photo edit, background swap) through the OpenRouter Image API with GPT Image 2.6, Nano Banana 2.1, Seedream 5.5 or FLUX 3. Saves files to disk and reports the cost. Supports reference images, markup edits, transparent backgrounds and GIFs.
when_to_use: The owner asks to generate, draw, edit, restyle or upscale a picture. Triggers - сгенерируй картинку, нарисуй, иллюстрация, обложка, баннер, иконка, логотип, отредактируй фото, поменяй фон, картинка для поста.
---

# Image generation (OpenRouter)

Each paid call spends the owner's OpenRouter key (it has a spending cap). Free: `models`, `price`, `balance`, `gen --dry-run`. Paid: `gen` without `--dry-run`.

Script `~/.claude/skills/image-gen/scripts/imagegen.py` (stdlib only). The key comes from `$OPENROUTER_API_KEY` or Keychain `openrouter-token`: never print it or ask for it in chat. It needs network; if the sandbox blocks it, run outside the sandbox.

## Models (`-m`)

| Need | Model | Notes |
| --- | --- | --- |
| Quality, text on image, complex scenes, edits (default) | `sunburst` = `openai/gpt-image-2.6-sunburst` | `-q low..max`, `-a`, up to 16 refs, `--markup`, transparent bg, GIF |
| Same family, faster drafts | `flare` | same params and price |
| Cheaper photoreal, 4K | `banana` = `google/gemini-nano-banana-2.1` | `-r 1K/2K/4K`, no `quality`, n=1, up to 14 refs |
| Flat cheap price | `seedream` = `bytedance-seed/seedream-5-5` | $0.02, $0.035 hi-res, `-r` up to 2K |
| Artistic style | `flux` = `black-forest-labs/flux-3-image` | $0.048 at 1K, $0.61 at 4K |

The list changes. When a call fails, run `imagegen.py models <filter>` and `imagegen.py price <model>` instead of trusting this table.

## Cost

- GPT Image 2.6 at 1024 px: low about $0.02, medium $0.04, high $0.05, max $0.21; references and wide ratios cost more.
- Drafts use `-q medium`, finals `-q high`. `xhigh`/`max`, `-n` above 1, 4K: only on request or after naming the estimate.
- A batch over about $0.30 in total: state the estimate and wait for a yes.
- Report `cost_usd` from the output after every generation.
- A timed-out request may still be billed: check `balance` before retrying. HTTP 402 and 502 are not billed.

## Workflow

1. Ask only what changes the picture (purpose, aspect, text on it, style); otherwise pick defaults.
2. Write the prompt in English (text rendered on the image keeps its language): subject, setting, composition and framing, light and palette (hex for brand colors), medium or style genre (no living artists), exact text in quotes, constraints ("no watermark"). For edits say what to keep first, then one change per pass. A long prompt goes to a file in the scratchpad: `--prompt-file`.
3. When unsure about parameters, run `gen ... --dry-run`: it validates them against the model for free.
4. Generate. The output is JSON with `files`, `cost_usd`, `meta` (sidecar with prompt and params).
5. Open every file with Read and check spelling, anatomy, artifacts, composition and the requested details. Never hand over an unseen image.
6. Fix by editing, not re-rolling: pass the previous file as `--ref` with "keep everything, change only ...". For an exact area use `--markup` (transparent PNG of the first ref's size, painted where the change goes).
7. Report path, model, cost, and one or two concrete improvements.

Save with `-o`: a project's existing assets folder (`public/images`, `assets/`), never the repo root; otherwise the default `~/Pictures/ai-images`. Give project assets a meaningful `--name`.

## Commands

```bash
G=~/.claude/skills/image-gen/scripts/imagegen.py
python3 $G gen "prompt" -q high -a 16:9
python3 $G gen --prompt-file /abs/prompt.txt -q medium -a 4:5 --dry-run
python3 $G gen "same product on a white studio background" --ref photo.jpg -q high
python3 $G gen "flat app icon, ..." -q high -a 1:1 --background transparent -f png
python3 $G gen "..." -m banana -r 2K -a 16:9
python3 $G gen "4-frame loop of ..." -f gif --frames 8 --frame-ms 120 -a 1:1
python3 $G models gpt-image ; python3 $G price sunburst ; python3 $G balance
```

## Limits

- Provider moderation applies: no real private people's likeness, sexual content, or real brands' logos passed off as genuine.
- References are uploaded to OpenRouter and the provider. Ask before sending private photos or documents.
