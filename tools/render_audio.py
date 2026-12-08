#!/usr/bin/env python3
"""Озвучка полных выжимок «литературным» чтением.

Конвейер: нормализация текста (числа, сокращения) → расстановка ударений
(silero-stress, ударение передаётся в espeak-ng через U+0301) → Piper (ru_RU-*)
→ MP3 по разделам: site/audio/<book>/<voice>/NN.mp3 + манифест.

Запуск: python3 tools/render_audio.py [книги…] [--voice irina] [--models DIR]
Уже озвученное (тот же текст и версия конвейера) пропускается.
"""
import argparse, hashlib, json, pathlib, re, subprocess, warnings

warnings.filterwarnings("ignore")
from num2words import num2words
from silero_stress import load_accentor
from piper import PiperVoice
from piper.config import SynthesisConfig

ROOT = pathlib.Path(__file__).resolve().parent.parent
VOWELS = "аеёиоуыэюяАЕЁИОУЫЭЮЯ"
ACUTE = "́"

ABBR = {
    r"\bт\.\s?е\.": "то есть", r"\bт\.\s?к\.": "так как", r"\bт\.\s?д\.": "так далее",
    r"\bт\.\s?п\.": "тому подобное", r"\bи др\.": "и другие", r"\bнапр\.": "например",
    r"\bстр\.": "страница", r"\bгг\.": "годы", r"\bг\.": "год", r"\bв\.": "век",
    r"\bвв\.": "века", r"\bXIX\b": "девятнадцатый", r"\bXX\b": "двадцатый",
    r"\bXXI\b": "двадцать первый", r"\bXVIII\b": "восемнадцатый", r"%": " процентов",
}


def normalize(t: str) -> str:
    t = t.replace("«", "").replace("»", "").replace("„", "").replace("“", "").replace("”", "")
    t = t.replace("…", "...").replace(" - ", " — ")
    for k, v in ABBR.items():
        t = re.sub(k, v, t)
    # годы: «в 1880 году» / «1880-х» — порядковые
    t = re.sub(r"(\d{3,4})-х", lambda m: num2words(int(m.group(1)), lang="ru", to="ordinal").rstrip("йя") + "х", t)
    t = re.sub(r"(\d{3,4})(?=\s+год)", lambda m: num2words(int(m.group(1)), lang="ru", to="ordinal"), t)
    t = re.sub(r"\d+([.,]\d+)?", lambda m: num2words(float(m.group(0).replace(",", ".")) if m.group(1) else int(m.group(0)), lang="ru"), t)
    return re.sub(r"\s+", " ", t).strip()


_acc = None
_ph = None
_cache = {}
PH_VOWELS = set("aɑʌəoɵueɛiɪyɨ")


def _stress_ord(word):
    """Порядковый номер ударной гласной в фонемах espeak (или None)."""
    seq = "".join(_ph.phonemize("ru", word)[0]) if word else ""
    n = 0
    for i, c in enumerate(seq):
        if c == "ˈ":
            return n
        if c in PH_VOWELS:
            n += 1
    return None


def _fix_word(w):
    """w — слово с '+' перед ударной гласной (от silero). Ставим U+0301 только
    если espeak сам ставит ударение в другое место: так сохраняются его
    правила чтения (-ого/-его и т.п.), а ошибки ударения исправляются."""
    plain = w.replace("+", "")
    if "+" not in w or sum(c in VOWELS for c in plain) < 2 or "ё" in plain.lower():
        return plain
    if w in _cache:
        return _cache[w]
    target = sum(c in VOWELS for c in w[: w.index("+")])
    res = plain if _stress_ord(plain) == target else re.sub(r"\+([" + VOWELS + "])", lambda m: m.group(1) + ACUTE, w, count=1).replace("+", "")
    _cache[w] = res
    return res


def stress(t: str) -> str:
    global _acc, _ph
    _acc = _acc or load_accentor()
    if _ph is None:
        from piper.phonemize_espeak import EspeakPhonemizer
        _ph = EspeakPhonemizer()
    s = _acc(t)
    return re.sub(r"[А-Яа-яЁё+]+", lambda m: _fix_word(m.group(0)), s)


def synth(voice, text, rate=1.0):
    cfg = SynthesisConfig(length_scale=rate, noise_scale=0.6, noise_w_scale=0.7)
    pcm = b""
    for ch in voice.synthesize(text, syn_config=cfg):
        pcm += ch.audio_int16_bytes
    return pcm


def to_mp3(pcm, sr, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(sr), "-ac", "1", "-i", "-",
                    "-codec:a", "libmp3lame", "-b:a", "48k", str(path)], input=pcm, check=True)


RENDER_VERSION = "1"  # поднять, если меняется конвейер — всё перезапишется
VOICES = ["irina", "dmitri"]


def render(book, vname, models):
    src = (ROOT / "content/full" / f"{book}.json").read_bytes()
    out = ROOT / "site/audio" / book / vname
    h = hashlib.sha1(src + RENDER_VERSION.encode()).hexdigest()
    if (out / "index.json").exists() and (out / ".src").exists() and (out / ".src").read_text().strip() == h:
        return False
    mp = next(pathlib.Path(models).glob(f"**/ru_RU-{vname}-medium.onnx"))
    voice = PiperVoice.load(str(mp))
    sr = voice.config.sample_rate
    pace = {"dmitri": 1.35, "ruslan": 1.1, "denis": 1.1}.get(vname, 1.0)  # темп ≈130 слов/мин
    gap = b"\x00\x00" * int(sr * 0.45)
    sections = json.loads(src.decode("utf-8"))
    for old in out.glob("*.mp3"):
        old.unlink()
    man = []
    for i, (title, paras) in enumerate(sections):
        pcm = synth(voice, stress(normalize(title)), pace) + gap
        for p in paras:
            pcm += synth(voice, stress(normalize(p)), pace) + gap
        f = out / f"{i:02d}.mp3"
        to_mp3(pcm, sr, f)
        man.append({"t": title, "f": f"audio/{book}/{vname}/{i:02d}.mp3", "s": round(len(pcm) / 2 / sr)})
        print(f"{book}/{vname} {i:02d} {man[-1]['s']}s {title}", flush=True)
    (out / "index.json").write_text(json.dumps(man, ensure_ascii=False), encoding="utf-8")
    (out / ".src").write_text(h)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("books", nargs="*", help="id книг; по умолчанию все из content/full")
    ap.add_argument("--voice", action="append", help="irina, dmitri, ruslan, denis")
    ap.add_argument("--models", default=str(ROOT.parent / "tts"))
    a = ap.parse_args()
    books = a.books or sorted(p.stem for p in (ROOT / "content/full").glob("*.json"))
    n = 0
    for b in books:
        for v in a.voice or VOICES:
            n += render(b, v, a.models)
    print(f"озвучено заново: {n}")


if __name__ == "__main__":
    main()
