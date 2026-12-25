"""Small utility functions."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import io
from itertools import islice
import json
from pathlib import Path
import re
from threading import Event
import time
from typing import Iterable, Optional
from urllib.parse import parse_qs, unquote, urlparse
from uuid import uuid4

import requests
from PIL import Image

IMAGE_RETRY_DELAYS = (0.5, 1)
MAX_IMAGE_DOWNLOADS = 8


@dataclass(frozen=True)
class FigmaFileReference:
    file_key: str
    node_id: Optional[str] = None


def find_between(s, first, last):
    try:
        start = s.index(first) + len(first)
        end = s.index(last, start)

        return s[start:end]
    except ValueError:
        return ""


def build_path(directory: str) -> Path:
    """Resolve the chosen parent without following a build symlink."""
    if not directory.strip():
        raise ValueError("Enter an output directory.")
    output = Path(directory.strip()).expanduser().resolve() / "build"
    if output.is_symlink() or (output.exists() and not output.is_dir()):
        raise ValueError(f"`{output}` is a file or symbolic link. Choose another output directory.")
    return output


def check_output_writable(output: Path) -> None:
    """Fail before any Figma request if the build folder clearly can't be created.

    This is only an early hint: generation still handles its own write errors.
    """
    for folder in output.parents:
        if folder.exists():
            break
    # Generation stages the build in a new folder here, so try the same thing.
    # os.access and tempfile are both unreliable for this on Windows.
    probe = folder / f".tkdesigner-{uuid4().hex}"
    try:
        probe.mkdir()
        probe.rmdir()
    except OSError as exc:
        raise RuntimeError(
            f"Cannot write to `{folder}`: {exc.strerror}. Choose another output directory.") from exc


def parse_figma_url(value: str) -> FigmaFileReference:
    """Extract a Figma file key and optional selected node id from a URL."""
    value = value.strip()
    if re.fullmatch(r"[0-9A-Za-z]+", value):
        return FigmaFileReference(file_key=value)

    parsed = urlparse(value)
    if not parsed.scheme:
        parsed = urlparse(f"https://{value}")

    host = parsed.netloc.lower()
    if parsed.scheme not in {"http", "https"} or host not in {"figma.com", "www.figma.com"}:
        raise ValueError("Invalid Figma URL host.")

    parts = [unquote(part) for part in parsed.path.split("/") if part]
    if len(parts) < 2 or parts[0] not in {"file", "design", "proto"}:
        raise ValueError("Invalid Figma file URL.")
    file_key = parts[1]
    if len(parts) >= 4 and parts[2] == "branch":
        file_key = parts[3]

    if not file_key or not re.fullmatch(r"[0-9A-Za-z]+", file_key):
        raise ValueError("Invalid Figma file URL.")

    query = parse_qs(parsed.query)
    node_id = query.get("node-id", [None])[0]
    if node_id:
        node_id = unquote(node_id).replace("-", ":")

    return FigmaFileReference(file_key=file_key, node_id=node_id)


def _is_transient(exc) -> bool:
    if isinstance(exc, requests.HTTPError):
        return exc.response.status_code >= 500
    return isinstance(exc, (requests.ConnectionError, requests.exceptions.ChunkedEncodingError))


def fetch_image(url, stop=None) -> bytes:
    """Download an image, retrying brief failures: a failed build costs new Figma API requests.

    Setting the `stop` event prevents further retries.
    """
    if not url or not isinstance(url, str):
        raise RuntimeError("Figma did not return an image URL for this element.")

    timeouts = 0
    for delay in (*IMAGE_RETRY_DELAYS, None):
        try:
            response = requests.get(url, timeout=30)
            response.raise_for_status()
            return response.content
        except requests.Timeout:
            # Each timeout has already waited 30 seconds, so only retry one.
            timeouts += 1
            if delay is None or timeouts > 1:
                raise RuntimeError("The image download timed out. Please try again.") from None
        except requests.RequestException as exc:
            if delay is None or not _is_transient(exc):
                # Signed asset URLs can contain credentials in their query strings.
                raise RuntimeError("Could not download an image from Figma. Please try again.") from None
        time.sleep(delay)
        if stop and stop.is_set():
            raise RuntimeError("The image download was stopped.")


def download_image(url, image_path, size=None):
    _save_image(fetch_image(url), image_path, size)


def download_images(downloads):
    """Fetch (url, path, size) images in parallel, but decode and save them one at a time.

    Finishing in order keeps errors deterministic, and starting a download only after
    saving an image limits how many fetched images are held in memory.
    """
    if not downloads:
        return
    stop = Event()
    # Leaving the pool waits for running downloads, including after an error.
    with ThreadPoolExecutor(MAX_IMAGE_DOWNLOADS) as pool:
        remaining = ((pool.submit(fetch_image, url, stop), path, size) for url, path, size in downloads)
        running = deque(islice(remaining, MAX_IMAGE_DOWNLOADS))
        try:
            while running:
                future, path, size = running.popleft()
                _save_image(future.result(), path, size)
                running.extend(islice(remaining, 1))
        finally:
            stop.set()


def _save_image(content, image_path, size):
    try:
        with Image.open(io.BytesIO(content)) as source:
            im = source.convert("RGBA")
    except (OSError, Image.DecompressionBombError) as exc:
        raise RuntimeError("Figma returned an unreadable image.") from exc
    if size:
        width, height = size
        width = max(1, int(round(width)))
        height = max(1, int(round(height)))
        if im.size != (width, height):
            im = im.resize((width, height), Image.Resampling.LANCZOS)
    with open(image_path, "wb") as file:
        im.save(file, format="PNG")


def color_to_hex(color: Optional[dict], fallback: str = "#FFFFFF") -> str:
    if not isinstance(color, dict):
        return fallback

    try:
        r, g, b = [round(float(color.get(channel, 0)) * 255) for channel in "rgb"]
    except (TypeError, ValueError):
        return fallback

    return f"#{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"


def paint_to_hex(paints: Optional[Iterable[dict]], fallback: str = "#FFFFFF") -> str:
    if not paints:
        return fallback

    for paint in paints:
        if not isinstance(paint, dict) or not paint.get("visible", True):
            continue
        if paint.get("type") == "SOLID":
            return color_to_hex(paint.get("color"), fallback=fallback)

    return fallback


def contrasting_text_color(background_hex: str) -> str:
    value = background_hex.strip().lstrip("#")
    if len(value) != 6:
        return "#000716"
    try:
        r, g, b = (int(value[index:index + 2], 16) for index in (0, 2, 4))
    except ValueError:
        return "#000716"

    luminance = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
    return "#FFFFFF" if luminance < 0.45 else "#000716"


def python_string_literal(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)
