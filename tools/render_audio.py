#!/usr/bin/env python3
"""Озвучка книг голосом Silero «Ксения» (выбран на слух из проб в site/samples).

Конвейер: нормализация текста (числа, сокращения словами) → Silero TTS
(сам ставит ударения и «ё») → MP3.
  • полная выжимка: site/audio/<книга>/xenia/NN.mp3 — по разделу на файл;
  • карточка (коротко, что рассказать, вопрос): site/audio/<книга>/xenia/card.mp3.

Запуск: python3 tools/render_audio.py [id книг…]  (уже озвученное пропускается)
"""
import argparse, hashlib, json, pathlib, re, subprocess, warnings

warnings.filterwarnings("ignore")
from num2words import num2words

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


RENDER_VERSION = "2"  # поднять, если меняется конвейер — всё перезапишется
VOICE = "xenia"
SR = 48000
_model = None


def model():
    global _model
    if _model is None:
        import torch
        torch.set_num_threads(4)
        for v in ("v5_ru", "v4_ru"):
            try:
                _model, _ = torch.hub.load("snakers4/silero-models", "silero_tts", language="ru", speaker=v, trust_repo=True)
                print("модель", v, flush=True)
                break
            except Exception as e:
                print("не загрузилась", v, e, flush=True)
    return _model


def pieces(text, limit=850):
    out, cur = [], ""
    for s in re.split(r"(?<=[.!?…:;])\s+", text):
        while len(s) > limit:  # очень длинное предложение режем по запятым
            k = s.rfind(",", 0, limit)
            k = k if k > 0 else limit
            out.append((cur + " " + s[: k + 1]).strip()) if cur else out.append(s[: k + 1])
            cur, s = "", s[k + 1 :].strip()
        if cur and len(cur) + len(s) > limit:
            out.append(cur)
            cur = ""
        cur = (cur + " " + s).strip()
    if cur:
        out.append(cur)
    return out


def say(text, pause=0.55):
    """Текст → PCM int16 (bytes) с паузой в конце."""
    import numpy as np
    m = model()
    chunks = []
    for p in pieces(normalize(text)):
        if not re.search(r"[А-Яа-яЁёA-Za-z]", p):
            continue
        try:
            a = m.apply_tts(text=p, speaker=VOICE, sample_rate=SR, put_accent=True, put_yo=True)
        except Exception as e:  # непроизносимые символы (латиница и т.п.) — убираем и пробуем ещё раз
            q = re.sub(r"[^А-Яа-яЁё0-9 ,.!?:;—-]", " ", p)
            print("повтор без спецсимволов:", e, p[:60], flush=True)
            a = m.apply_tts(text=q, speaker=VOICE, sample_rate=SR, put_accent=True, put_yo=True)
        chunks.append(a.numpy())
        chunks.append(np.zeros(int(SR * 0.25), dtype="float32"))
    chunks.append(np.zeros(int(SR * pause), dtype="float32"))
    x = np.concatenate(chunks) if chunks else np.zeros(1, dtype="float32")
    return (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()


def to_mp3(pcm, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "s16le", "-ar", str(SR), "-ac", "1", "-i", "-",
                    "-codec:a", "libmp3lame", "-b:a", "56k", str(path)], input=pcm, check=True)


def secs(pcm):
    return round(len(pcm) / 2 / SR)


def fresh(path, key):
    return path.exists() and path.read_text().strip() == hashlib.sha1((key + RENDER_VERSION).encode()).hexdigest()


def mark(path, key):
    path.write_text(hashlib.sha1((key + RENDER_VERSION).encode()).hexdigest())


def books():
    js = "global.window={};require(process.argv[1]);process.stdout.write(JSON.stringify(window.BOOKS))"
    return json.loads(subprocess.check_output(["node", "-e", js, str(ROOT / "site/books.js")]))


def card_text(b):
    lit = b["c"] == "lit"
    full = (ROOT / "content/full" / f"{b['id']}.json").exists()
    parts = [f"{b['t']}. {b['a']}. {b['h']}"]
    parts += [("" if n else ("Коротко о главном. " if full else "Сюжет и смысл. " if lit else "Главные идеи. ")) + x for n, x in enumerate(b["i"])]
    parts += [("" if n else "Что рассказать за столом. ") + x for n, x in enumerate(b["k"])]
    parts.append("Спросите собеседника. " + b["q"])
    return parts


def render_full(book):
    src = ROOT / "content/full" / f"{book}.json"
    out = ROOT / "site/audio" / book / VOICE
    raw = src.read_text(encoding="utf-8")
    if fresh(out / ".src", raw) and (out / "index.json").exists():
        return False
    for f in out.glob("[0-9][0-9].mp3"):
        f.unlink()
    man = []
    for i, (title, paras) in enumerate(json.loads(raw)):
        pcm = say(title + ".", 0.8) + b"".join(say(p) for p in paras)
        to_mp3(pcm, out / f"{i:02d}.mp3")
        man.append({"t": title, "s": secs(pcm)})
        print(f"{book} {i:02d} {man[-1]['s']}s {title}", flush=True)
    (out / "index.json").write_text(json.dumps(man, ensure_ascii=False), encoding="utf-8")
    mark(out / ".src", raw)
    return True


def render_card(b):
    out = ROOT / "site/audio" / b["id"] / VOICE
    parts = card_text(b)
    key = json.dumps(parts, ensure_ascii=False)
    if fresh(out / ".card", key) and (out / "card.json").exists():
        return False
    pcm = b"".join(say(p) for p in parts)
    to_mp3(pcm, out / "card.mp3")
    (out / "card.json").write_text(json.dumps({"s": secs(pcm)}), encoding="utf-8")
    mark(out / ".card", key)
    print(f"{b['id']} карточка {secs(pcm)}s", flush=True)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("only", nargs="*", help="id книг; по умолчанию все")
    a = ap.parse_args()
    # прежние голоса (Piper) больше не используются
    for old in (ROOT / "site/audio").glob("*/*"):
        if old.is_dir() and old.name != VOICE:
            for f in old.iterdir():
                f.unlink()
            old.rmdir()
    n = 0
    for b in books():
        if a.only and b["id"] not in a.only:
            continue
        n += render_card(b)
        if (ROOT / "content/full" / f"{b['id']}.json").exists():
            n += render_full(b["id"])
    print(f"озвучено заново: {n}")


if __name__ == "__main__":
    main()
