import json

from PIL import Image

from floodcast.operational import hydraulics as hy


def _viewer(root, px):
    (root / "data").mkdir(parents=True)
    (root / "index.html").write_text("<html><body></body></html>")
    (root / "data" / "metadata.json").write_text(json.dumps({"has_satellite": True, "width": 5}))
    Image.new("RGB", (px, px), (90, 120, 60)).save(root / "data" / "satellite.jpg")
    return root


def test_large_picture_gets_a_phone_copy(tmp_path):
    v = _viewer(tmp_path / "v", 3000)
    full = (v / "data" / "satellite.jpg").read_bytes()
    hy.inject_operational_adapter(v)
    with Image.open(v / "data" / "satellite_m.jpg") as im:
        assert im.size == (2048, 2048)
    assert json.loads((v / "data" / "metadata.json").read_text()) == {
        "has_satellite": True, "width": 5, "satellite_m": "satellite_m.jpg"}
    assert (v / "data" / "satellite.jpg").read_bytes() == full
    when = (v / "data" / "satellite_m.jpg").stat().st_mtime_ns
    hy.inject_operational_adapter(v)          # every site build runs it again: nothing is redone
    assert (v / "data" / "satellite_m.jpg").stat().st_mtime_ns == when


def test_small_or_broken_picture_changes_nothing(tmp_path):
    v = _viewer(tmp_path / "small", 900)
    b = _viewer(tmp_path / "broken", 900)
    (b / "data" / "satellite.jpg").write_bytes(b"not a picture")
    for w in (v, b):
        hy.inject_operational_adapter(w)
        assert not (w / "data" / "satellite_m.jpg").exists()
        assert "satellite_m" not in json.loads((w / "data" / "metadata.json").read_text())
        assert "operational.js" in (w / "index.html").read_text()
