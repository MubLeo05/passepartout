"""Optionale Bilderrahmen. Der Ausschnitt bleibt ganz, nur die Fläche darum wächst."""
from __future__ import annotations

import colorsys
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

from .ausschnitt import FORMATE, GANZ, Kasten, Motiv, schneide, vorschlaege
from .bild import Analyse, analysiere, optimiere

STILE = {
    "ohne": "Ohne Rahmen",
    "auto": "Automatisch",
    "galerie": "Galerie",
    "holz": "Holz",
    "weiss": "Weiss",
    "schwarz": "Schwarz",
    "farbe": "Farbton",
    "polaroid": "Sofortbild",
    "verlauf": "Verlauf",
    "unschaerfe": "Unschärfe",
}
GANZES_FOTO = -1


@dataclass(frozen=True)
class Einstellungen:
    ausschnitt: int = 0  # Nummer des Vorschlags oder GANZES_FOTO
    format: str = "Automatisch"
    naehe: int = 50  # Prozent; höher schneidet enger
    stil: str = "ohne"
    staerke: int = 60  # Prozent
    breite: int = 50  # Prozent


def waehle_stil(an: Analyse) -> str:
    """Sucht anhand von Farbe und Helligkeit einen passenden Rahmen aus."""
    if an.monochrom:
        return "galerie"
    if an.helligkeit < 0.27:
        return "schwarz"
    if an.farbigkeit > 0.5:
        return "farbe"
    if an.helligkeit > 0.6:
        return "holz"
    return "galerie"


def _ton(farbe, hell: float, satt: float) -> tuple[int, int, int]:
    h, _, s = colorsys.rgb_to_hls(*(c / 255 for c in farbe))
    return tuple(round(c * 255) for c in colorsys.hls_to_rgb(h, hell, min(s, satt)))


def _flaeche(foto, rand: int, format_: str, unten: int | None = None):
    """Grösse der Gesamtfläche und Position des Fotos darin."""
    b, h = foto.size
    unten = rand if unten is None else unten
    gb, gh = b + 2 * rand, h + rand + unten
    verh = FORMATE[format_]
    x, y = rand, rand
    if verh:
        if gb / gh < verh:
            neu = round(gh * verh)
            x += (neu - gb) // 2
            gb = neu
        else:
            neu = round(gb / verh)
            y += (neu - gh) // 2
            gh = neu
    return (gb, gh), (x, y)


def _maske(groesse, radius: int) -> Image.Image:
    maske = Image.new("L", groesse, 255)
    if radius < 1:
        return maske
    # Nur die Ecke geglättet zeichnen, sonst bräuchten grosse Fotos sehr viel Speicher.
    ecke = Image.new("L", (radius * 4, radius * 4), 0)
    ImageDraw.Draw(ecke).ellipse((0, 0, radius * 8 - 1, radius * 8 - 1), fill=255)
    ecke = ecke.resize((radius, radius), Image.Resampling.LANCZOS)
    b, h = groesse
    maske.paste(ecke, (0, 0))
    maske.paste(ecke.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (b - radius, 0))
    maske.paste(ecke.transpose(Image.Transpose.FLIP_TOP_BOTTOM), (0, h - radius))
    maske.paste(ecke.transpose(Image.Transpose.ROTATE_180), (b - radius, h - radius))
    return maske


def _schatten(grund, kasten, weich: float, versatz: float, deckkraft: float) -> None:
    """Weicher Schlagschatten; klein berechnet und dann hochskaliert."""
    f = min(1.0, 900 / max(grund.size))
    klein = Image.new("L", [max(1, round(s * f)) for s in grund.size], 0)
    x0, y0, x1, y1 = kasten
    ImageDraw.Draw(klein).rectangle(
        [x0 * f, (y0 + versatz) * f, x1 * f, (y1 + versatz) * f], fill=round(255 * deckkraft))
    maske = klein.filter(ImageFilter.GaussianBlur(max(weich * f, 0.6)))
    grund.paste((0, 0, 0), (0, 0), maske.resize(grund.size, Image.Resampling.BICUBIC))


def _einsetzen(grund, foto, pos, radius: int = 0) -> None:
    grund.paste(foto, pos, _maske(foto.size, radius) if radius else None)


