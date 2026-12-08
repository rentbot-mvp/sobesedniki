#!/usr/bin/env python3
"""Собирает site/full.js из content/full/*.json (по одному файлу на книгу, имя = id книги)."""
import json, pathlib
root = pathlib.Path(__file__).resolve().parent.parent
data = {p.stem: json.load(open(p, encoding="utf-8")) for p in sorted((root/"content/full").glob("*.json"))}
out = "window.FULL=" + json.dumps(data, ensure_ascii=False) + ";\n"
(root/"site/full.js").write_text(out, encoding="utf-8")
print("full.js:", ", ".join(data), f"({len(out)} bytes)")
