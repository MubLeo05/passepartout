# Passepartout

Windows-App, die aus fertigen Fotos automatisch den besten Ausschnitt wählt und ihn optimiert. Fotos ins Fenster ziehen, Ergebnis anschauen, speichern.

![Passepartout mit automatisch gewähltem Ausschnitt](docs/screenshot.png)

## Funktionen

- **Automatischer Ausschnitt:** Die App sucht Gesichter und das auffälligste Motiv, entfernt leere Fläche und platziert das Motiv mittig oder auf einer Drittellinie.
- **Varianten:** Neben dem besten Ausschnitt gibt es bis zu vier weitere Vorschläge und das ganze Foto. Mit „Bildnähe“ wird weiter oder enger geschnitten.
- **Formate:** Automatisch, Original, 1:1, 4:5, 9:16, 3:2 und 16:9.
- **Automatische Optimierung:** Tonwerte, Belichtung, Kontrast, Weissabgleich, Farben und Schärfe werden am Ausschnitt gemessen und dezent angepasst. Die Stärke ist einstellbar.
- **Viele Fotos auf einmal:** Mehrere Dateien oder ganze Ordner hineinziehen und zusammen speichern.
- **Bilderrahmen auf Wunsch:** Galerie, Holz, Sofortbild und weitere, standardmässig aus.
- **Eingabe:** JPG, PNG, HEIC, WebP, TIFF und BMP. **Ausgabe:** JPG oder PNG in der vollen Auflösung des Ausschnitts.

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
| `passepartout/ausschnitt.py` | Motiverkennung und Ausschnitte |
| `passepartout/bild.py` | Laden, Analyse, Optimierung |
| `passepartout/rahmen.py` | Bilderrahmen, gesamter Ablauf |
| `passepartout/export.py` | Speichern |
| `passepartout/app.py` | Oberfläche |

Beispielfotos im Screenshot (von der App bearbeitet): Blume von [vultilion](https://www.flickr.com/photos/vultilion/6056698931/), [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/), aus scikit-learn; „Coffee“ und „Chelsea“ aus scikit-image (CC0).
