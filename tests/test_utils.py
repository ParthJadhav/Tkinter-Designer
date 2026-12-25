import traceback

from PIL import Image
import pytest
import requests

from tkdesigner.constants import ASSETS_PATH
from tkdesigner.utils import find_between, download_image, parse_figma_url


def test_assets_path():
    assert ASSETS_PATH == "./assets"


def test_find_between():
    assert find_between("abcdefg", "c", "g") == "def"
    assert find_between("http://someurl.com/?q=somequery",
                        "/",
                        "?"
                        ) == "/someurl.com/"


def test_parse_figma_url_supports_current_figma_links():
    reference = parse_figma_url(
        "https://www.figma.com/design/ABCdef123456/My-App?"
        "node-id=4-41&t=token")

    assert reference.file_key == "ABCdef123456"
    assert reference.node_id == "4:41"


def test_parse_figma_url_supports_legacy_file_links():
    reference = parse_figma_url(
        "https://www.figma.com/file/W3ekOTW6bFvGiUrndEpC4S/"
        "Untitled?node-id=4%3A41")

    assert reference.file_key == "W3ekOTW6bFvGiUrndEpC4S"
    assert reference.node_id == "4:41"


def test_download_image(figma, tmp_path):
    figma((200, figma.png, {}))
    path = tmp_path / "test.png"
    download_image("https://assets.example/test", path, size=(10.2, 5))
    with Image.open(path) as image:
        assert image.size == (10, 5)
        assert image.mode == "RGBA"
        assert image.getpixel((0, 0))[3] == 128


@pytest.mark.parametrize("status", [200, 403])
def test_download_failure_does_not_include_signed_url(figma, tmp_path, status):
    figma((status, b"not an image", {}))
    with pytest.raises(RuntimeError) as err:
        download_image("https://assets.example/test?secret", tmp_path / "test.png")
    assert "secret" not in str(err.value)


SIGNED_URL = "https://assets.example/test?secret"
SERVER_ERROR = (503, b"", {})
TIMEOUT = requests.ReadTimeout(SIGNED_URL)
DISCONNECT = requests.ConnectionError(SIGNED_URL)
INCOMPLETE = requests.exceptions.ChunkedEncodingError(SIGNED_URL)


@pytest.mark.parametrize("failures", [
    [SERVER_ERROR], [TIMEOUT], [DISCONNECT], [INCOMPLETE], [SERVER_ERROR, DISCONNECT], [TIMEOUT, INCOMPLETE],
])
def test_download_retries_transient_failures(figma, tmp_path, monkeypatch, failures):
    delays = []
    monkeypatch.setattr("time.sleep", delays.append)
    calls = figma(*failures, (200, figma.png, {}))
    download_image(SIGNED_URL, tmp_path / "test.png")
    assert (tmp_path / "test.png").exists()
    assert calls == [(SIGNED_URL, {"timeout": 30})] * (len(failures) + 1)
    assert delays == [0.5, 1][:len(failures)]


@pytest.mark.parametrize("failure, attempts, message", [
    (SERVER_ERROR, 3, "Could not download an image from Figma. Please try again."),
    (DISCONNECT, 3, "Could not download an image from Figma. Please try again."),
    (TIMEOUT, 2, "The image download timed out. Please try again."),
    ((403, b"", {}), 1, "Could not download an image from Figma. Please try again."),
    ((404, b"", {}), 1, "Could not download an image from Figma. Please try again."),
    ((200, b"corrupt", {}), 1, "Figma returned an unreadable image."),
])
def test_download_attempts_are_bounded(figma, tmp_path, monkeypatch, failure, attempts, message):
    delays = []
    monkeypatch.setattr("time.sleep", delays.append)
    calls = figma(*[failure] * 4)
    with pytest.raises(RuntimeError) as err:
        download_image(SIGNED_URL, tmp_path / "test.png")
    assert str(err.value) == message
    assert "secret" not in "".join(traceback.format_exception(err.type, err.value, err.tb))
    assert len(calls) == attempts
    assert delays == [0.5, 1][:attempts - 1]


def test_branch_and_prototype_links():
    assert parse_figma_url("figma.com/design/ABC/branch/DEF/Title").file_key == "DEF"
    assert parse_figma_url("https://figma.com/proto/ABC/Title?node-id=1-2").node_id == "1:2"
