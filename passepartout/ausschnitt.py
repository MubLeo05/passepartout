"""Findet das Motiv und schlägt passende Bildausschnitte vor."""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from functools import lru_cache

# Muss vor dem Import stehen: OpenCL bringt hier nichts und stürzt mit manchen Treibern ab.
os.environ["OPENCV_OPENCL_RUNTIME"] = "disabled"

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

FORMATE: dict[str, float | None] = {
    "Automatisch": None, "Original": None, "1:1": 1.0, "4:5": 4 / 5, "9:16": 9 / 16,
    "3:2": 3 / 2, "16:9": 16 / 9,
}
GANZ = (0.0, 0.0, 1.0, 1.0)
Kasten = tuple[float, float, float, float]  # links, oben, rechts, unten; je 0..1
_schloss = threading.Lock()  # CascadeClassifier ist nicht threadsicher


@dataclass(frozen=True, eq=False)
class Motiv:
    """Wo im Bild etwas Wichtiges ist."""

    karte: np.ndarray  # Wichtigkeit je Bildpunkt, Summe 1
    gesichter: tuple[Kasten, ...]
    umriss: Kasten  # Rechteck um das zusammenhängende Hauptmotiv
    verhaeltnis: float


@lru_cache(1)
def _kaskaden():
    ordner = cv2.data.haarcascades
    return [cv2.CascadeClassifier(ordner + n) for n in (
        "haarcascade_frontalface_alt2.xml", "haarcascade_profileface.xml", "haarcascade_eye.xml")]


