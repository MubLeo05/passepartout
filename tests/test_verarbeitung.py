import numpy as np
import pytest
from PIL import Image

from passepartout.bild import analysiere, lade, optimiere
from passepartout.export import exportiere, freier_pfad
from passepartout.rahmen import FORMATE, STILE, Einstellungen, rahme, verarbeite, waehle_stil


def foto(b=600, h=400):
    y, x = np.mgrid[0:h, 0:b]
    a = np.stack([x * 200 / b + 30, y * 180 / h + 30, np.full((h, b), 90)], axis=2)
    return Image.fromarray(a.astype(np.uint8))


@pytest.mark.parametrize("stil", STILE)
@pytest.mark.parametrize("format_", FORMATE)
@pytest.mark.parametrize("groesse", [(600, 400), (400, 600), (900, 200), (40, 30)])
def test_format_stimmt_und_foto_passt_hinein(stil, format_, groesse):
    img = foto(*groesse)
    aus = rahme(img, analysiere(img), Einstellungen(stil, format_))
    assert aus.width >= img.width and aus.height >= img.height
    if FORMATE[format_]:
        assert abs(aus.width - aus.height * FORMATE[format_]) <= 2


@pytest.mark.parametrize("stil", ["galerie", "holz", "weiss", "schwarz", "farbe"])
def test_foto_bleibt_im_rahmen_unveraendert(stil):
    img = foto()
    aus = rahme(img, analysiere(img), Einstellungen(stil))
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
    an = analysiere(lade(quelle))
    ziele = [exportiere(quelle, an, Einstellungen(), freier_pfad(tmp_path, "a", ".jpg"))
             for _ in range(2)]
    assert [z.name for z in ziele] == ["a_gerahmt.jpg", "a_gerahmt_2.jpg"]
    assert quelle.read_bytes() == vorher
    with Image.open(ziele[0]) as aus:
        assert not aus.getexif()


def test_vorschau_entspricht_export():
    gross = foto(2400, 1600)
    an, ein = analysiere(gross), Einstellungen("holz")
    a = verarbeite(gross, an, ein).resize((300, 200))
    b = verarbeite(gross.resize((1200, 800)), an, ein).resize((300, 200))
    assert np.abs(np.asarray(a).astype(int) - np.asarray(b)).mean() < 3
