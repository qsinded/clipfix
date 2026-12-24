# Clip Fixer

Fix vertical clips by hand on a timeline: cuts, captions, sounds, big-camera moments and the white bar. It runs on your own PC, and only your PC can open it.

**Just want to use it?** Get the zip for Windows 10 or 11 from [Releases](https://github.com/qsinded/clipfix/releases), extract it and open `Clip Fixer.exe`. Finding moments and editing with Claude need [Claude Code](https://code.claude.com/docs/en/setup) on the PC, signed in with your own account.

## The code

Run `python server.py`, then open http://127.0.0.1:8765.

- `server.py`, `index.html`: the app
- `live.py`: talk to Claude in the app: it makes and edits the clip while you watch (needs Claude Code on the PC). It only gets five tools from the app: source, look, result, edit, style
- `brief.py`: reads a campaign's rules from its link, or from pasted text, into the `rules.txt` that every edit follows, after you check them
- `moments.py`: finds the hyped parts of a long video from its link (loudness, "most replayed", transcript) and drafts a clip from the one you pick
- `template.py`: makes a template from a video link (needs Claude Code on the PC)
- `config.py`: where clips, sounds and templates are
- `build.py`, `win/`, `sounds/`: make the download, with everything it needs inside
- `clip/`: the renderers, fonts and templates. The app reads them from `~/.claude/skills/clip`, so on a new PC copy this folder there.
- `test_*.py`: tests (`test_styles.py` compares against clips on the author's PC, so its first test only works there)
- `sync.sh`: copies the renderers and templates back into this repo and pushes

To add a caption font, drop its `.ttf` in `~/.claude/skills/clip/fonts` and restart the app. The fonts here are free to use (`OFL.txt`, `APACHE.txt`).

You also need Python 3.13 or newer, ffmpeg, yt-dlp and whisper-ctranslate2. Clips are read from `Videos\clips`, and sound effects from `Music\clips` (set `CLIP_SOUNDS` to use another folder, such as `sounds/`).
