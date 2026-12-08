#!/usr/bin/env python3
"""Собирает site/full.js из content/full/*.json (по одному файлу на книгу, имя = id книги)."""
import json, pathlib
root = pathlib.Path(__file__).resolve().parent.parent
data = {p.stem: json.load(open(p, encoding="utf-8")) for p in sorted((root/"content/full").glob("*.json"))}
out = "window.FULL=" + json.dumps(data, ensure_ascii=False) + ";\n"
(root/"site/full.js").write_text(out, encoding="utf-8")
print("full.js:", ", ".join(data), f"({len(out)} bytes)")

# Индекс студийной озвучки: window.AUDIO = {book: {voice: [длительности разделов, сек]}}
audio = {}
for idx in sorted((root/"site/audio").glob("*/*/index.json")):
    book, voice = idx.parent.parent.name, idx.parent.name
    audio.setdefault(book, {})[voice] = [x["s"] for x in json.load(open(idx, encoding="utf-8"))]
(root/"site/audio.js").write_text("window.AUDIO=" + json.dumps(audio) + ";\n", encoding="utf-8")
print("audio.js:", {b: list(v) for b, v in audio.items()})
