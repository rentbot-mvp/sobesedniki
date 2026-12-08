#!/usr/bin/env python3
"""Пробные записи одного отрывка разными бесплатными движками — чтобы выбрать голос на слух.
Результат: site/samples/*.mp3 + site/samples/index.html. Запускается в GitHub Actions."""
import asyncio, json, pathlib, re, subprocess, sys, traceback

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "site/samples"
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / "tools"))

d = json.load(open(ROOT / "content/full/karamazov.json", encoding="utf-8"))
TEXT = " ".join(d[4][1][:2])
done = []


def mp3(src, dst):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-b:a", "64k", str(dst)], check=True)


# 1) Microsoft Edge (нейроголоса Azure через бесплатное «Читать вслух»)
async def edge():
    import edge_tts
    for v, name in [("ru-RU-DmitryNeural", "Edge · Дмитрий"), ("ru-RU-SvetlanaNeural", "Edge · Светлана")]:
        try:
            f = OUT / f"edge-{v.split('-')[2].lower()}.mp3"
            await edge_tts.Communicate(TEXT, v, rate="-5%").save(str(f))
            done.append((f.name, name))
        except Exception:
            traceback.print_exc()


asyncio.run(edge())

# 2) Silero TTS (офлайн-модель, сама ставит ударения и «ё»)
try:
    import torch, soundfile as sf
    from render_audio import normalize
    model = None
    for spk_model in ("v5_ru", "v4_ru"):
        try:
            model, _ = torch.hub.load("snakers4/silero-models", "silero_tts", language="ru", speaker=spk_model, trust_repo=True)
            break
        except Exception:
            traceback.print_exc()
    text = normalize(TEXT)
    parts, cur = [], ""
    for s in re.split(r"(?<=[.!?…])\s+", text):
        if len(cur) + len(s) > 800:
            parts.append(cur); cur = ""
        cur = (cur + " " + s).strip()
    parts.append(cur)
    for spk, name in [("xenia", "Silero · Ксения"), ("baya", "Silero · Бая"), ("aidar", "Silero · Айдар"), ("eugene", "Silero · Евгений")]:
        try:
            audio = []
            for p in parts:
                a = model.apply_tts(text=p, speaker=spk, sample_rate=48000, put_accent=True, put_yo=True)
                audio += a.tolist() + [0.0] * 14400
            w = OUT / f"silero-{spk}.wav"
            sf.write(str(w), audio, 48000)
            mp3(w, OUT / f"silero-{spk}.mp3"); w.unlink()
            done.append((f"silero-{spk}.mp3", name))
        except Exception:
            traceback.print_exc()
except Exception:
    traceback.print_exc()

# 3) Текущий вариант (Piper с ударениями) — для сравнения
for v, name in [("irina", "Сейчас · Piper Ирина"), ("dmitri", "Сейчас · Piper Дмитрий")]:
    src = ROOT / f"site/audio/karamazov/{v}/04.mp3"
    if src.exists():
        done.append((f"../audio/karamazov/{v}/04.mp3", name))

rows = "\n".join(f'<div class="r"><b>{i+1}. {n}</b><audio controls preload="none" src="{f}"></audio></div>' for i, (f, n) in enumerate(done))
(OUT / "index.html").write_text(f"""<!DOCTYPE html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Пробы голосов</title><style>body{{font:16px system-ui;margin:20px;max-width:640px}}.r{{margin:14px 0}}audio{{width:100%;margin-top:6px}}p{{color:#555}}</style>
<h2>Пробы голосов</h2><p>Один и тот же отрывок из «Братьев Карамазовых». Напишите номер, который звучит как аудиокнига.</p>
{rows}
<details><summary>Текст отрывка</summary><p>{TEXT}</p></details></html>""", encoding="utf-8")
print("готово:", done)
