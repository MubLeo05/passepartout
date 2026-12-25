"""Speichern in voller Auflösung, ohne vorhandene Dateien zu überschreiben."""
from pathlib import Path

from PIL import Image

from .ausschnitt import Motiv
from .bild import lade
from .rahmen import Einstellungen, verarbeite


def freier_pfad(ordner: Path, stamm: str, endung: str) -> Path:
    ziel, n = ordner / f"{stamm}_ausschnitt{endung}", 2
    while ziel.exists():
        ziel, n = ordner / f"{stamm}_ausschnitt_{n}{endung}", n + 1
    return ziel


def speichere(img: Image.Image, ziel: Path) -> None:
    # Metadaten (z. B. GPS-Standort) werden bewusst nicht übernommen.
    if ziel.suffix.lower() == ".png":
        img.save(ziel)
    else:
        img.save(ziel, "JPEG", quality=95, subsampling=0, optimize=True)


def exportiere(quelle: Path, vorschau: Image.Image, motiv: Motiv, ein: Einstellungen,
               ziel: Path) -> Path:
    speichere(verarbeite(lade(quelle), motiv, ein, vorschau), ziel)
    return ziel
