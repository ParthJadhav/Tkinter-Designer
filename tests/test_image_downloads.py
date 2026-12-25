"""Images are fetched in parallel but saved in order, with predictable failures."""

from io import BytesIO
from threading import Barrier, Event, active_count

from PIL import Image
import pytest
import requests

from tkdesigner.designer import Designer
from tkdesigner.figma.endpoints import FigmaAPIError
from tkdesigner.figma.frame import Frame

BOX = {"x": 0, "y": 0, "width": 4, "height": 4}


def frame(*ids):
    children = [{"id": i, "name": "Image", "type": "RECTANGLE", "absoluteBoundingBox": BOX} for i in ids]
    return {"id": "f", "type": "FRAME", "absoluteBoundingBox": BOX, "children": children}


def png(red=0):
    stream = BytesIO()
    Image.new("RGBA", (4, 4), (red, 0, 0, 255)).save(stream, format="PNG")
    return stream.getvalue()


def response(body, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = body
    return result


@pytest.fixture
def cdn(figma, monkeypatch):
    """Answer the API requests for these frames, and CDN requests with `download(id)`."""
    def install(download, *frames, missing=()):
        ids = [child["id"] for node in frames for child in node["children"]]
        urls = {i: None if i in missing else f"https://cdn.example/{i}" for i in ids}
        figma((200, {"document": {"children": [{"type": "CANVAS", "children": frames}]}}, {}),
              (200, {"images": urls}, {}))
        api_get = requests.get
        fetched = []

        def get(url, **kwargs):
            if not url.startswith("https://cdn.example/"):
                return api_get(url, **kwargs)
            assert "headers" not in kwargs
            item_id = url.rpartition("/")[2]
            fetched.append(item_id)
            return download(item_id)

        monkeypatch.setattr(requests, "get", get)
        return fetched
    return install


def test_downloads_overlap_across_frames(cdn, tmp_path):
    barrier = Barrier(8)

    def download(_):
        barrier.wait(timeout=5)
        return response(png())

    ids = [str(i) for i in range(16)]
    fetched = cdn(download, *[frame(*ids[i:i + 4]) for i in range(0, 16, 4)])
    Designer("token", "key", tmp_path / "build").design()
    assert sorted(fetched) == sorted(ids)
    assert len(list(tmp_path.glob("build/assets/*/*.png"))) == 16


def test_missing_export_in_last_frame_fails_before_downloading(cdn, tmp_path):
    fetched = cdn(lambda _: response(png()), frame("1", "2"), frame("3"), missing=["3"])
    with pytest.raises(FigmaAPIError, match="could not export image data for Image `3`"):
        Designer("token", "key", tmp_path / "build").design()
    assert fetched == []


def test_first_failure_waits_for_running_downloads_and_keeps_build(cdn, tmp_path, monkeypatch):
    second_failed, third_started, first_failed, stop = Event(), Event(), Event(), Event()
    # Hold the retry delay until the failure is handled, instead of racing a real delay.
    monkeypatch.setattr("tkdesigner.utils.Event", lambda: stop)
    monkeypatch.setattr("time.sleep", lambda _: stop.wait(5))

    def download(item_id):
        if item_id == "1":
            assert second_failed.wait(5) and third_started.wait(5)
            first_failed.set()
            return response(b"corrupt")
        if item_id == "2":
            second_failed.set()
            return response(b"", status=403)
        if item_id == "3":
            third_started.set()
            assert first_failed.wait(5)
            # Normally retried after a delay.
            raise requests.ConnectionError
        return response(png())

    output = tmp_path / "build"
    output.mkdir()
    (output / "gui.py").write_text("original")
    fetched = cdn(download, frame(*[str(i) for i in range(1, 11)]))
    designer = Designer("token", "key", output)
    threads = active_count()
    with pytest.raises(RuntimeError, match="unreadable image"):
        designer.design(clean=True)
    assert active_count() == threads
    assert fetched.count("3") == 1
    assert not {"9", "10"} & set(fetched)
    assert list(tmp_path.iterdir()) == [output]
    assert (output / "gui.py").read_text() == "original"


def test_out_of_order_responses_are_saved_to_their_own_elements(cdn, tmp_path):
    last_fetched = Event()

    def download(item_id):
        if item_id == "3":
            last_fetched.set()
        else:
            assert last_fetched.wait(5)
        return response(png(int(item_id)))

    cdn(download)
    # A directly constructed frame has all its files once the constructor returns.
    page = Frame(frame("1", "2", "3"), None, tmp_path, image_urls={i: f"https://cdn.example/{i}" for i in "123"})
    assert [element.id for element in page.elements] == ["1", "2", "3"]
    for element in page.elements:
        with Image.open(page.assets_path / element.image_path) as image:
            assert image.getpixel((0, 0))[0] == int(element.id)


def test_all_missing_exports_are_reported_in_one_error(cdn, tmp_path):
    first, second = frame("1:0", "1:1", "1:2"), frame("2:0", "2:1")
    for child, name in zip(first["children"] + second["children"], ("ButtonHover", "Photo", "Button", "TextBox", "Image")):
        child["name"] = name
    first["children"][1]["type"] = "VECTOR"  # Optional: drawn as a black rectangle when Figma can't render it.
    fetched = cdn(lambda _: response(png()), first, second, missing=["1:0", "1:1", "1:2", "2:0"])
    with pytest.raises(FigmaAPIError) as error:
        Designer("token", "key", tmp_path / "build").design()
    assert str(error.value) == (
        "Figma could not export image data for ButtonHover `1:0`, Button `1:2`, TextEntry `2:0`.")
    assert fetched == []


def test_long_list_of_missing_exports_is_capped(cdn, tmp_path):
    ids = [str(i) for i in range(1, 24)]
    cdn(None, frame(*ids), missing=ids)
    with pytest.raises(FigmaAPIError, match=r"Image `19`, Image `20` and 3 more\.$"):
        Designer("token", "key", tmp_path / "build").design()