def _schnittkante(grund, kasten, staerke: int) -> None:
    """Schräge Schnittkante des Passepartouts rund um das Foto."""
    z = ImageDraw.Draw(grund)
    x0, y0, x1, y1 = kasten
    d = staerke
    z.polygon([(x0 - d, y0 - d), (x1 + d, y0 - d), (x1, y0), (x0, y0)], fill=(196, 194, 189))
    z.polygon([(x0 - d, y0 - d), (x0, y0), (x0, y1), (x0 - d, y1 + d)], fill=(212, 210, 205))
    z.polygon([(x1 + d, y0 - d), (x1 + d, y1 + d), (x1, y1), (x1, y0)], fill=(232, 230, 226))
    z.polygon([(x0 - d, y1 + d), (x0, y1), (x1, y1), (x1 + d, y1 + d)], fill=(255, 255, 255))


def _holzleiste(laenge: int, dicke: int, saat: int) -> Image.Image:
    """Waagrechte Leiste mit Maserung."""
    rng = np.random.default_rng(saat)
    fasern = rng.normal(size=(48, 14)).astype(np.float32)
    fein = rng.normal(size=(140, 40)).astype(np.float32)

    def gross(a):
        return np.asarray(Image.fromarray(a).resize((laenge, dicke), Image.Resampling.BICUBIC))

    muster = 1 + 0.055 * gross(fasern) + 0.04 * gross(fein)
    v = np.linspace(0, 1, dicke, dtype=np.float32)[:, None]
    profil = 0.86 + 0.26 * np.sin(np.pi * np.clip(v * 1.05, 0, 1)).clip(0) ** 0.7 - 0.12 * v
    wert = (muster * profil)[..., None] * np.array([146, 101, 64], dtype=np.float32)
    return Image.fromarray(wert.clip(0, 255).astype(np.uint8))


def _aussenrahmen(innen: Image.Image, dicke: int, holz: bool) -> Image.Image:
    """Legt eine Leiste mit Gehrungsschnitt um die Fläche."""
    b, h = innen.width + 2 * dicke, innen.height + 2 * dicke
    aus = Image.new("RGB", (b, h))
    T = Image.Transpose
    for i, seite in enumerate(("oben", "unten", "links", "rechts")):
        laenge = b if i < 2 else h
        if holz:
            leiste = _holzleiste(laenge, dicke, i)
        else:
            v = np.linspace(0, 1, dicke)[:, None, None]
            ton = 24 + 26 * np.exp(-((v - 0.16) / 0.1) ** 2)
            leiste = Image.fromarray(
                np.broadcast_to(ton, (dicke, laenge, 3)).astype(np.uint8).copy())
        maske = Image.new("L", leiste.size, 0)
        ImageDraw.Draw(maske).polygon(
            [(0, 0), (laenge, 0), (laenge - dicke, dicke), (dicke, dicke)], fill=255)
        licht = {"oben": 1.08, "unten": 0.9, "links": 1.0, "rechts": 0.95}[seite]
        leiste = ImageEnhance.Brightness(leiste).enhance(licht)
        dreh = {"oben": None, "unten": T.FLIP_TOP_BOTTOM,
                "links": T.TRANSPOSE, "rechts": T.ROTATE_270}[seite]
        if dreh is not None:
            leiste, maske = leiste.transpose(dreh), maske.transpose(dreh)
        pos = {"oben": (0, 0), "unten": (0, h - dicke),
               "links": (0, 0), "rechts": (b - dicke, 0)}[seite]
        aus.paste(leiste, pos, maske)

    # Der Rahmen wirft oben und links einen feinen Schatten auf das Passepartout.
    f = min(1.0, 900 / max(innen.size))
    kb, kh = (max(1, round(s * f)) for s in innen.size)
    s = Image.new("L", (kb, kh), 90)
    ImageDraw.Draw(s).rectangle([dicke * 0.35 * f, dicke * 0.45 * f, kb * 2, kh * 2], fill=0)
    s = s.filter(ImageFilter.GaussianBlur(max(dicke * 0.3 * f, 0.6)))
    innen.paste((0, 0, 0), (0, 0), s.resize(innen.size, Image.Resampling.BICUBIC))
    aus.paste(innen, (dicke, dicke))
    return aus


