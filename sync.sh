#!/bin/sh
# Copy the renderers and templates in use on this PC into the repo, then commit and push.   sh sync.sh "what changed"
set -e
cd "$(dirname "$0")"
from="$HOME/.claude/skills/clip"
mkdir -p clip/fonts clip/styles
cp "$from/pov_style.py" "$from/stream_style.py" "$from/clip_tools.py" "$from/font_info.py" clip/
cp "$from"/fonts/* clip/fonts/
for f in clip/styles/*.json; do cp "$from/styles/$(basename "$f")" "$f"; done   # only the templates already in the repo: a new one the user makes stays private
git add -A
git diff --cached --quiet || git commit -qm "${1:?say what changed}

Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>"
git push -q -u origin main
