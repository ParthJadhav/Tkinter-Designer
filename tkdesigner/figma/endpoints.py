"""Figma file and image endpoints for personal access tokens."""

import time
from urllib.parse import urlencode

import requests


class FigmaAPIError(RuntimeError):
    """Figma rejected the request or returned an invalid response."""


class Files:
    """https://developers.figma.com/docs/rest-api/file-endpoints/"""

    API_ENDPOINT_URL = "https://api.figma.com/v1"
    MAX_RETRY_SECONDS = 5
    MAX_EXPORT_IDS = 100
    MAX_ENCODED_IDS_LENGTH = 7000

    def __init__(self, token, file_key):
        self.token = token.strip()
        self.file_key = file_key

    def _request(self, path, params):
        for attempt in range(2):
            try:
                response = requests.get(
                    f"{self.API_ENDPOINT_URL}{path}",
                    headers={"X-Figma-Token": self.token},
                    params=params,
                    # Figma support says slow file jobs are cancelled after 55 s, so keep reading past that.
                    timeout=(30, 60),
                    allow_redirects=False,
                )
            except requests.Timeout:
                raise FigmaAPIError("The request to Figma timed out. Please try again.") from None
            except (requests.RequestException, UnicodeError):
                raise FigmaAPIError("Could not connect to Figma. Check your connection and token.") from None

            if response.status_code != 429:
                return response
            delay = getattr(response, "headers", {}).get("Retry-After", "")
            seconds = int(delay) if delay.isdecimal() and len(delay) <= 10 else None
            if attempt or seconds is None or seconds > self.MAX_RETRY_SECONDS:
                hint = f"Try again in {seconds} seconds." if seconds is not None else "Wait for your quota to reset."
                raise FigmaAPIError(f"Figma API rate limit exceeded. {hint}")
            time.sleep(seconds)

    def _get_json(self, path, *, params=None) -> dict:
        response = self._request(path, params)
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if not 200 <= response.status_code < 300:
            raise FigmaAPIError(self._format_error(response.status_code, payload))
        if not isinstance(payload, dict):
            raise FigmaAPIError("Figma returned an invalid JSON response.")
        if payload.get("err") or payload.get("error"):
            raise FigmaAPIError(self._format_error(payload.get("status", response.status_code), payload))
        return payload

    def _format_error(self, status_code, payload) -> str:
        if status_code == 401:
            return "Figma rejected the token. Create a new personal access token and try again."
        if status_code == 403:
            return ("Figma denied access. Check that the token is valid, has file_content:read "
                    "access and belongs to someone who can open this file.")
        if status_code == 404:
            return "Figma could not find that file. Check the file URL."
        if isinstance(payload, dict):
            message = payload.get("err") or payload.get("message")
            if isinstance(message, str) and self.token:
                return f"Figma API error ({status_code}): {message.replace(self.token, '[redacted]')}"
        return f"Figma API error ({status_code})."

    def get_file(self, node_id=None) -> dict:
        params = {"ids": node_id} if node_id else None
        payload = self._get_json(f"/files/{self.file_key}", params=params)
        if not isinstance(payload.get("document"), dict):
            raise FigmaAPIError("Figma response did not include a document. Check the token and file URL.")
        return payload

    @classmethod
    def _batches(cls, item_ids):
        # Bound both render work and encoded URL length for long instance IDs.
        batch = []
        length = 0
        for item_id in dict.fromkeys(item_ids):
            size = len(urlencode({"ids": item_id}))
            if batch and (len(batch) >= cls.MAX_EXPORT_IDS or length + size > cls.MAX_ENCODED_IDS_LENGTH):
                yield batch
                batch = []
                length = 0
            batch.append(item_id)
            length += size
        if batch:
            yield batch

    def get_images(self, item_ids, *, version=None) -> dict:
        """Return signed URLs. A null entry means Figma couldn't render that node."""
        images = {}
        for batch in self._batches(item_ids):
            params = {"ids": ",".join(batch), "scale": 2, "format": "png"}
            if version:
                params["version"] = version
            payload = self._get_json(f"/images/{self.file_key}", params=params)
            urls = payload.get("images")
            if not isinstance(urls, dict) or not set(batch).issubset(urls):
                raise FigmaAPIError("Figma returned an incomplete image export.")
            for item_id in batch:
                url = urls[item_id]
                if url is not None and (not isinstance(url, str) or not url.startswith("https://")):
                    raise FigmaAPIError("Figma returned an invalid image URL.")
                images[item_id] = url
        return images

    def get_image(self, item_id) -> str:
        url = self.get_images([item_id])[item_id]
        if url is None:
            raise FigmaAPIError(f"Figma could not export image data for element `{item_id}`.")
        return url
