"""Windows-Oberfläche."""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from itertools import count
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QObject, QSettings, QSize, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import (
    QDesktopServices, QIcon, QImage, QKeySequence, QPainter, QPixmap, QShortcut)
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QProgressBar,
    QPushButton, QScrollArea, QSizePolicy, QSlider, QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from .ausschnitt import FORMATE, Motiv, finde_motiv, schneide
from .bild import ENDUNGEN, lade
from .export import exportiere, freier_pfad
from .rahmen import GANZES_FOTO, STILE, Einstellungen, verarbeite, waehle_ausschnitt

VORSCHAU, KACHEL = 2200, 480

STYLE = """
* { font-family: "Segoe UI"; font-size: 13px; color: #e9e6e1; }
QMainWindow, QStackedWidget, QMessageBox { background: #1c1b1a; }
#leiste { background: #252422; }
#buehne { background: #1c1b1a; }
#titel { font-size: 24px; font-weight: 600; }
#gruppe { font-weight: 600; }
#leise { color: #a8a39b; }
QPushButton, QToolButton { background: #35332f; border: 1px solid #45423d; border-radius: 6px;
    padding: 7px 12px; }
QPushButton:hover, QToolButton:hover { background: #403d38; }
QPushButton:focus, QToolButton:focus { border-color: #e3a857; }
QToolButton:checked { border: 2px solid #e3a857; background: #403a30; }
QPushButton:disabled { color: #77736c; background: #2b2a28; }
#haupt { background: #e3a857; color: #201a10; border: 1px solid #e3a857; font-weight: 600;
    padding: 10px 16px; }
#haupt:hover { background: #efba70; }
#haupt:focus { border: 2px solid #fff4df; }
#haupt:disabled { background: #5d4c33; border-color: #5d4c33; color: #a8967a; }
QListWidget { background: #252422; border: none; outline: none; }
QListWidget::item { border-radius: 6px; padding: 5px; margin: 2px 6px; color: #c9c4bb; }
QListWidget::item:selected { background: #46402f; color: #fff; }
QComboBox { background: #35332f; border: 1px solid #45423d; border-radius: 6px;
    padding: 7px 12px; }
QComboBox:focus { border-color: #e3a857; }
QComboBox QAbstractItemView { background: #2b2a28; selection-background-color: #46402f; }
QSlider::groove:horizontal { height: 4px; background: #45423d; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #e3a857; border-radius: 2px; }
QSlider::handle:horizontal { width: 16px; height: 16px; margin: -6px 0; border-radius: 8px;
    background: #e9e6e1; }
QSlider::handle:horizontal:focus { background: #e3a857; }
QProgressBar { background: #35332f; border: none; border-radius: 3px; max-height: 6px; }
QProgressBar::chunk { background: #e3a857; border-radius: 3px; }
QScrollBar:vertical { background: transparent; width: 10px; }
QScrollBar::handle:vertical { background: #4b4843; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


def zu_qimage(img: Image.Image) -> QImage:
    daten = img.tobytes()
    return QImage(daten, img.width, img.height, img.width * 3, QImage.Format.Format_RGB888).copy()


@dataclass(eq=False)
class Foto:
    pfad: Path
    nr: int
    ein: Einstellungen = field(default_factory=Einstellungen)
    bild: Image.Image | None = None
    motiv: Motiv | None = None


class Arbeiter(QObject):
    """Rechnet im Hintergrund und meldet Ergebnisse im Fenster-Thread."""

    fertig = Signal(object, object, object)  # Rückruf, Ergebnis, Fehler

    def __init__(self, parent):
        super().__init__(parent)
        self.pool = ThreadPoolExecutor(3)
        # Gebundene Methode statt Lambda: Nur so stellt Qt in den Fenster-Thread zu.
        self.fertig.connect(self._melde, Qt.ConnectionType.QueuedConnection)

    @Slot(object, object, object)
    def _melde(self, rueckruf, wert, fehler):
        rueckruf(wert, fehler)

    def starte(self, aufgabe, rueckruf):
        def lauf():
            try:
                wert, fehler = aufgabe(), None
            except Exception as e:  # defekte Datei, Platte voll usw.: der Rückruf zeigt es an
                wert, fehler = None, e
            try:
                self.fertig.emit(rueckruf, wert, fehler)
            except RuntimeError:
                pass  # Fenster wurde inzwischen geschlossen
        self.pool.submit(lauf)


class Bildflaeche(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("buehne")
        self.setMinimumSize(320, 300)
        self.bild: QPixmap | None = None
        self.text = ""

    def zeige(self, bild: QImage | None, text: str = ""):
        self.bild = QPixmap.fromImage(bild) if bild else None
        self.text = text
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        if not self.bild:
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text)
            return
        dpr = self.devicePixelRatioF()
        platz = QSize(round((self.width() - 48) * dpr), round((self.height() - 32) * dpr))
        # Kleine Fotos nicht über ihre echte Grösse hinaus aufblasen.
        platz = platz.boundedTo(self.bild.size())
        pix = self.bild.scaled(platz, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
        pix.setDevicePixelRatio(dpr)
        p.drawPixmap(round((self.width() - pix.width() / dpr) / 2),
                     round((self.height() - pix.height() / dpr) / 2), pix)


class Fenster(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Passepartout")
        self.resize(1280, 820)
        self.setMinimumSize(900, 560)
        self.setAcceptDrops(True)
        self.arbeiter = Arbeiter(self)
        self.fotos: list[Foto] = []
        self.zaehler = count(1)
        self.stand = 0  # verwirft veraltete Vorschauen
        self.export_offen = 0
        self.config = QSettings("Passepartout", "Passepartout")
        self.stapel = QStackedWidget()
        self.setCentralWidget(self.stapel)
        self.stapel.addWidget(self._startseite())
        self.stapel.addWidget(self._arbeitsseite())
        self.timer = QTimer(self, singleShot=True, interval=70)
        self.timer.timeout.connect(self._rechne_vorschau)
        self.kacheltimer = QTimer(self, singleShot=True, interval=220)
        self.kacheltimer.timeout.connect(self._rechne_kacheln)
        QShortcut(QKeySequence.StandardKey.Open, self, self.oeffne)
        QShortcut(QKeySequence.StandardKey.Save, self, lambda: self.speichere(False))
        QShortcut(QKeySequence.StandardKey.Delete, self, self.entferne)

    # ---------- Aufbau ----------
    def _startseite(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.addStretch()
        for text, name in (("Fotos hier hineinziehen", "titel"),
                           ("Die App wählt den besten Ausschnitt und optimiert ihn.", "leise")):
            label = QLabel(text, objectName=name, alignment=Qt.AlignmentFlag.AlignCenter)
            v.addWidget(label)
        v.addSpacing(18)
        knopf = QPushButton("Fotos auswählen", objectName="haupt")
        knopf.clicked.connect(self.oeffne)
        v.addWidget(knopf, alignment=Qt.AlignmentFlag.AlignCenter)
        v.addSpacing(18)
        v.addWidget(QLabel("JPG, PNG, HEIC, WebP, TIFF oder ganze Ordner", objectName="leise",
                           alignment=Qt.AlignmentFlag.AlignCenter))
        v.addStretch()
        return w

    def _arbeitsseite(self):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        links = QWidget(objectName="leiste")
        links.setFixedWidth(200)
        v = QVBoxLayout(links)
        v.setContentsMargins(6, 12, 6, 12)
        self.liste = QListWidget()
        self.liste.setIconSize(QSize(56, 56))
        self.liste.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.liste.currentRowChanged.connect(self._foto_gewechselt)
        v.addWidget(self.liste)
        for text, fn in (("Fotos hinzufügen", self.oeffne), ("Foto entfernen", self.entferne)):
            k = QPushButton(text)
            k.clicked.connect(fn)
            v.addWidget(k)
        h.addWidget(links)

        mitte = QVBoxLayout()
        mitte.setContentsMargins(0, 12, 0, 12)
        self.flaeche = Bildflaeche()
        mitte.addWidget(self.flaeche, 1)
        self.original = QPushButton("Gedrückt halten: Original")
        self.original.pressed.connect(self._zeige_original)
        self.original.released.connect(self._zeige_ergebnis)
        mitte.addWidget(self.original, alignment=Qt.AlignmentFlag.AlignCenter)
        h.addLayout(mitte, 1)

        rechts = QWidget(objectName="leiste")
        rechts.setFixedWidth(320)
        aussen = QVBoxLayout(rechts)
        aussen.setContentsMargins(0, 0, 0, 0)
        # Auf niedrigen Bildschirmen scrollen die Regler, Speichern bleibt sichtbar.
        rolle = QScrollArea(widgetResizable=True, frameShape=QFrame.Shape.NoFrame)
        rolle.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        regler = QWidget(objectName="leiste")
        rolle.setWidget(regler)
        aussen.addWidget(rolle, 1)
        v = QVBoxLayout(regler)
        v.setContentsMargins(16, 14, 16, 4)
        v.setSpacing(8)
        v.addWidget(QLabel("Ausschnitt", objectName="gruppe"))
        self.kacheln = QButtonGroup(self)
        self.kachel: dict[int, QToolButton] = {}
        raster = QGridLayout()
        raster.setSpacing(6)
        for i, nr in enumerate((0, 1, 2, 3, 4, GANZES_FOTO)):
            name = {0: "Bester", GANZES_FOTO: "Ganzes Foto"}.get(nr, f"Variante {nr}")
            k = QToolButton(text=name, checkable=True)
            k.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            k.setIconSize(QSize(76, 68))
            k.setStyleSheet("font-size: 12px; padding: 5px 1px;")
            k.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            k.clicked.connect(lambda _, n=nr: self._waehle_ausschnitt(n))
            self.kacheln.addButton(k)
            self.kachel[nr] = k
            raster.addWidget(k, i // 3, i % 3)
        v.addLayout(raster)
        self.naehe = self._regler(v, "Bildnähe", "naehe")

        v.addSpacing(4)
        v.addWidget(QLabel("Format", objectName="gruppe"))
        self.formate = QButtonGroup(self)
        self.formatknopf: dict[str, QToolButton] = {}
        namen = list(FORMATE)
        for gruppe in (namen[:2], namen[2:]):
            zeile = QHBoxLayout()
            zeile.setSpacing(6)
            for name in gruppe:
                k = QToolButton(text=name, checkable=True)
                k.setStyleSheet("padding: 7px 4px;")
                k.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
                k.clicked.connect(lambda _, f=name: self._waehle_format(f))
                self.formate.addButton(k)
                self.formatknopf[name] = k
                zeile.addWidget(k)
            v.addLayout(zeile)

        v.addSpacing(4)
        self.staerke = self._regler(v, "Optimierung", "staerke")
        v.addSpacing(4)
        v.addWidget(QLabel("Bilderrahmen", objectName="gruppe"))
        self.stil = QComboBox(accessibleName="Bilderrahmen")
        for key, name in STILE.items():
            self.stil.addItem(name, key)
        self.stil.currentIndexChanged.connect(
            lambda _: self._aendere(stil=self.stil.currentData()))
        v.addWidget(self.stil)
        self.rahmenbreite = QWidget()
        unter = QVBoxLayout(self.rahmenbreite)
        unter.setContentsMargins(0, 0, 0, 0)
        self.breite = self._regler(unter, "Rahmenbreite", "breite")
        v.addWidget(self.rahmenbreite)
        v.addSpacing(4)
        self.alle = QPushButton("Einstellungen für alle übernehmen")
        self.alle.clicked.connect(self._fuer_alle)
        v.addWidget(self.alle)
        v.addStretch()
        v = QVBoxLayout()
        v.setContentsMargins(16, 4, 16, 16)
        aussen.addLayout(v)
        self.balken = QProgressBar(textVisible=False)
        self.balken.hide()
        v.addWidget(self.balken)
        self.meldung = QLabel(objectName="leise", wordWrap=True)
        self.meldung.setOpenExternalLinks(False)
        self.meldung.linkActivated.connect(
            lambda _: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.zielordner))))
        v.addWidget(self.meldung)
        self.einzeln = QPushButton("Dieses Foto speichern")
        self.einzeln.clicked.connect(lambda: self.speichere(False))
        v.addWidget(self.einzeln)
        self.sammel = QPushButton("Alle speichern", objectName="haupt")
        self.sammel.clicked.connect(lambda: self.speichere(True))
        v.addWidget(self.sammel)
        h.addWidget(rechts)
        return w

    def _regler(self, layout, name, feld):
        zeile = QHBoxLayout()
        zeile.addWidget(QLabel(name, objectName="gruppe"))
        zahl = QLabel(objectName="leise", alignment=Qt.AlignmentFlag.AlignRight)
        zeile.addWidget(zahl)
        layout.addLayout(zeile)
        r = QSlider(Qt.Orientation.Horizontal, minimum=0, maximum=100, accessibleName=name)
        r.setMinimumHeight(22)
        r.valueChanged.connect(lambda x: zahl.setText(f"{x} %"))
        r.valueChanged.connect(lambda x: self._aendere(**{feld: x}))
        layout.addWidget(r)
        return r

    # ---------- Fotos ----------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        e.acceptProposedAction()
        self.fuege_hinzu([Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()])

    def oeffne(self):
        muster = " ".join(f"*{x}" for x in sorted(ENDUNGEN))
        pfade, _ = QFileDialog.getOpenFileNames(
            self, "Fotos auswählen", self.config.value("quelle", ""), f"Fotos ({muster})")
        if pfade:
            self.config.setValue("quelle", str(Path(pfade[0]).parent))
            self.fuege_hinzu([Path(p) for p in pfade])

    def fuege_hinzu(self, pfade: list[Path]):
        dateien = []
        for p in pfade:
            dateien += sorted(p.iterdir()) if p.is_dir() else [p]
        vorhanden = {f.pfad for f in self.fotos}
        neu = [p for p in dict.fromkeys(dateien)
               if p.is_file() and p.suffix.lower() in ENDUNGEN and p not in vorhanden]
        if not neu:
            if not self.fotos:
                QMessageBox.information(
                    self, "Passepartout", "Darin wurden keine unterstützten Fotos gefunden.")
            return
        self.stapel.setCurrentIndex(1)
        for p in neu:
            foto = Foto(p, next(self.zaehler))
            self.fotos.append(foto)
            eintrag = QListWidgetItem(p.name)
            eintrag.setToolTip(str(p))
            eintrag.setSizeHint(QSize(0, 68))
            self.liste.addItem(eintrag)
            self.arbeiter.starte(lambda p=p: self._lade(p),
                                 lambda w, f, foto=foto: self._geladen(foto, w, f))
        if self.liste.currentRow() < 0:
            self.liste.setCurrentRow(0)
        self._knoepfe()

    @staticmethod
    def _lade(pfad):
        bild = lade(pfad, VORSCHAU)
        mini = bild.copy()
        mini.thumbnail((112, 112))
        return bild, finde_motiv(bild), zu_qimage(mini)

    def _geladen(self, foto, wert, fehler):
        if foto not in self.fotos:
            return
        zeile = self.fotos.index(foto)
        if fehler:
            self.fotos.pop(zeile)
            self.liste.takeItem(zeile)
            self.meldung.setText(f"{foto.pfad.name} konnte nicht geöffnet werden.")
            if not self.fotos:
                self.stapel.setCurrentIndex(0)
                QMessageBox.warning(self, "Passepartout",
                                    f"{foto.pfad.name} konnte nicht geöffnet werden.")
        else:
            foto.bild, foto.motiv, mini = wert
            icon = QIcon(QPixmap.fromImage(mini))
            icon.addPixmap(QPixmap.fromImage(mini), QIcon.Mode.Selected)  # ohne blaue Tönung
            self.liste.item(zeile).setIcon(icon)
            if foto is self.aktuell():
                self._foto_gewechselt()
        self._knoepfe()

    def entferne(self):
        zeile = self.liste.currentRow()
        if zeile < 0:
            return
        self.fotos.pop(zeile)  # nur aus der Liste, die Datei bleibt unberührt
        self.liste.takeItem(zeile)
        self._foto_gewechselt()
        if not self.fotos:
            self.stapel.setCurrentIndex(0)
        self._knoepfe()

    def aktuell(self) -> Foto | None:
        zeile = self.liste.currentRow()
        return self.fotos[zeile] if 0 <= zeile < len(self.fotos) else None

    def _knoepfe(self):
        frei = self.export_offen == 0
        foto = self.aktuell()
        self.einzeln.setEnabled(frei and bool(foto and foto.motiv))
        self.sammel.setEnabled(frei and bool(self.fotos) and all(f.motiv for f in self.fotos))
        n = len(self.fotos)
        self.sammel.setText(f"Alle {n} Fotos speichern" if n > 1 else "Foto speichern")
        self.einzeln.setVisible(n > 1)
        self.alle.setVisible(n > 1)

    # ---------- Einstellungen und Vorschau ----------
    def _foto_gewechselt(self, *_):
        self.stand += 1
        self.ergebnis = None
        foto = self.aktuell()
        if not foto:
            self.flaeche.zeige(None)
            return
        ein = foto.ein
        self.kachel[ein.ausschnitt].setChecked(True)
        self.formatknopf[ein.format].setChecked(True)
        self.stil.setCurrentIndex(self.stil.findData(ein.stil))
        self.rahmenbreite.setVisible(ein.stil != "ohne")
        for regler, wert in ((self.naehe, ein.naehe), (self.staerke, ein.staerke),
                             (self.breite, ein.breite)):
            regler.setValue(wert)
        self.flaeche.zeige(None, "Foto wird geladen …")
        self._knoepfe()
        if foto.motiv:
            self._rechne_vorschau()
            self._rechne_kacheln()

    def _waehle_ausschnitt(self, nr: int):
        if nr == GANZES_FOTO:  # das ganze Foto hat immer sein eigenes Format
            self.formatknopf["Original"].setChecked(True)
            self._aendere(ausschnitt=nr, format="Original")
        else:
            self._aendere(ausschnitt=nr)

    def _waehle_format(self, name: str):
        self.kachel[0].setChecked(True)
        self._aendere(format=name, ausschnitt=0)

    def _aendere(self, **werte):
        foto = self.aktuell()
        if not foto:
            return
        neu = replace(foto.ein, **werte)
        if neu == foto.ein:
            return
        if "naehe" in werte and neu.ausschnitt != 0:
            neu = replace(neu, ausschnitt=0)
            self.kachel[0].setChecked(True)
        foto.ein = neu
        self.rahmenbreite.setVisible(neu.stil != "ohne")
        self.timer.start()
        if werte.keys() & {"format", "naehe", "staerke"}:
            self.kacheltimer.start()

    def _fuer_alle(self):
        foto = self.aktuell()
        if foto:
            for f in self.fotos:
                f.ein = foto.ein
            self.meldung.setText("Einstellungen für alle Fotos übernommen.")

    def _rechne_vorschau(self):
        foto = self.aktuell()
        if not foto or not foto.motiv:
            return
        self.stand += 1
        stand, bild, motiv, ein = self.stand, foto.bild, foto.motiv, foto.ein

        def zeige(wert, fehler):
            if stand == self.stand and wert:
                self.ergebnis = wert
                if not self.original.isDown():
                    self.flaeche.zeige(wert)
        self.arbeiter.starte(lambda: zu_qimage(verarbeite(bild, motiv, ein)), zeige)

    def _rechne_kacheln(self):
        foto = self.aktuell()
        if not foto or not foto.motiv:
            return
        bild, motiv = foto.bild, foto.motiv
        ein = replace(foto.ein, stil="ohne")

        def rechne():
            klein = bild.copy()
            klein.thumbnail((KACHEL, KACHEL))
            return {n: zu_qimage(verarbeite(klein, motiv, replace(ein, ausschnitt=n)))
                    for n in self.kachel}

        def zeige(wert, fehler):
            if foto is self.aktuell() and wert:
                for n, q in wert.items():
                    self.kachel[n].setIcon(QIcon(QPixmap.fromImage(q)))
        self.arbeiter.starte(rechne, zeige)

    def _zeige_original(self):
        foto = self.aktuell()
        if foto and foto.motiv:
            # Ganzes Foto; was wegfällt, ist abgedunkelt.
            kasten = waehle_ausschnitt(foto.motiv, foto.ein)
            bild = foto.bild.point(lambda x: x * 0.35)
            bild.paste(schneide(foto.bild, kasten),
                       (round(kasten[0] * bild.width), round(kasten[1] * bild.height)))
            self.flaeche.zeige(zu_qimage(bild))

    def _zeige_ergebnis(self):
        if self.ergebnis:
            self.flaeche.zeige(self.ergebnis)

    # ---------- Speichern ----------
    def speichere(self, alle: bool):
        foto = self.aktuell()
        if self.export_offen or not foto:
            return
        fotos = list(self.fotos) if alle and len(self.fotos) > 1 else [foto]
        if not all(f.motiv for f in fotos):
            return
        start = Path(self.config.value("ziel", "") or fotos[0].pfad.parent)
        if len(fotos) == 1:
            vorschlag = freier_pfad(start, foto.pfad.stem, ".jpg")
            name, _ = QFileDialog.getSaveFileName(
                self, "Foto speichern", str(vorschlag), "JPEG (*.jpg);;PNG (*.png)")
            if not name:
                return
            ziel = Path(name)
            if ziel.suffix.lower() not in (".jpg", ".jpeg", ".png"):
                ziel = ziel.with_name(ziel.name + ".jpg")
            self.exportiere_nach(fotos, ziel.parent, ziel)
        else:
            ordner = QFileDialog.getExistingDirectory(self, "Zielordner wählen", str(start))
            if ordner:
                self.exportiere_nach(fotos, Path(ordner))

    def exportiere_nach(self, fotos: list[Foto], ordner: Path, ziel: Path | None = None):
        self.config.setValue("ziel", str(ordner))
        self.zielordner = ordner
        self.export_offen = len(fotos)
        auftraege = [(f.pfad, f.bild, f.motiv, f.ein) for f in fotos]
        fehler: list[str] = []
        self.balken.setRange(0, len(fotos))
        self.balken.setValue(0)
        self.balken.show()
        self.meldung.setText("Wird in voller Auflösung gespeichert …")
        self._knoepfe()

        def naechstes():
            pfad, bild, motiv, ein = auftraege.pop(0)
            z = ziel or freier_pfad(ordner, pfad.stem, ".jpg")
            self.arbeiter.starte(lambda: exportiere(pfad, bild, motiv, ein, z),
                                 lambda w, f: fertig(pfad, f))

        def fertig(pfad, f):
            if f:
                fehler.append(pfad.name)
            self.export_offen -= 1
            self.balken.setValue(len(fotos) - self.export_offen)
            if auftraege:
                naechstes()  # nacheinander, damit grosse Fotos den Speicher nicht füllen
                return
            self.balken.hide()
            n = len(fotos) - len(fehler)
            teile = []
            if n:
                teile.append(("1 Foto" if n == 1 else f"{n} Fotos") + " gespeichert. "
                             '<a href="ordner" style="color:#e3a857">Ordner öffnen</a>')
            if fehler:
                teile.append("Nicht gespeichert: " + ", ".join(fehler))
            self.meldung.setText("<br>".join(teile))
            self._knoepfe()

        naechstes()

    def closeEvent(self, e):
        if self.export_offen:
            antwort = QMessageBox.question(
                self, "Passepartout", "Es werden noch Fotos gespeichert. Trotzdem beenden?")
            if antwort != QMessageBox.StandardButton.Yes:
                e.ignore()
                return
        self.arbeiter.pool.shutdown(wait=False, cancel_futures=True)
        e.accept()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    basis = Path(getattr(sys, "_MEIPASS", Path(__file__).parent.parent))
    app.setWindowIcon(QIcon(str(basis / "assets" / "icon.ico")))
    fenster = Fenster()
    fenster.show()
    pfade = [Path(a) for a in app.arguments()[1:]]
    if pfade:
        fenster.fuege_hinzu(pfade)
    return app.exec()
