# Releases

A release is a tag `vX.Y.Z` on `main` with a section in the
[changelog](../CHANGELOG.md) and these files on its
[page](https://github.com/NishikawaButterfly/electrical-asset-validator/releases):

| File | What it is |
| --- | --- |
| `electrical_asset_validator-X.Y.Z-py3-none-any.whl` | The server: the API, the rules and the reports |
| `electrical_asset_validator-X.Y.Z.tar.gz` | The source archive of the server |
| `electrical-asset-validator-X.Y.Z-requirements.txt` | The packages that the server needs, in the versions that the images install, with their hashes |
| `electrical-asset-validator-page-X.Y.Z.tar.gz` | The built web page, which the server can serve, with the licenses of the code in it |
| `electrical-asset-validator-X.Y.Z.cdx.json` | The packages of the server with their versions and licenses: a software bill of materials in the CycloneDX format |
| `electrical-asset-validator-page-X.Y.Z.cdx.json` | The same for the page |
| `SHA256SUMS` | The SHA-256 of the other six |

Versions 0.1.0 and 0.2.0 have none of them. A
[workflow](../.github/workflows/release.yml) builds the files from the tagged
commit, so they do not depend on anybody's computer.

## Install a release

With Docker, get the source of the release and follow the
[README](../README.md#run-with-docker):

```bash
git clone --branch vX.Y.Z https://github.com/NishikawaButterfly/electrical-asset-validator.git
```

The files are for a computer without Docker. They need Python 3.12 or later, and
are built and tried with 3.12. Download them into an empty directory, and put the
number of the release in place of `X.Y.Z`:

```bash
python -m venv server
server/bin/python -m pip install --require-hashes --requirement electrical-asset-validator-X.Y.Z-requirements.txt
server/bin/python -m pip install --no-deps electrical_asset_validator-X.Y.Z-py3-none-any.whl
mkdir page
tar --extract --file electrical-asset-validator-page-X.Y.Z.tar.gz --directory page
EAV_STATIC_DIR=page server/bin/uvicorn electrical_asset_validator.main:app
```

The page is then at <http://127.0.0.1:8000>, for this computer only. The runs are
kept in `electrical_asset_validator.db` in the same directory, unless
`EAV_DATABASE_URL` names another database. On Windows the programs of the
environment are in `server\Scripts`, and PowerShell sets the variable with
`$env:EAV_STATIC_DIR = "page"`.

The package is not on PyPI, so do not install it from there by its name.

## Check a release

The checksums show that a download is complete:

```bash
sha256sum --check SHA256SUMS
```

They come from the same page as the files, so they do not show who made them. The
signed provenance does. With the [GitHub CLI](https://cli.github.com/):

```bash
gh attestation verify electrical_asset_validator-X.Y.Z-py3-none-any.whl --repo NishikawaButterfly/electrical-asset-validator
```

It passes only if a workflow of this repository built that very file, and it names
the workflow and the tag. Each of the seven files has one.

## Make a release

1. In a pull request, raise the version in `backend/pyproject.toml`, in
   `backend/src/electrical_asset_validator/__init__.py`, in `frontend/package.json`
   and its lock, and in the user manual. Run `uv lock` in `backend`. Give the
   changelog section its version, date and link. `backend/tests/test_version.py`
   fails while they disagree. Then make `assets/screenshots/validation.jpg` again,
   from a run of CI with the new version: it is the top of `en/result-error.png`, down
   to the third finding, in the artifact `page-in-each-language`, and
   `test_decision_stands_above_the_score` in `backend/tests/test_page_browser.py`
   takes it.
2. Merge it, and wait for CI on `main`.
3. Push an annotated tag `vX.Y.Z` on the merge commit. The workflow refuses a tag
   that is not the version of the package. It installs the files in an empty
   environment, validates a sample with them, and leaves them in a draft release.
4. Write the notes of the draft, with what a user of the earlier version has to
   know, and publish it.

A tag and its files do not change after that. A mistake gets a new version.