def rahme(foto: Image.Image, an: Analyse, ein: Einstellungen) -> Image.Image:
    stil = waehle_stil(an) if ein.stil == "auto" else ein.stil
    # Geometrisches Mittel: Panoramen und Hochformate bekommen ähnlich kräftige Ränder.
    mass = (foto.width * foto.height) ** 0.5
    rand = max(2, round(mass * (0.03 + 0.17 * ein.breite / 100)))

    if stil == "ohne":
        return foto

    if stil in ("galerie", "holz"):
        leiste = max(3, round(mass * (0.034 if stil == "holz" else 0.02)))
        b, h = foto.size
        # Verhältnis muss inklusive Leiste stimmen.
        (gb, gh), (x, y) = _flaeche(foto, rand + leiste, ein.format)
        innen = Image.new("RGB", (gb - 2 * leiste, gh - 2 * leiste), (247, 245, 240))
        x, y = x - leiste, y - leiste
        _schnittkante(innen, (x, y, x + b, y + h), max(1, round(mass * 0.004)))
        innen.paste(foto, (x, y))
        return _aussenrahmen(innen, leiste, stil == "holz")

    if stil in ("weiss", "schwarz", "farbe"):
        groesse, (x, y) = _flaeche(foto, rand, ein.format)
        if stil == "weiss":
            grundton, linie = (255, 255, 255), (222, 220, 216)
        elif stil == "schwarz":
            grundton, linie = (17, 17, 18), (92, 90, 86)
        else:
            dunkel = an.helligkeit < 0.42
            grundton = _ton(an.akzent, 0.2 if dunkel else 0.84, 0.32)
            linie = _ton(an.akzent, 0.4 if dunkel else 0.96, 0.32)
        grund = Image.new("RGB", groesse, grundton)
        ab, dick = max(2, round(rand * 0.12)), max(1, round(mass * 0.0016))
        ImageDraw.Draw(grund).rectangle(
            [x - ab, y - ab, x + foto.width + ab - 1, y + foto.height + ab - 1],
            outline=linie, width=dick)
        grund.paste(foto, (x, y))
        return grund

    if stil == "polaroid":
        steg = max(2, round(mass * 0.05))
        karte = Image.new(
            "RGB", (foto.width + 2 * steg, foto.height + round(steg * 4.4)), (252, 251, 247))
        karte.paste(foto, (steg, steg))
        ImageDraw.Draw(karte).rectangle(
            [steg, steg, steg + foto.width - 1, steg + foto.height - 1],
            outline=(40, 40, 40), width=max(1, round(mass * 0.0008)))
        groesse, (x, y) = _flaeche(karte, rand, ein.format)
        grund = Image.new("RGB", groesse, _ton(an.akzent, 0.76, 0.25))
        _schatten(grund, (x, y, x + karte.width, y + karte.height),
                  mass * 0.025, mass * 0.015, 0.42)
        grund.paste(karte, (x, y))
        return grund

    groesse, (x, y) = _flaeche(foto, rand, ein.format)
    if stil == "verlauf":
        oben, unten = _ton(an.akzent, 0.76, 0.6), _ton(an.akzent, 0.36, 0.55)
        v = np.add.outer(np.linspace(0, 0.6, 256), np.linspace(0, 0.4, 256))[..., None]
        feld = np.array(oben) * (1 - v) + np.array(unten) * v
        grund = Image.fromarray(feld.astype(np.uint8)).resize(groesse, Image.Resampling.BICUBIC)
    else:  # unschaerfe
        f = max(320 / groesse[0], 320 / groesse[1])
        kb, kh = round(groesse[0] * f), round(groesse[1] * f)
        g = max(kb / foto.width, kh / foto.height) * 1.1
        klein = foto.resize((max(kb, round(foto.width * g)), max(kh, round(foto.height * g))))
        ox, oy = (klein.width - kb) // 2, (klein.height - kh) // 2
        klein = klein.crop((ox, oy, ox + kb, oy + kh)).filter(ImageFilter.GaussianBlur(20))
        klein = ImageEnhance.Brightness(klein).enhance(0.78)
        grund = klein.resize(groesse, Image.Resampling.BICUBIC)
    _schatten(grund, (x, y, x + foto.width, y + foto.height), mass * 0.03, mass * 0.015, 0.5)
    _einsetzen(grund, foto, (x, y), round(mass * 0.022))
    return grund


def waehle_ausschnitt(motiv: Motiv, ein: Einstellungen) -> Kasten:
    if ein.ausschnitt == GANZES_FOTO:
        return GANZ
    auswahl = vorschlaege(motiv, ein.format, ein.naehe / 100)
    return auswahl[min(ein.ausschnitt, len(auswahl) - 1)]


def verarbeite(foto: Image.Image, motiv: Motiv, ein: Einstellungen,
               vorschau: Image.Image | None = None) -> Image.Image:
    """Schneidet zu, optimiert den Ausschnitt und rahmt ihn auf Wunsch.

    Mit vorschau wird diese statt des Fotos ausgemessen: So gleicht der Export der Vorschau.
    """
    kasten = waehle_ausschnitt(motiv, ein)
    teil = schneide(foto, kasten)
    an = analysiere(schneide(vorschau, kasten) if vorschau else teil)
    return rahme(optimiere(teil, an, ein.staerke / 100), an, ein)
