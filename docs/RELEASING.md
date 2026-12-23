# Releasing

A release is a Python package on PyPI and installers on GitHub.

## How PyPI publishing works

`.github/workflows/publish.yml` tests, builds and uploads a package. It uses PyPI's
[trusted publishing](https://docs.pypi.org/trusted-publishers/), so there is no API token
to store or leak.

### Once

1. Create accounts on [PyPI](https://pypi.org) and [TestPyPI](https://test.pypi.org).
2. On each site, open *Your account → Publishing* and add a pending publisher for
   `stem-tutor`, then another for `stem-tutor-half-life`:

   | Field | Value |
   |---|---|
   | Owner | `Space-Paragon1` |
   | Repository | `Offline-STEM-Tutor` |
   | Workflow | `publish.yml` |
   | Environment | `pypi` (or `testpypi` on TestPyPI) |

3. In the repository's *Settings → Environments*, create `pypi` and `testpypi`. Adding
   yourself as a required reviewer on `pypi` means nothing is published by accident.

The workflow appears in the Actions tab once it is on the default branch.

## Every release

1. Update the version in `backend/pyproject.toml`, `package.json` and `src-tauri/Cargo.toml`,
   and `CHANGELOG.md`. Run `npm install --package-lock-only` to update the lock file, then
   check them all with `python3 scripts/release_notes.py v0.9.0`.
2. Merge that, then tag it:

    ```bash
    git tag v0.9.0 origin/NASA && git push origin v0.9.0
    ```

3. *Desktop app* builds the installers, installs and tests each one, and puts them in a
   **draft** release with the notes from the changelog. Try one yourself, then publish the
   draft on the releases page.
4. Run *Publish to PyPI* with `testpypi`, and check the page it creates. Run it again with
   `pypi`.

Publish `stem-tutor` before `stem-tutor-half-life`, which depends on it. A version number can
be used only once on PyPI, even if the release is deleted.

## Signing the installers

Without a certificate, Windows and macOS warn people before the first start. Removing the
warnings needs an [Apple Developer](https://developer.apple.com/programs/) membership and a
Windows code signing certificate, both paid. Tauri reads them from secrets: see its guides for
[macOS](https://v2.tauri.app/distribute/sign/macos/) and
[Windows](https://v2.tauri.app/distribute/sign/windows/).
