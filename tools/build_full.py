#!/usr/bin/env python3
"""Собирает site/full.js из content/full/*.json (по одному файлу на книгу, имя = id книги)."""
import json, pathlib
root = pathlib.Path(__file__).resolve().parent.parent
data = {p.stem: json.load(open(p, encoding="utf-8")) for p in sorted((root/"content/full").glob("*.json"))}
out = "window.FULL=" + json.dumps(data, ensure_ascii=False) + ";\n"
(root/"site/full.js").write_text(out, encoding="utf-8")
print("full.js:", ", ".join(data), f"({len(out)} bytes)")

# Индекс озвучки: window.AUDIO = {книга: {"xenia": [длительности разделов, сек], "card": сек}}
audio = {}
for d in sorted((root/"site/audio").glob("*/xenia")):
    e = {}
    if (d/"index.json").exists():
        e["xenia"] = [x["s"] for x in json.load(open(d/"index.json", encoding="utf-8"))]
    if (d/"card.json").exists():
        e["card"] = json.load(open(d/"card.json"))["s"]
    if e:
        audio[d.parent.name] = e
(root/"site/audio.js").write_text("window.AUDIO=" + json.dumps(audio) + ";\n", encoding="utf-8")
print("audio.js:", len(audio), "книг")