def _gesichter(img: Image.Image) -> tuple[Kasten, ...]:
    klein = img.convert("L")
    klein.thumbnail((900, 900))
    grau = cv2.equalizeHist(np.asarray(klein))
    h, b = grau.shape
    mini = max(24, min(b, h) // 18)
    treffer: list[tuple[int, int, int, int]] = []
    with _schloss:
        front, profil, augen = _kaskaden()
        for x, y, w, g in front.detectMultiScale(grau, 1.1, 6, minSize=(mini, mini)):
            # Muster in Stoff oder Laub sehen oft wie Gesichter aus: Augen bestätigen den Fund.
            oben = cv2.resize(grau[y:y + round(g * 0.6), x:x + w], None, fx=120 / w, fy=120 / w)
            if len(augen.detectMultiScale(oben, 1.08, 3, minSize=(18, 18))):
                treffer.append((x, y, w, g))
        if not treffer:
            for spiegel in (False, True):
                feld = cv2.flip(grau, 1) if spiegel else grau
                for x, y, w, g in profil.detectMultiScale(
                        feld, 1.1, 9, minSize=(mini * 2, mini * 2)):
                    treffer.append((b - x - w if spiegel else x, y, w, g))
    if not treffer:
        return ()
    # Winzige Gesichter im Hintergrund zählen neben einem grossen nicht.
    groesste = max(t[2] for t in treffer)
    return tuple((x / b, y / h, (x + w) / b, (y + g) / h)
                 for x, y, w, g in treffer if w > groesste * 0.4)


def _norm(a: np.ndarray) -> np.ndarray:
    lo, hi = np.percentile(a, (5, 99))
    return np.clip((a - lo) / max(hi - lo, 1e-6), 0, 1)


def _umriss(karte: np.ndarray) -> Kasten:
    h, b = karte.shape
    flach = np.sqrt(cv2.GaussianBlur(karte.astype(np.float32), (0, 0), max(b, h) / 90))
    flach = np.rint(flach / max(float(flach.max()), 1e-9) * 255).astype(np.uint8)
    schwelle, _ = cv2.threshold(flach, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    maske = (flach > schwelle * 0.8).astype(np.uint8)
    n, marken = cv2.connectedComponents(maske)
    if n < 2:
        return GANZ
    masse = np.bincount(marken.ravel(), weights=karte.ravel(), minlength=n)
    masse[0] = 0
    y, x = np.nonzero(marken == masse.argmax())
    return (x.min() / b, y.min() / h, (x.max() + 1) / b, (y.max() + 1) / h)


def finde_motiv(img: Image.Image) -> Motiv:
    klein = img.copy()
    klein.thumbnail((240, 240))
    rgb = np.asarray(klein.convert("RGB"))
    h, b = rgb.shape[:2]
    lab = cv2.cvtColor(rgb.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
    lab = cv2.GaussianBlur(lab, (0, 0), max(b, h) / 100)

    # Hintergrund: Farben, die am Bildrand vorkommen. Was sich davon abhebt, ist auffällig.
    d = max(1, round(min(b, h) * 0.05))
    rand = np.concatenate([lab[:d].reshape(-1, 3), lab[-d:].reshape(-1, 3),
                           lab[:, :d].reshape(-1, 3), lab[:, -d:].reshape(-1, 3)])
    k = min(5, len(rand))
    cv2.setRNGSeed(1)
    _, marken, zentren = cv2.kmeans(rand, k, None, (3, 20, 0.5), 2, cv2.KMEANS_PP_CENTERS)
    anteil = np.bincount(marken.ravel(), minlength=k) / len(marken)
    abstand = np.linalg.norm(lab[:, :, None] - zentren[None, None], axis=3)
    abheben = _norm((abstand + 25 * (1 - anteil)).min(axis=2))

    # Schärfe: Bei unscharfem Hintergrund verrät sie das Motiv.
    grau = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    detail = _norm(np.sqrt(cv2.GaussianBlur(
        cv2.Laplacian(grau, cv2.CV_32F) ** 2, (0, 0), max(b, h) / 40)))
    kontrast = _norm(np.linalg.norm(lab - cv2.GaussianBlur(lab, (0, 0), max(b, h) / 8), axis=2))

    y, x = np.mgrid[0:h, 0:b]
    mitte = np.exp(-(((x / b - 0.5) / 0.42) ** 2 + ((y / h - 0.5) / 0.42) ** 2) / 2)
    karte = (0.45 * abheben + 0.3 * detail + 0.25 * kontrast) * (0.35 + 0.65 * mitte)
    karte = np.maximum(karte - np.percentile(karte, 35), 0) ** 1.4

    umriss = _umriss(karte)
    gesichter = _gesichter(img)
    if gesichter:
        summe = karte.sum()
        feld = np.zeros_like(karte)
        for x0, y0, x1, y1 in gesichter:
            cx, cy, r = (x0 + x1) / 2 * b, (y0 + y1) / 2 * h, (x1 - x0) * b
            feld += np.exp(-(((x - cx) / r) ** 2 + ((y - cy - r * 0.35) / (r * 1.25)) ** 2))
        karte = 0.45 * karte / max(summe, 1e-9) + 0.55 * feld / feld.sum()
    karte = karte.astype(np.float64) + 1e-9
    return Motiv(karte / karte.sum(), gesichter, umriss, img.width / img.height)


def _bewerte(motiv: Motiv, kaesten: np.ndarray, naehe: float) -> np.ndarray:
    """Punkte je Kasten. kaesten: N x 4 in 0..1."""
    h, b = motiv.karte.shape
    integral = np.zeros((h + 1, b + 1))
    integral[1:, 1:] = motiv.karte.cumsum(0).cumsum(1)
    gx = np.cumsum(np.r_[0, motiv.karte.sum(0) * (np.arange(b) + 0.5) / b])
    gy = np.cumsum(np.r_[0, motiv.karte.sum(1) * (np.arange(h) + 0.5) / h])
    x0, y0, x1, y1 = kaesten.T
    p = np.rint(kaesten * [b, h, b, h]).astype(int)
    px0, py0, px1, py1 = p.T

    def summe(ax, ay, bx, by):
        return integral[by, bx] - integral[ay, bx] - integral[by, ax] + integral[ay, ax]

    drin = summe(px0, py0, px1, py1)
    flaeche = (x1 - x0) * (y1 - y0)
    # Viel Motiv, wenig leere Fläche. "naehe" bestimmt, was Leere kostet.
    punkte = drin - (0.1 + 0.75 * naehe) * flaeche

    # Schnittkanten sollen nicht mitten durch Wichtiges gehen.
    s = max(1, round(min(b, h) * 0.03))
    schnitt = np.zeros(len(kaesten))
    for innen, bx in (
        (px0 > 1, (px0, py0, np.minimum(px0 + s, px1), py1)),
        (px1 < b - 1, (np.maximum(px1 - s, px0), py0, px1, py1)),
        (py0 > 1, (px0, py0, px1, np.minimum(py0 + s, py1))),
        (py1 < h - 1, (px0, np.maximum(py1 - s, py0), px1, py1))):
        schnitt += np.where(innen, summe(*bx), 0)
    punkte -= 1.6 * schnitt

    # Schwerpunkt des Motivs mittig oder auf einer Drittellinie.
    if motiv.gesichter:
        g = np.array(motiv.gesichter)
        sx = np.full(len(kaesten), (g[:, 0].min() + g[:, 2].max()) / 2)
        sy = np.full(len(kaesten), g[:, 1].min() * 0.6 + g[:, 3].max() * 0.4)
        ziele_y, gewicht = (0.36,), 0.9
    else:
        sx = (gx[px1] - gx[px0]) / np.maximum(motiv.karte.sum(0).cumsum()[px1 - 1]
                                             - np.r_[0, motiv.karte.sum(0).cumsum()][px0], 1e-9)
        sy = (gy[py1] - gy[py0]) / np.maximum(motiv.karte.sum(1).cumsum()[py1 - 1]
                                             - np.r_[0, motiv.karte.sum(1).cumsum()][py0], 1e-9)
        ziele_y, gewicht = (1 / 3, 0.5, 2 / 3), 0.6
    rx, ry = (sx - x0) / (x1 - x0), (sy - y0) / (y1 - y0)
    dx = np.min([np.abs(rx - z) + (0 if z == 0.5 else 0.03) for z in (1 / 3, 0.5, 2 / 3)], axis=0)
    dy = np.min([np.abs(ry - z) for z in ziele_y], axis=0)
    punkte -= gewicht * (dx + dy)

    # Das Hauptmotiv möglichst nicht anschneiden, mit etwas Luft an jeder Seite.
    ux0, uy0, ux1, uy1 = motiv.umriss
    uw, uh = ux1 - ux0, uy1 - uy0
    fehlt = (np.maximum(x0 - max(ux0 - 0.04, 0), 0) / uw
             + np.maximum(min(ux1 + 0.04, 1) - x1, 0) / uw
             + np.maximum(y0 - max(uy0 - 0.04, 0), 0) / uh
             + np.maximum(min(uy1 + 0.04, 1) - y1, 0) / uh)
    punkte -= (0.3 if motiv.gesichter else 1.5) * fehlt

    # Gesichter samt Haaren und Schultern gehören ganz ins Bild.
    for fx0, fy0, fx1, fy1 in motiv.gesichter:
        w, g = fx1 - fx0, fy1 - fy0
        for l, o, r, u, strafe in (
            (fx0 - 0.1 * w, fy0 - 0.35 * g, fx1 + 0.1 * w, fy1 + 0.15 * g, 6),
            (fx0 - 0.55 * w, fy0 - 0.6 * g, fx1 + 0.55 * w, fy1 + 0.9 * g, 1.2)):
            fehlt = (np.maximum(x0 - max(l, 0), 0) / w + np.maximum(min(r, 1) - x1, 0) / w
                     + np.maximum(y0 - max(o, 0), 0) / g + np.maximum(min(u, 1) - y1, 0) / g)
            punkte -= strafe * fehlt
    return punkte


def _kandidaten(motiv: Motiv, verhaeltnisse, naehe: float) -> np.ndarray:
    kaesten = []
    kleinste = 0.8 - 0.4 * naehe
    for v in verhaeltnisse:
        b, h = min(1.0, v / motiv.verhaeltnis), min(1.0, motiv.verhaeltnis / v)
        for f in np.linspace(1, kleinste, 12):
            w, g = b * f, h * f
            for x in np.linspace(0, 1 - w, 21 if w < 0.999 else 1):
                for y in np.linspace(0, 1 - g, 21 if g < 0.999 else 1):
                    kaesten.append((x, y, x + w, y + g))
    return np.clip(np.array(kaesten), 0, 1)


def _ueberlappung(a, b) -> float:
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    s = w * h
    return s / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - s)


def vorschlaege(motiv: Motiv, format_: str, naehe: float, anzahl: int = 5) -> list[Kasten]:
    """Die besten, deutlich verschiedenen Ausschnitte. Der erste ist der beste."""
    v = motiv.verhaeltnis
    if format_ == "Original":
        verhaeltnisse = [v]
    elif format_ == "Automatisch":
        # Seitenlage bleibt erhalten; das Format richtet sich nach dem Motiv.
        passend = (1.0, 5 / 4, 3 / 2, 16 / 9) if v >= 1 else (1.0, 4 / 5, 2 / 3)
        verhaeltnisse = [v, *(p for p in passend if abs(p - v) > 0.05)]
    else:
        verhaeltnisse = [FORMATE[format_]]
    kaesten = _kandidaten(motiv, verhaeltnisse, naehe)
    punkte = _bewerte(motiv, kaesten, naehe)
    wahl: list[Kasten] = []
    grenzen = (0.72, 0.85, 0.95)
    reihe = np.argsort(-punkte, kind="stable")
    for grenze in grenzen:  # notfalls ähnlichere Ausschnitte zulassen
        for i in reihe:
            if len(wahl) == anzahl:
                return wahl
            k = tuple(float(z) for z in kaesten[i])
            if all(_ueberlappung(k, w) < grenze for w in wahl):
                wahl.append(k)
    return wahl


def schneide(img: Image.Image, kasten: Kasten) -> Image.Image:
    if kasten == GANZ:
        return img
    b, h = img.size
    x0, y0, x1, y1 = kasten
    l, o = round(x0 * b), round(y0 * h)
    w, g = max(1, round((x1 - x0) * b)), max(1, round((y1 - y0) * h))
    return img.crop((l, o, min(b, l + w), min(h, o + g)))
