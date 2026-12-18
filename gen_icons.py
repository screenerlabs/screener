#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""يولّد أيقونات الشاشة الرئيسية من نفس لوجو الصفحة (الـ base64 اللي في الهيدر).
مربعة، خلفيتها #0a090a، من غير شفافية — عشان iOS بيحوّل الشفافية لأسود."""
import base64
import io
import os
import re

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
HTML = os.path.join(HERE, "site_index.html")
BG = (10, 9, 10)  # #0a090a
SIZES = {"icon-180.png": 180, "icon-192.png": 192, "icon-512.png": 512, "icon.png": 512}


def logo_image():
    s = open(HTML, encoding="utf-8").read()
    m = re.search(r'<img src="data:image/(jpeg|png);base64,([^"]+)"', s)
    if not m:
        raise SystemExit("لوجو مش موجود في الصفحة")
    return Image.open(io.BytesIO(base64.b64decode(m.group(2)))).convert("RGB")


def square(logo, size, fill=0.86):
    canvas = Image.new("RGB", (size, size), BG)
    w = int(size * fill)
    h = max(1, round(logo.height * w / logo.width))
    if h > size * fill:
        h = int(size * fill)
        w = max(1, round(logo.width * h / logo.height))
    im = logo.resize((w, h), Image.LANCZOS)
    canvas.paste(im, ((size - w) // 2, (size - h) // 2))
    return canvas


def main():
    logo = logo_image()
    for name, size in SIZES.items():
        img = square(logo, size)
        img.save(os.path.join(HERE, name), "PNG", optimize=True)
        print(f"{name}: {img.size[0]}x{img.size[1]} {img.mode} {os.path.getsize(os.path.join(HERE, name))} bytes")


if __name__ == "__main__":
    main()
