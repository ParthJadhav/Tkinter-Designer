import pytest

from tkdesigner.figma.endpoints import Files, FigmaAPIError


def test_selected_file_uses_scoped_request(figma):
    calls = figma((200, {"document": {}}, {}))
    client = Files("secret", "ABC123")
    client.get_file("4:41")
    assert "secret" not in str(client)
    assert calls == [("https://api.figma.com/v1/files/ABC123", {
        "headers": {"X-Figma-Token": "secret"},
        "params": {"ids": "4:41"},
        "timeout": (30, 60),
        "allow_redirects": False,
    })]


@pytest.mark.parametrize("status,body,message", [
    (401, [], "rejected"),
    (403, b"Forbidden", "file_content:read"),
    (404, None, "file URL"),
    (500, b"<html>oops</html>", "500"),
    (302, b"", "302"),
    (200, b"bad", "invalid JSON"),
    (200, {"document": None}, "document"),
    (200, {"err": "invalid secret", "status": 400}, "invalid"),
])
def test_invalid_response(figma, status, body, message):
    figma((status, body, {}))
    with pytest.raises(FigmaAPIError, match=message) as err:
        Files("secret", "key").get_file()
    assert "secret" not in str(err.value)


def test_retry_short_rate_limit_once(figma, monkeypatch):
    delays = []
    monkeypatch.setattr("time.sleep", delays.append)
    calls = figma((429, b"", {"Retry-After": "2"}), (200, {"document": {}}, {}))
    assert Files("secret", "key").get_file() == {"document": {}}
    assert delays == [2]
    assert len(calls) == 2


@pytest.mark.parametrize("delay", ["120", "n/a", "-1"])
def test_no_long_or_invalid_wait(figma, delay):
    calls = figma((429, b"quota", {"Retry-After": delay}))
    hint = "120 seconds" if delay == "120" else "quota"
    with pytest.raises(FigmaAPIError, match=f"rate limit exceeded.*{hint}"):
        Files("secret", "key").get_file()
    assert len(calls) == 1


def test_bounded_deduplicated_exports(figma):
    ids = [f"1:{i}" for i in range(101)]
    calls = figma((200, {"images": dict.fromkeys(ids[:100], "https://assets.example/image")}, {}),
                  (200, {"images": {ids[100]: None}}, {}))
    client = Files("secret", "key")
    assert client.get_images([]) == {}
    urls = client.get_images(ids + ids)
    assert list(urls) == ids
    assert urls["1:100"] is None
    assert [call[1]["params"]["ids"] for call in calls] == [",".join(ids[:100]), ids[-1]]


@pytest.mark.parametrize("images", [None, [], {}, {"1:2": 1}, {"1:2": "http://example.com"}])
def test_invalid_export_response(figma, images):
    figma((200, {"images": images}, {}))
    with pytest.raises(FigmaAPIError, match="image"):
        Files("secret", "key").get_image("1:2")


def test_repeated_rate_limit_stops_after_one_retry(figma, monkeypatch):
    delays = []
    monkeypatch.setattr("time.sleep", delays.append)
    response = (429, {}, {"Retry-After": "2"})
    calls = figma(response, response)
    with pytest.raises(FigmaAPIError, match="2 seconds"):
        Files("secret", "key").get_file()
    assert len(calls) == 2
    assert delays == [2]


def test_long_instance_ids_split_without_losing_ids():
    ids = [f"I{i}:1" + ";100:200" * 40 for i in range(20)]
    batches = list(Files._batches(ids))
    assert len(batches) > 1
    assert [item for batch in batches for item in batch] == ids
