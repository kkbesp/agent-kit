# ffmpeg recipes

Always `-hide_banner -loglevel error -y`; output `-c:v libx264 -pix_fmt yuv420p -movflags +faststart`; re-encode when cutting precisely.

| Task | Command |
| --- | --- |
| Inspect | `ffprobe -v error -show_entries format=duration:stream=codec_name,width,height,r_frame_rate -of compact in.mp4` |
| Trim | `ffmpeg -ss 00:00:02.5 -to 00:00:14 -i in.mp4 -c:v libx264 -crf 18 out.mp4` |
| Crop | `-vf "crop=w:h:x:y"` |
| Speed x2 | `-vf "setpts=PTS/2" -an` (with audio add `-af atempo=2`) |
| Speed up one dull part | trim it out, speed it, concat back |
| Concat, same codec | `printf "file '%s'\n" a.mp4 b.mp4 > list.txt; ffmpeg -f concat -safe 0 -i list.txt -c copy out.mp4` |
| Concat, different sizes | `-filter_complex "[0:v]scale=1920:-2,setsar=1[a];[1:v]scale=1920:-2,setsar=1[b];[a][b]concat=n=2:v=1:a=0"` |
| Burned captions | write `subs.srt`, then `-vf "subtitles=subs.srt:force_style='FontName=Inter,FontSize=22,Outline=1'"` |
| Text label | `-vf "drawtext=text='Шаг 1':fontfile=/System/Library/Fonts/Supplemental/Arial.ttf:x=40:y=40:fontsize=40:fontcolor=white:box=1:boxcolor=black@0.5:boxborderw=12"` |
| Zoom into a region | `zoompan` is jerky: crop and scale a trimmed piece, or use Remotion |
| Fade | `-vf "fade=t=in:st=0:d=0.4,fade=t=out:st=<dur-0.4>:d=0.4"` |
| GIF | `-vf "fps=12,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse" out.gif` |
| Poster frame | `ffmpeg -ss 1 -i in.mp4 -frames:v 1 poster.png` |
| Compress for Telegram | `-c:v libx264 -crf 26 -preset slow -vf "scale='min(1280,iw)':-2"`; bot uploads must stay under 50 MB |
