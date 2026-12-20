---
name: screen-video
description: Records and edits screen videos. Browser demos are recorded in Cra with the `cra` CLI, native apps and the desktop with `screencapture` or ffmpeg avfoundation, editing (trim, crop, speed, concat, captions, GIF, compress for Telegram) with ffmpeg, polished motion edits with Remotion.
when_to_use: The owner asks to record a demo, screencast, walkthrough or bug repro video, or to cut, join, subtitle or compress a video. Triggers - запиши видео, запись экрана, скринкаст, демо-видео, обрежь видео, склей, субтитры, сожми видео, гифка.
---

# Screen video

The result must be smooth, readable on a phone, without dead seconds, stray tabs, notifications or secrets on screen. Look at frames of the result before handing it over.

## Capture path

| What | Tool |
| --- | --- |
| Click-through demo of a web app, site, admin panel | Cra via `cra` (below): frames of a windowless page assembled by ffmpeg; page only, no browser UI, a few fps |
| Browser demo with smooth motion (animation, drag, scroll) | `screencapture -v -R` over the Cra window |
| Native app (Telegram desktop, simulator, terminal) or the whole screen | `screencapture -v` or ffmpeg `avfoundation` |
| Animated explainer, titles, intro/outro, data-driven video | Remotion, skill `remotion-best-practices`; render with `npx remotion render`, project in the repo's tooling or artifacts dir, never the root; recorded MP4 as `<OffthreadVideo>` |

## Browser recording (Cra)

CLI basics are in skill `cra`. Prepare the scenario first (test account, data, viewport), open a windowless page in a session of its own, record frames in a background loop while the scenario runs, then assemble.

```bash
export CRA_SESSION=rec-<name> CRA_SESSION_KEEP=900
OUT=/abs/.artifacts/video/<name>; mkdir -p "$OUT/frames"
T=$(cra tab_open url=https://... windowless=true clean=true width=1440 height=900 deviceScaleFactor=2 | jq -r .tabId)
# mobile: width=390 height=844 deviceScaleFactor=3 mobile=true; signed-in cabinet: space=<name> instead of clean=true
cra page_wait tabId=$T text="..."   # real content, not a timeout

# recorder: one frame per page_screenshot with its time, until $OUT/stop exists
( n=0; while [ ! -e "$OUT/stop" ]; do
    f=$(cra page_screenshot tabId=$T format=jpeg | sed -n 's/^Image saved to //p')
    [ -n "$f" ] && mv "$f" "$OUT/frames/$(printf %05d $n).jpg" && echo "$(perl -MTime::HiRes=time -e 'printf "%.3f", time') $n" >> "$OUT/times"; n=$((n+1))
  done ) &

# scenario: page_click / page_fill / page_press / page_navigate with humanize=true label="..."
# (the visible agent cursor shows what happens); leave reading time between meaningful steps

touch "$OUT/stop"; wait
awk -v d="$OUT/frames" 'NR>1{printf "file %s/%05d.jpg\nduration %.3f\n", d, p, $1-t} {t=$1; p=$2} END{printf "file %s/%05d.jpg\n", d, p}' "$OUT/times" > "$OUT/frames.txt"
cra close
ffmpeg -hide_banner -loglevel error -y -f concat -safe 0 -i "$OUT/frames.txt" \
  -vf "fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2" -c:v libx264 -crf 18 -pix_fmt yuv420p -movflags +faststart "$OUT/raw.mp4"
```

- `page_screenshot` caps the long side at 1280 px; for sharper frames add `nativeResolution=true format=png` (slower).
- While the recorder runs, an action can fail with "Tab is busy with another MCP action": repeat it (`until cra page_click ...; do sleep 0.2; done`).
- Sign-in, 2FA or captcha need the owner. Never record the owner's own tabs.

## Desktop and native apps (macOS)

- The terminal app needs the Screen Recording permission (System Settings, Privacy & Security). A black frame or an error means ask the owner to grant it; do not loop.
- Fixed length: `screencapture -v -V 20 -x out.mov` (no sound); area: `-R x,y,w,h`.
- ffmpeg: `ffmpeg -f avfoundation -list_devices true -i ""`, then `ffmpeg -f avfoundation -capture_cursor 1 -framerate 30 -i "<screen index>:none" -t 20 -c:v libx264 -crf 20 -pix_fmt yuv420p out.mp4`.
- Before recording close unrelated windows, enable Do Not Disturb, hide tokens, emails and personal chats.

## Editing

Commands for trim, crop, speed, concat, captions, fade, GIF, poster, Telegram compression: [ffmpeg.md](ffmpeg.md).

## Before handing over

1. `ffprobe`: duration, size and codec as expected.
2. `ffmpeg -i out.mp4 -vf "fps=1,scale=640:-1,tile=4x3" -frames:v 1 contact.png`, then open `contact.png` with Read. No blank frames, stray UI, cut-off text or personal data.
3. Report path, duration, resolution, size and what the video shows. Delete raw frames and intermediates unless asked to keep them.
