# Passepartout

Windows-App, die fertige Fotos automatisch optimiert und rahmt. Fotos ins Fenster ziehen, Ergebnis anschauen, speichern.

![Passepartout mit gerahmtem Foto](docs/screenshot.png)

## Funktionen

- **Automatische Optimierung:** Tonwerte, Belichtung, Kontrast, Weissabgleich, Farben und Schärfe werden pro Foto gemessen und dezent angepasst. Die Stärke ist einstellbar.
- **Automatischer Rahmen:** Die App wählt anhand von Helligkeit und Farben einen passenden Stil.
- **Neun Stile zur Wahl:** Galerie, Holz, Weiss, Schwarz, Farbton, Sofortbild, Verlauf, Unschärfe und ohne Rahmen.
- **Formate:** Original, 1:1, 4:5, 9:16, 3:2 und 16:9. Das Foto wird nie beschnitten.
- **Viele Fotos auf einmal:** Mehrere Dateien oder ganze Ordner hineinziehen und zusammen speichern.
- **Eingabe:** JPG, PNG, HEIC, WebP, TIFF und BMP. **Ausgabe:** JPG oder PNG in voller Auflösung.

Alles läuft lokal, es werden keine Fotos hochgeladen. Die Originale bleiben unverändert. Gespeicherte Bilder enthalten keine Metadaten wie Standort oder Kameradaten.

## Starten

Benötigt Windows 10 oder 11 und [Python](https://www.python.org/downloads/) 3.11 oder neuer.

```powershell
git clone https://github.com/MubLeo05/passepartout.git
```

Danach im Ordner `Passepartout.cmd` doppelklicken. Beim ersten Start werden die benötigten Pakete unter `%LOCALAPPDATA%\Passepartout` eingerichtet, danach öffnet sich die App direkt. Fotos lassen sich auch auf die Datei `Passepartout.cmd` ziehen.

## EXE bauen (optional)

```powershell
pip install -r requirements-dev.txt
.\build.ps1
```

Das Ergebnis ist `dist\Passepartout.exe`. Die Datei ist nicht signiert: Windows SmartScreen kann davor warnen, und bei aktivem Smart App Control wird sie blockiert. In diesem Fall die App über `Passepartout.cmd` starten.

## Tests

```powershell
pip install -r requirements-dev.txt
python -m pytest
```

## Aufbau

| Datei | Aufgabe |
| --- | --- |
| `passepartout/bild.py` | Laden, Analyse, Optimierung |
| `passepartout/rahmen.py` | Rahmenstile und Formate |
| `passepartout/export.py` | Speichern |
| `passepartout/app.py` | Oberfläche |

Beispielfotos im Screenshot: „Coffee“ und „Chelsea“ aus scikit-image (CC0).
