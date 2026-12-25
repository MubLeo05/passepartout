import numpy as np
import pytest
from PIL import Image

from passepartout.bild import analysiere, lade, optimiere
from passepartout.ausschnitt import FORMATE, GANZ, finde_motiv, schneide, vorschlaege
from passepartout.export import exportiere, freier_pfad
from passepartout.rahmen import (
    GANZES_FOTO, STILE, Einstellungen, rahme, verarbeite, waehle_stil)


def foto(b=600, h=400):
    y, x = np.mgrid[0:h, 0:b]
    a = np.stack([x * 200 / b + 30, y * 180 / h + 30, np.full((h, b), 90)], axis=2)
    return Image.fromarray(a.astype(np.uint8))


@pytest.mark.parametrize("stil", STILE)
@pytest.mark.parametrize("format_", FORMATE)
@pytest.mark.parametrize("groesse", [(600, 400), (400, 600), (900, 200), (40, 30)])
def test_format_stimmt_und_foto_passt_hinein(stil, format_, groesse):
    img = foto(*groesse)
    aus = rahme(img, analysiere(img), Einstellungen(stil=stil, format=format_))
    assert aus.width >= img.width and aus.height >= img.height
    if FORMATE[format_] and stil != "ohne":
        assert abs(aus.width - aus.height * FORMATE[format_]) <= 2


@pytest.mark.parametrize("stil", ["galerie", "holz", "weiss", "schwarz", "farbe"])
def test_foto_bleibt_im_rahmen_unveraendert(stil):
    img = foto()
    aus = rahme(img, analysiere(img), Einstellungen(stil=stil))
    x, y = (aus.width - img.width) // 2, (aus.height - img.height) // 2
    assert aus.crop((x, y, x + img.width, y + img.height)).tobytes() == img.tobytes()


def test_staerke_null_aendert_nichts():
    img = foto()
    assert optimiere(img, analysiere(img), 0).tobytes() == img.tobytes()


def test_flaues_foto_bekommt_mehr_kontrast():
    flau = foto().point(lambda v: 70 + v * 0.4)
    aus = optimiere(flau, analysiere(flau), 1)
    assert np.asarray(aus.convert("L")).std() > np.asarray(flau.convert("L")).std() * 1.1


def test_schwarzweiss_bleibt_neutral():
    img = foto().convert("L").convert("RGB")
    an = analysiere(img)
    aus = np.asarray(optimiere(img, an, 1)).astype(int)
    assert an.monochrom and waehle_stil(an) == "galerie"
    assert np.ptp(aus, axis=2).max() == 0


def test_exif_drehung_transparenz_und_16bit(tmp_path):
    exif = Image.Exif()
    exif[274] = 6
    foto().save(tmp_path / "a.jpg", exif=exif)
    assert lade(tmp_path / "a.jpg").size == (400, 600)
    Image.new("RGBA", (20, 20), (0, 0, 0, 0)).save(tmp_path / "b.png")
    assert lade(tmp_path / "b.png").getpixel((5, 5)) == (255, 255, 255)
    Image.fromarray(np.full((20, 20), 32896, np.uint16)).save(tmp_path / "c.png")
    assert lade(tmp_path / "c.png").getpixel((5, 5)) == (128, 128, 128)


def test_heic(tmp_path):
    foto().save(tmp_path / "a.heic")
    assert lade(tmp_path / "a.heic").size == (600, 400)


def test_export_ohne_metadaten_und_ohne_ueberschreiben(tmp_path):
    exif = Image.Exif()
    exif[271] = "Kamera"
    quelle = tmp_path / "a.jpg"
    foto().save(quelle, exif=exif)
    vorher = quelle.read_bytes()
    bild = lade(quelle)
    ziele = [exportiere(quelle, bild, finde_motiv(bild), Einstellungen(), freier_pfad(tmp_path, "a", ".jpg"))
             for _ in range(2)]
    assert [z.name for z in ziele] == ["a_ausschnitt.jpg", "a_ausschnitt_2.jpg"]
    assert quelle.read_bytes() == vorher
    with Image.open(ziele[0]) as aus:
        assert not aus.getexif()


def szene(cx, cy, b=900, h=600, r=70):
    """Bunter, gemusterter Kreis auf ruhigem Grund."""
    y, x = np.mgrid[0:h, 0:b]
    a = np.full((h, b, 3), (150, 170, 185), np.uint8)
    innen = (x - cx) ** 2 + (y - cy) ** 2 < r * r
    a[innen] = np.where(((x // 12 + y // 12) % 2)[innen][:, None], (210, 60, 30), (250, 200, 60))
    return Image.fromarray(a)


@pytest.mark.parametrize("ort", [(150, 450), (450, 300), (740, 150)])
@pytest.mark.parametrize("format_", FORMATE)
def test_motiv_ist_ganz_im_ausschnitt(ort, format_):
    img = szene(*ort)
    x0, y0, x1, y1 = vorschlaege(finde_motiv(img), format_, 0.5)[0]
    assert x0 * 900 <= ort[0] - 70 and x1 * 900 >= ort[0] + 70
    assert y0 * 600 <= ort[1] - 70 and y1 * 600 >= ort[1] + 70
    assert (x1 - x0) * (y1 - y0) < 0.8


@pytest.mark.parametrize("groesse", [(900, 600), (600, 900), (1600, 300), (60, 40)])
@pytest.mark.parametrize("format_", FORMATE)
@pytest.mark.parametrize("naehe", [0, 0.5, 1])
def test_vorschlaege_gueltig_und_im_format(groesse, format_, naehe):
    img = foto(*groesse)
    auswahl = vorschlaege(finde_motiv(img), format_, naehe)
    assert auswahl and len(set(auswahl)) == len(auswahl)
    for k in auswahl:
        assert 0 <= k[0] < k[2] <= 1 and 0 <= k[1] < k[3] <= 1
        teil = schneide(img, k)
        soll = FORMATE[format_] or (img.width / img.height if format_ == "Original" else None)
        if soll:
            assert abs(teil.width - teil.height * soll) <= 1 + soll


def test_naeher_schneidet_enger():
    m = finde_motiv(szene(450, 300))
    flaeche = [(k[2] - k[0]) * (k[3] - k[1])
               for k in (vorschlaege(m, "Original", n)[0] for n in (0, 0.5, 1))]
    assert flaeche[0] >= flaeche[1] >= flaeche[2] and flaeche[0] > flaeche[2]


def test_einfarbiges_foto_und_ganzes_foto():
    img = Image.new("RGB", (300, 200), "gray")
    m = finde_motiv(img)
    assert vorschlaege(m, "Automatisch", 0.5)
    assert schneide(img, GANZ) is img
    ein = Einstellungen(ausschnitt=GANZES_FOTO)
    assert verarbeite(img, m, ein).size == img.size


def test_vorschau_entspricht_export():
    gross = szene(1500, 900, 2400, 1600, 300)
    klein = gross.resize((1200, 800))
    m, ein = finde_motiv(klein), Einstellungen()
    a = verarbeite(gross, m, ein, klein)
    b = verarbeite(klein, m, ein)
    assert abs(a.width - 2 * b.width) <= 2
    a, b = (np.asarray(i.resize((300, 200))).astype(int) for i in (a, b))
    assert np.abs(a - b).mean() < 4
