"""Where everything is. Import this first: it puts the renderers on the path.
On the author's PC the app shares its renderers, templates and sounds with the /ytclips skill. The download (made by build.py, which adds the
file "packed") brings its own, and keeps what belongs to the user in AppData and Videos."""
import json, os, shutil, subprocess, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
PACKED = os.path.isfile(os.path.join(HERE, "packed"))
HOME = os.path.expanduser("~")
SETTINGS = None
WHISPER = ["whisper-ctranslate2"]


def copy_new(source, target):
    """Files the user does not have yet; their own and changed ones stay."""
    os.makedirs(target, exist_ok=True)
    for f in os.listdir(source):
        if not os.path.exists(os.path.join(target, f)):
            shutil.copyfile(os.path.join(source, f), os.path.join(target, f))


def theirs(key, folder, new):
    if os.path.isdir(settings.get(key) or ""):
        return settings[key]
    copy_new(new, folder)
    return folder


def videos():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
        return os.path.expandvars(winreg.QueryValueEx(k, "My Video")[0])


def claude():
    """Claude Code on this PC, installed and signed in by the user: this app never handles a login."""
    found = shutil.which("claude.exe")
    if not found:
        raise RuntimeError("Claude Code was not found on this PC. Install it from claude.com/claude-code, open it once to sign in, then try again.")
    return found


def claude_state():
    try:
        r = subprocess.run([claude(), "auth", "status"], capture_output=True, text=True, encoding="utf8", errors="replace", timeout=30)
        return "ready" if json.loads(r.stdout).get("loggedIn") else "signed out"
    except RuntimeError:
        return "missing"
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        return "unknown"


def save(**new):
    global settings
    settings = {**settings, **new}
    with open(SETTINGS + ".tmp", "w", encoding="utf8") as f:
        json.dump(settings, f, ensure_ascii=False, indent=1)
    os.replace(SETTINGS + ".tmp", SETTINGS)


def follow(pid):
    """Stop when the window's program stops, however it stops."""
    import ctypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype, k.WaitForSingleObject.argtypes = ctypes.c_void_p, [ctypes.c_void_p, ctypes.c_uint32]
    handle = k.OpenProcess(0x100000, False, pid)

    def wait():
        if handle:
            k.WaitForSingleObject(handle, 0xFFFFFFFF)
        os._exit(0)
    threading.Thread(target=wait, daemon=True).start()


def update_downloader():
    """Video sites change often and only a recent yt-dlp keeps up, so it gets its own update once a week."""
    exe = os.path.join(DATA, "tools", "yt-dlp.exe")
    if time.time() - os.path.getmtime(exe) > 7 * 86400:
        subprocess.run([exe, "-U"], capture_output=True, stdin=subprocess.DEVNULL)
        os.utime(exe)


if PACKED:
    DATA = os.environ.get("CLIP_FIXER_DATA") or os.path.join(os.environ["LOCALAPPDATA"], "Clip Fixer")
    os.makedirs(DATA, exist_ok=True)
    if "--parent" in sys.argv:   # no console to print to
        sys.stdout = sys.stderr = open(os.path.join(DATA, "log.txt"), "w", encoding="utf8", buffering=1)
    SETTINGS = os.path.join(DATA, "settings.json")
    try:
        with open(SETTINGS, encoding="utf8") as f:
            settings = json.load(f)
    except (OSError, ValueError):
        settings = {}
    ROOT = settings.get("clips") or os.path.join(videos(), "Clip Fixer")
    try:
        os.makedirs(ROOT, exist_ok=True)
    except OSError:   # for example a USB drive that is not plugged in
        ROOT = os.path.join(videos(), "Clip Fixer")
        os.makedirs(ROOT, exist_ok=True)
    SKILL = os.path.join(HERE, "clip")
    SHEET = settings.get("rules") or os.path.join(DATA, "my rules.md")
    # settings.json can name folders the user already has; nothing is ever added to those
    SOUNDS, STYLES = (theirs(k, os.path.join(DATA, k), new) for k, new in (("sounds", os.path.join(HERE, "sounds")), ("styles", os.path.join(SKILL, "styles"))))
    copy_new(os.path.join(HERE, "..", "tools", "own"), os.path.join(DATA, "tools"))
    os.environ.update(CLIP_SOUNDS=SOUNDS, CLIP_STYLES=STYLES, HF_HOME=os.path.join(DATA, "speech"), HF_HUB_DISABLE_SYMLINKS_WARNING="1", PYTHONUTF8="1",
                      PATH=os.pathsep.join([os.path.join(DATA, "tools"), os.path.abspath(os.path.join(HERE, "..", "tools")), os.environ["PATH"], os.path.join(HOME, ".local", "bin")]))
    WHISPER = [sys.executable, "-c", "from whisper_ctranslate2.whisper_ctranslate2 import main; main()"]
    SPEECH_NOTE = ". The first time, this also downloads the speech model (150 MB)" if not os.path.isdir(os.path.join(DATA, "speech")) else ""
else:
    ROOT = os.path.join(HOME, "Videos", "clips").replace("\\", "/")
    SHEET = "C:/vault/claude/clip reference sheet.md"   # the user's own rules, from every comment they made on a clip
    SKILL = os.path.join(HOME, ".claude", "skills", "clip")
    SPEECH_NOTE = ""
sys.path.insert(0, SKILL)
