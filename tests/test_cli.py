import logging
import runpy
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
def test_verbose_env_parsing_does_not_crash(value, verbose, monkeypatch):
    # Re-run module startup with a fresh logger, independent of pytest's handlers.
    monkeypatch.setenv("TKDESIGNER_VERBOSE", value)
    monkeypatch.setattr(logging, "root", logging.RootLogger(logging.NOTSET))
    runpy.run_path(cli.__file__)
    assert logging.getLogger().level == (logging.INFO if verbose else logging.WARNING)


@pytest.mark.parametrize("flag", ["-V", "--version"])
def test_version_without_credentials(flag, monkeypatch):
    from tkdesigner import __version__
    monkeypatch.delenv("FIGMA_TOKEN", raising=False)
    monkeypatch.setenv("TKDESIGNER_VERBOSE", "true")
    result = subprocess.run([sys.executable, "-m", "tkdesigner", flag], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == f"tkdesigner {__version__}"


def test_cli_errors_do_not_print_tokens_or_tracebacks(figma, monkeypatch, tmp_path, caplog, capsys):
    figma((403, {}, {}))
    monkeypatch.setattr(sys, "argv", ["tkdesigner", "ABC", "sensitive-token", "-o", str(tmp_path)])
    with caplog.at_level(logging.INFO), pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "file_content:read" in err
    assert "Traceback" not in err
    assert "sensitive-token" not in caplog.text + err


def test_cli_rejects_symlink_before_generation(tmp_path, monkeypatch, capsys):
    (tmp_path / "build").symlink_to(tmp_path, target_is_directory=True)
    monkeypatch.setattr(sys, "argv", ["tkdesigner", "ABC", "token", "-f", "-o", str(tmp_path)])
    with pytest.raises(SystemExit):
        cli.main()
    assert "symbolic link" in capsys.readouterr().err


def test_no_implicit_overwrite_without_tty(tmp_path, monkeypatch, capsys):
    (tmp_path / "build").mkdir()
    (tmp_path / "build/gui.py").write_text("old")
    monkeypatch.setattr(sys, "argv", ["tkdesigner", "ABC", "token", "-o", str(tmp_path)])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    with pytest.raises(SystemExit):
        cli.main()
    assert "--force" in capsys.readouterr().err
    assert (tmp_path / "build/gui.py").read_text() == "old"
