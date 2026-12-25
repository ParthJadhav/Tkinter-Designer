"""Tkinter Designer command-line interface."""

import argparse
import logging
import os
import sys

from tkdesigner import __version__
from tkdesigner.designer import Designer
from tkdesigner.utils import build_path, check_output_writable, parse_figma_url


_verbose = os.getenv("TKDESIGNER_VERBOSE", "").strip().lower()
if _verbose in ("1", "true", "yes", "on"):
    log_level = logging.INFO
else:
    log_level = logging.WARN

logging.basicConfig(level=log_level)


def main():
    parser = argparse.ArgumentParser(
        prog="tkdesigner", description="Generate Tkinter GUI code from a Figma design.")

    parser.add_argument("-V", "--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "-o", "--output", type=str, default=".",
        help=(
            "Folder to output code and image assets to. "
            "Defaults to current working directory."))
    parser.add_argument(
        "-f", "--force", action="store_true",
        help=(
            "Replace the build subdirectory without prompting. "
            "The previous build is removed after generation succeeds."))
    parser.add_argument(
        "-t", "--template", choices=("script", "class", "pages"), default="script",
        help=(
            "Generated code style. Use `class` for a class-based Tkinter app "
            "or `pages` for one app with frame-to-frame navigation. "
            "Defaults to script."))
    parser.add_argument(
        "--theme", type=str, default="",
        help=(
            "Optional ttk theme name to apply in generated apps, such as "
            "`clam`, `alt`, or `default`."))

    parser.add_argument(
        "file_url", type=str, help="File url of the Figma design.")
    parser.add_argument(
        "token", type=str, nargs="?",
        help=(
            "Figma token. Can also be provided with the FIGMA_TOKEN "
            "environment variable."))

    args = parser.parse_args()

    try:
        figma_reference = parse_figma_url(args.file_url)
        output_path = build_path(args.output)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))

    token = (args.token or os.getenv("FIGMA_TOKEN", "")).strip()
    if not token:
        parser.error(
            "missing Figma token. If your Figma URL contains `?` or `&`, "
            "wrap the URL in quotes so your shell does not split it.")
    logging.info("Generating %s template in %s", args.template, output_path)
    try:
        clean = args.force
        if output_path.exists() and any(output_path.iterdir()) and not clean:
            if not sys.stdin.isatty():
                parser.error(f"Directory `{output_path}` is not empty. Use --force to replace it.")
            response = input(f"Replace all contents of `{output_path}`? [y/N] ")
            if response.strip().lower() not in ("y", "yes"):
                parser.exit(1, "Aborted.\n")
            clean = True

        check_output_writable(output_path)
        designer = Designer(
            token,
            figma_reference.file_key,
            output_path,
            node_id=figma_reference.node_id,
            template_style=args.template,
            theme=args.theme.strip(),
        )
        designer.design(clean=clean)
    except (OSError, RuntimeError, ValueError, EOFError) as exc:
        parser.exit(1, f"Generation failed: {exc}\n")
    print(f"Project successfully generated at {output_path}.")


if __name__ == "__main__":
    main()
