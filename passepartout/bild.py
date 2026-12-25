"""Laden, Analysieren und automatisches Optimieren von Fotos."""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms, ImageEnhance, ImageFilter, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()
Image.MAX_IMAGE_PIXELS = 300_000_000

ENDUNGEN = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".tif", ".tiff", ".bmp"}


def lade(pfad: str | Path, max_seite: int | None = None) -> Image.Image:
    """Öffnet ein Foto aufrecht, in sRGB und ohne Transparenz."""
    with Image.open(pfad) as img:
        icc = img.info.get("icc_profile")
        if max_seite:
            img.draft("RGB", (max_seite, max_seite))  # JPEGs schneller verkleinert dekodieren
        img = ImageOps.exif_transpose(img)
        if max_seite:
            img.thumbnail((max_seite, max_seite), Image.Resampling.LANCZOS)
        if img.mode.startswith("I"):  # 16-Bit-Graustufen
            werte = np.asarray(img).astype(np.float32) / 257
            img = Image.fromarray(werte.clip(0, 255).astype(np.uint8))
        if "A" in img.getbands() or "transparency" in img.info:
            rgba = img.convert("RGBA")
            img = Image.new("RGB", rgba.size, "white")
            img.paste(rgba, mask=rgba.getchannel("A"))
        if icc:
            try:
                quelle = ImageCms.ImageCmsProfile(io.BytesIO(icc))
                return ImageCms.profileToProfile(
                    img, quelle, ImageCms.createProfile("sRGB"), outputMode="RGB")
            except (ImageCms.PyCMSError, OSError, ValueError):
                pass  # defektes oder unpassendes Profil: Farben unverändert übernehmen
        return img.convert("RGB")


@dataclass(frozen=True)
class Analyse:
    """Messwerte eines Fotos. Vorschau und Export nutzen dieselbe Analyse."""

    schwarz: float
    weiss: float
    gamma: float
    kontrast: float
    farbbalance: tuple[float, float, float]
    saettigung: float
    helligkeit: float  # 0..1
    farbigkeit: float  # 0..1
    monochrom: bool
    akzent: tuple[int, int, int]


def _akzent(klein: Image.Image) -> tuple[int, int, int]:
    q = klein.quantize(8, method=Image.Quantize.MEDIANCUT)
    palette = q.getpalette()
    beste, bestwert = (128, 128, 128), -1.0
    for anzahl, i in q.getcolors():
        farbe = tuple(palette[i * 3:i * 3 + 3])
        wert = anzahl ** 0.5 * (12 + max(farbe) - min(farbe))
        if wert > bestwert:
            beste, bestwert = farbe, wert
    return beste


def analysiere(img: Image.Image) -> Analyse:
    klein = img.copy()
    klein.thumbnail((400, 400))
    a = np.asarray(klein, dtype=np.float32) / 255
    lum = a @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    maxi, chroma = a.max(axis=2), a.max(axis=2) - a.min(axis=2)
    satt = float(np.mean(chroma / np.maximum(maxi, 0.05)))
    mono = float(np.percentile(chroma, 95)) < 0.05

    # Weissabgleich nur anhand fast neutraler Flächen, damit z. B. Sonnenuntergänge warm bleiben.
    balance = (1.0, 1.0, 1.0)
    neutral = (chroma < 0.12) & (lum > 0.2) & (lum < 0.92)
    if not mono and neutral.mean() > 0.05:
        mittel = a[neutral].mean(axis=0)
        balance = tuple(float(x) for x in np.clip(mittel.mean() / mittel, 0.94, 1.06))

    # Grenzen verhindern, dass Nebel- oder Nachtstimmungen plattgezogen werden.
    schwarz = min(float(np.percentile(lum, 0.5)), 0.11)
    weiss = max(float(np.percentile(lum, 99.5)), 0.84)
    gestreckt = np.clip((lum - schwarz) / (weiss - schwarz), 0, 1)
    median = float(np.clip(np.median(gestreckt), 0.05, 0.95))
    ziel = median + (0.47 - median) * 0.35
    gamma = float(np.clip(np.log(ziel) / np.log(median), 0.75, 1.15))
    kontrast = float(np.clip((0.26 - gestreckt.std()) * 1.5, 0, 0.2))

    return Analyse(
        schwarz, weiss, gamma, kontrast, balance,
        saettigung=0.0 if mono else float(np.clip(0.2 * (1 - satt / 0.5), 0, 0.2)),
        helligkeit=float(lum.mean()), farbigkeit=satt, monochrom=mono, akzent=_akzent(klein))


def optimiere(img: Image.Image, an: Analyse, staerke: float) -> Image.Image:
    """Wendet die automatische Korrektur an. staerke: 0 (unverändert) bis 1."""
    if staerke <= 0:
        return img
    x = np.linspace(0, 1, 256)
    lut: list[int] = []
    for faktor in an.farbbalance:
        y = np.clip((x * faktor - an.schwarz) / (an.weiss - an.schwarz), 0, 1) ** an.gamma
        y = y + an.kontrast * (y * y * (3 - 2 * y) - y)
        lut += np.rint((x + staerke * (y - x)).clip(0, 1) * 255).astype(int).tolist()
    aus = img.point(lut)
    if an.saettigung:
        aus = ImageEnhance.Color(aus).enhance(1 + an.saettigung * staerke)
    seite = max(img.size)
    # Radien relativ zur Bildgrösse: Die Vorschau sieht so aus wie der Export.
    aus = aus.filter(ImageFilter.UnsharpMask(seite * 0.015, round(16 * staerke), 0))
    return aus.filter(ImageFilter.UnsharpMask(max(seite / 2500, 0.5), round(45 * staerke), 3))
