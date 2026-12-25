"""Make the download: dist/ClipFixer-<version>-windows.zip. Needs uv, and the internet the first time.   sh sync.sh "..." && python build.py
Every outside file has a fixed version and checksum, so a changed file stops the build."""
import hashlib, os, re, shutil, subprocess, sys, urllib.request, zipfile

VERSION = "1.0.18"
HERE = os.path.dirname(os.path.abspath(__file__))
CACHE, OUT = os.path.join(HERE, "build"), os.path.join(HERE, "dist")
APP = os.path.join(OUT, "Clip Fixer")
GET = {   # name: (link, sha256)
    "python.zip": ("https://www.python.org/ftp/python/3.13.14/python-3.13.14-embed-amd64.zip", "90b4e5b9898b72d744650524bff92377c367f44bd5fbd09e3148656c080ad907"),
    "ffmpeg.zip": ("https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-full_build-shared.zip", "d010a19b78d5eae62dca8d4c7f195acd56dae8ed6fb85f72821edd9437da2898"),
    "yt-dlp.exe": ("https://github.com/yt-dlp/yt-dlp/releases/download/2026.12.12/yt-dlp.exe", "4ecf269cf8d492df9a1e5c8b52658a2b531bb18cb7739045229707fa3d8c76b6"),
    "deno.zip": ("https://github.com/denoland/deno/releases/download/v2.9.10/deno-x86_64-pc-windows-msvc.zip", "a450f28de01bcad49005eb4a1963883e871c19a0a1f642292882e5d079f3482d"),
}
PACKAGES = ["whisper-ctranslate2==0.5.9", "msvc-runtime"]   # the second: Microsoft files the first needs and a fresh Windows may not have
CODE = ["server.py", "config.py", "live.py", "connect.py", "moments.py", "brief.py", "template.py", "index.html"]


def get(name):
    link, want = GET[name]
    path = os.path.join(CACHE, name)
    if not os.path.isfile(path):
        print("Getting", link, flush=True)
        urllib.request.urlretrieve(link, path + ".part")
        os.replace(path + ".part", path)
    with open(path, "rb") as f:
        have = hashlib.file_digest(f, "sha256").hexdigest()
    if have != want:
        sys.exit(f"{name} is not the file this build expects: {have}")
    return path


def main():
    os.makedirs(CACHE, exist_ok=True)
    shutil.rmtree(APP, ignore_errors=True)
    app, runtime, tools, papers = (os.path.join(APP, x) for x in ("app", "runtime", "tools", "licenses"))
    for d in (app, os.path.join(tools, "own"), papers):
        os.makedirs(d)
    for f in CODE:
        shutil.copy(os.path.join(HERE, f), app)
    for d in ("clip", "sounds"):
        shutil.copytree(os.path.join(HERE, d), os.path.join(app, d), ignore=shutil.ignore_patterns("__pycache__", "*.jpg", "*.txt"))
    open(os.path.join(app, "packed"), "w").close()

    for d, _, names in os.walk(app):   # nothing in the download may depend on this PC
        for n in names:
            with open(os.path.join(d, n), "rb") as f:
                if re.search(rb"[/\\]Users[/\\]\w|" + os.path.basename(os.path.expanduser("~")).encode() + rb"[/\\]", f.read()):
                    sys.exit(f"{n} mentions a folder of this PC. Run sync.sh first, or fix it.")

    zipfile.ZipFile(get("python.zip")).extractall(runtime)
    os.remove(os.path.join(runtime, "python313._pth"))   # it would hide the app's own folder from Python
    shutil.move(os.path.join(runtime, "LICENSE.txt"), os.path.join(papers, "Python.txt"))
    subprocess.run(["uv", "pip", "install", "-q", "--target", os.path.join(runtime, "Lib", "site-packages"), "--python-version", "3.13", "--python-platform", "x86_64-pc-windows-msvc",
                    "--only-binary", ":all:", *PACKAGES], check=True)
    packages = os.path.join(runtime, "Lib", "site-packages")
    for f in os.listdir(packages):   # Windows looks for these next to python.exe
        if f.lower().endswith(".dll"):
            os.replace(os.path.join(packages, f), os.path.join(runtime, f))
    shutil.rmtree(os.path.join(packages, "Scripts"), ignore_errors=True)
    with zipfile.ZipFile(get("ffmpeg.zip")) as z:
        for n in z.namelist():
            base = os.path.basename(n)
            if "/bin/" in n and base.endswith((".dll", "ffmpeg.exe", "ffprobe.exe")) or base == "LICENSE":
                with z.open(n) as a, open(os.path.join(papers, "ffmpeg.txt") if base == "LICENSE" else os.path.join(tools, base), "wb") as b:
                    shutil.copyfileobj(a, b)
    zipfile.ZipFile(get("deno.zip")).extractall(tools)
    shutil.copy(get("yt-dlp.exe"), os.path.join(tools, "own"))   # copied to AppData at the first start, where it can update itself
    for f in ("OFL.txt", "APACHE.txt"):
        shutil.copy(os.path.join(HERE, "clip", "fonts", f), os.path.join(papers, "fonts " + f))
    shutil.copy(os.path.join(HERE, "win", "NOTICES.txt"), papers)
    shutil.copy(os.path.join(HERE, "win", "READ ME FIRST.txt"), APP)

    with open(os.path.join(HERE, "win", "launcher.cs"), encoding="utf8") as f:
        code = f.read().replace("VERSION", VERSION)
    with open(os.path.join(CACHE, "launcher.cs"), "w", encoding="utf8") as f:
        f.write(code)
    subprocess.run([os.path.join(os.environ["WINDIR"], "Microsoft.NET", "Framework64", "v4.0.30319", "csc.exe"), "/nologo", "/target:winexe", "/optimize", "/platform:x64",
                    "/reference:System.Windows.Forms.dll", "/win32icon:" + os.path.join(HERE, "win", "icon.ico"), "/out:" + os.path.join(APP, "Clip Fixer.exe"), os.path.join(CACHE, "launcher.cs")], check=True)

    if "--no-zip" not in sys.argv:
        path = os.path.join(OUT, f"ClipFixer-{VERSION}-windows.zip")
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for d, _, names in os.walk(APP):
                for n in names:
                    z.write(os.path.join(d, n), os.path.relpath(os.path.join(d, n), OUT))
        with open(path, "rb") as f:
            print(path, os.path.getsize(path) // 2**20, "MB, sha256", hashlib.file_digest(f, "sha256").hexdigest())


if __name__ == "__main__":
    main()
