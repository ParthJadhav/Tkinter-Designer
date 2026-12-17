# Building Tkinter Designer

Use Python 3.9 or newer and [Poetry 2](https://python-poetry.org/docs/#installation). Run these commands in the repository root.

```bash
poetry install
poetry check --strict --lock
make build
```

The build runs Flake8 and pytest, then writes the wheel and source distribution to `dist/`. The tests simulate Figma responses and require no token. Tk widget tests need a working Tk installation and display. On headless Linux, run `xvfb-run -a make build`.

To validate distribution metadata with [Twine](https://twine.readthedocs.io/), run `twine check --strict dist/*`. Install the wheel in a fresh virtual environment and check `tkdesigner --version` and `python -m tkdesigner --help` from outside the checkout.

## Releases

The [release workflow](../.github/workflows/build.yml) builds and checks distributions on pull requests, pushes to `master` and manual runs. Publishing happens only on a pushed `v*` tag whose version matches `poetry version -s`.

For a release, update the package version with `poetry version` and merge the change through a pull request. Tag the approved commit with the matching version prefixed by `v`. The publish job reads the repository’s `PYPI_API_TOKEN` secret. Verify the workflow result and the published distribution on [PyPI](https://pypi.org/project/tkdesigner/).
