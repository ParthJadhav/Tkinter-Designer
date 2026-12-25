import io
import json

from PIL import Image
import pytest
import requests


@pytest.fixture
def figma(monkeypatch):
    """Fake the HTTP boundary while exercising real JSON, PNG and file handling."""
    calls = []
    stream = io.BytesIO()
    Image.new("RGBA", (4, 4), (20, 40, 60, 128)).save(stream, format="PNG")

    def install(*responses):
        def get(url, **kwargs):
            calls.append((url, kwargs))
            result = next(queue)
            if isinstance(result, Exception):
                raise result
            response = requests.Response()
            status, body, headers = result
            response.status_code = status
            response.headers.update(headers)
            response._content = body if isinstance(body, bytes) else json.dumps(body).encode()
            return response

        queue = iter(responses)
        monkeypatch.setattr(requests, "get", get)
        return calls

    install.png = stream.getvalue()
    return install
