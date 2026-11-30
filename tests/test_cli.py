import logging
import os
import subprocess
import sys

import pytest

from tkdesigner import cli


def test_cli_missing_token_explains_quoted_figma_urls(monkeypatch, capsys):
    monkeypatch.delenv("FIGMA_TOKEN", raising=False)
    monkeypatch.setattr(sys, "argv", ["tkdesigner", "ABCdef123456"])

    with pytest.raises(SystemExit):
        cli.main()

    assert "wrap the URL in quotes" in capsys.readouterr().err


@pytest.mark.parametrize("value, verbose", [
    ("1", True), ("true", True), ("YES", True), ("on", True),
    ("0", False), ("", False), ("maybe", False),
])
def test_verbose_env_parsing_does_not_crash(value, verbose):
    code = "import logging, tkdesigner.cli; print(logging.getLogger().level)"
    env = {**os.environ, "TKDESIGNER_VERBOSE": value}
    out = subprocess.run([sys.executable, "-c", code], env=env,
                         capture_output=True, text=True, check=True).stdout
    assert int(out) == (logging.INFO if verbose else logging.WARN)
