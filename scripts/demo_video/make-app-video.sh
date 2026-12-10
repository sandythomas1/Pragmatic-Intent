#!/usr/bin/env bash
# Builds outputs/demo/video/demo-app.mp4 from outputs/demo/video/app-raw.webm: title card, the
# recording upscaled to 1080p with light fades, end card. Run after scripts/demo_video/record-app.js.
# Needs ffmpeg and node on PATH. The card fonts default to Windows' Segoe UI; on macOS or Linux pass
# any TTF, e.g. BOLD_FONT=/Library/Fonts/Arial\ Bold.ttf REGULAR_FONT=/Library/Fonts/Arial.ttf.
set -euo pipefail
cd "$(dirname "$0")/../../outputs/demo/video"

BG="0x113A44"                                  # the deck's dark teal
BOLD="${BOLD_FONT:-C\\:/Windows/Fonts/segoeuib.ttf}"
REGULAR="${REGULAR_FONT:-C\\:/Windows/Fonts/segoeui.ttf}"
OUT="demo-app.mp4"

D=$(ffprobe -v error -show_entries format=duration -of csv=p=0 app-raw.webm)
KEEP=$(node -e "console.log(($D-0.6-0.4).toFixed(2))")   # drop 0.6 s page load and 0.4 s tail
FADE_OUT=$(node -e "console.log(($KEEP-0.4).toFixed(2))")

card() {  # card <seconds> <small label> <headline> <subtitle>
  echo "color=c=${BG}:s=1920x1080:d=$1:r=30,format=yuv420p,\
drawtext=fontfile='${REGULAR}':text='$2':fontcolor=0x8FD3CF:fontsize=34:x=(w-text_w)/2:y=h/2-150,\
drawtext=fontfile='${BOLD}':text='$3':fontcolor=white:fontsize=76:x=(w-text_w)/2:y=h/2-70,\
drawtext=fontfile='${REGULAR}':text='$4':fontcolor=0xCFE3E6:fontsize=38:x=(w-text_w)/2:y=h/2+50"
}

TITLE=$(card 3.5 "LIVE DEMO" "Does context help with indirect requests?" "Real test predictions, then Qwen2.5-7B live with the frozen prompt")
END=$(card 3 "TAKEAWAY" "Context is used, but exact meaning is hard" "Detection is easy. Interpretation is the bottleneck.")

ffmpeg -v error -y -i app-raw.webm -filter_complex "\
${TITLE},fade=t=in:st=0:d=0.4,fade=t=out:st=3.1:d=0.4[t];\
[0:v]trim=start=0.6:duration=${KEEP},setpts=PTS-STARTPTS,fps=30,scale=1920:1080:flags=lanczos,format=yuv420p,\
fade=t=in:st=0:d=0.4,fade=t=out:st=${FADE_OUT}:d=0.4[m];\
${END},fade=t=in:st=0:d=0.4,fade=t=out:st=2.5:d=0.5[e];\
[t][m][e]concat=n=3:v=1:a=0[v]" \
  -map "[v]" -an -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p -r 30 -movflags +faststart "$OUT"
echo "Wrote $OUT"
