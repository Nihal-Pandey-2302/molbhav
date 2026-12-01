#!/usr/bin/env bash
# Burn captions into a raw screen recording and export a shareable mp4.
# Usage: demo/export.sh RAW_VIDEO CAPTIONS_SRT OUT_MP4
set -euo pipefail
raw=${1:?raw video}; srt=${2:?captions.srt}; out=${3:?out.mp4}
style="FontName=DejaVu Sans,FontSize=22,Outline=2,Shadow=0,MarginV=40,Alignment=2"
ffmpeg -y -hide_banner -loglevel error -i "$raw" \
  -vf "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,subtitles=${srt}:force_style='${style}'" \
  -c:v libx264 -preset medium -crf 20 -pix_fmt yuv420p -c:a aac -b:a 128k -movflags +faststart "$out"
ffprobe -v error -show_entries format=duration -of csv=p=0 "$out"
