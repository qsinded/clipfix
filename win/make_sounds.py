"""The sounds of the download, made from maths, so anyone may use them.   uv run --with numpy python win/make_sounds.py"""
import json, os, subprocess, numpy as np
R, OUT = 44100, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sounds")
rng = np.random.default_rng(1)
t = lambda s: np.arange(int(R * s)) / R
sweep = lambda x, a, b, k: np.sin(2 * np.pi * np.cumsum(b + (a - b) * np.exp(-x * k)) / R)


def band(x, low, high):
    f = np.fft.rfft(x); hz = np.fft.rfftfreq(len(x), 1 / R)
    return np.fft.irfft(f * np.exp(-(np.log(np.maximum(hz, 1) / np.sqrt(low * high)) / np.log(high / low)) ** 2 * 2), len(x))


def bell(x, note, k=5):
    return sum(np.sin(2 * np.pi * note * m * x) * v * np.exp(-x * k * m ** 0.5) for m, v in ((1, 1), (2.0, .5), (3.01, .25), (4.2, .12)))


b, w, r, p, d = t(1.6), t(0.8), t(1.8), t(0.12), t(1.1)
c1, c2 = t(0.13), t(0.6)
boom = np.tanh(3 * sweep(b, 170, 48, 18) * np.exp(-b * 3.2)) + 0.5 * band(rng.normal(size=len(b)), 80, 900) * np.exp(-b * 30)
whoosh = band(rng.normal(size=len(w)), 300, 1500) * np.exp(-((w - .3) / .12) ** 2) + band(rng.normal(size=len(w)), 1500, 6000) * np.exp(-((w - .38) / .09) ** 2)
riser = (0.5 * np.sin(2 * np.pi * np.cumsum(150 * 2 ** (r * 2)) / R) + band(rng.normal(size=len(r)), 800, 6000)) * (r / 1.8) ** 2.5
cricket = np.sin(2 * np.pi * 4300 * b) * (np.sin(2 * np.pi * 28 * b) > 0) * ((b % 0.55) < 0.22) * 0.8
wrong = np.tanh(2 * sum(np.sign(np.sin(2 * np.pi * f * c2)) for f in (110, 116))) * np.minimum(1, (0.6 - c2) * 20)
SOUNDS = {"boom": (boom, 0.0, 0.5), "whoosh": (whoosh, 0.25, 0.7), "ding": (bell(d, 1320), 0.0, 0.5), "pop": (sweep(p, 300, 900, -8) * np.exp(-p * 35), 0.0, 0.7),
          "riser": (riser, 0.0, 0.45), "correct": (np.concatenate([bell(c1, 880), bell(c2, 1175)]), 0.0, 0.4), "wrong": (wrong, 0.0, 0.3), "awkward": (cricket, 0.0, 0.3)}
os.makedirs(OUT, exist_ok=True)
for name, (x, lead, vol) in SOUNDS.items():
    x = x / np.abs(x).max() * 0.89
    x[-400:] *= np.linspace(1, 0, 400)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(R), "-ac", "1", "-i", "-", "-b:a", "128k", os.path.join(OUT, name + ".mp3")], input=x.astype("f4").tobytes(), check=True)
json.dump({k: [k + ".mp3", v[1], v[2]] for k, v in SOUNDS.items()}, open(os.path.join(OUT, "sounds.json"), "w"), indent=1)
