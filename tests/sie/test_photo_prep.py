"""Phone photos: EXIF rotation applied, long side capped, HEIC routed to ImageMagick, never raises."""

from pathlib import Path

from PIL import Image

from molbhav.intake import photo_prep


def _jpeg(p: Path, size, orientation=None):
    im = Image.new("RGB", size, (200, 200, 200))
    exif = Image.Exif()
    if orientation:
        exif[0x0112] = orientation
    im.save(p, "JPEG", exif=exif)
    return p


def test_exif_rotation_is_applied(tmp_path):
    p = _jpeg(tmp_path / "a.jpg", (400, 200), orientation=6)  # stored landscape, camera held portrait
    out = photo_prep.prepare(p, "jpeg")
    assert out != p and not p.exists()
    with Image.open(out) as im:
        assert im.size == (200, 400)


def test_large_photo_is_capped(tmp_path):
    p = _jpeg(tmp_path / "b.jpg", (4000, 3000))
    out = photo_prep.prepare(p, "jpeg")
    with Image.open(out) as im:
        assert max(im.size) == photo_prep.MAX_SIDE


def test_small_upright_photo_is_untouched(tmp_path):
    p = _jpeg(tmp_path / "c.jpg", (800, 600))
    assert photo_prep.prepare(p, "jpeg") == p and p.exists()


def test_heic_goes_through_imagemagick(tmp_path, monkeypatch):
    p = tmp_path / "d.heic"
    p.write_bytes(b"\x00\x00\x00\x18ftypheic")
    seen = {}

    def fake(cmd, **kw):
        seen["cmd"] = cmd
        Path(cmd[-1]).write_bytes(b"jpg")

        class R:
            returncode = 0

        return R()

    monkeypatch.setattr(photo_prep.subprocess, "run", fake)
    monkeypatch.setattr(photo_prep, "_magick", lambda: ["magick"])
    out = photo_prep.prepare(p, "heic")
    assert out.suffix == ".jpg" and "-auto-orient" in seen["cmd"] and not p.exists()


def test_unreadable_file_keeps_the_original(tmp_path):
    p = tmp_path / "e.jpg"
    p.write_bytes(b"not an image")
    assert photo_prep.prepare(p, "jpeg") == p
