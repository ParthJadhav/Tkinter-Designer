"""Generate Tkinter applications from Figma designs."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("tkdesigner")
except PackageNotFoundError:
    __version__ = "uninstalled source"
