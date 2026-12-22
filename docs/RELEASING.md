# Releasing to PyPI

`.github/workflows/publish.yml` tests, builds and uploads a package. It uses PyPI's
[trusted publishing](https://docs.pypi.org/trusted-publishers/), so there is no API token
to store or leak.

## Once

1. **Choose a licence.** The repository has no `LICENSE` file, and without one nobody may
   legally reuse the code. Add the file, then a `license` line in `backend/pyproject.toml`.
   The example plugin already declares MIT.
2. Create accounts on [PyPI](https://pypi.org) and [TestPyPI](https://test.pypi.org).
3. On each site, open *Your account → Publishing* and add a pending publisher for
   `stem-tutor`, then another for `stem-tutor-half-life`:

   | Field | Value |
   |---|---|
   | Owner | `Space-Paragon1` |
   | Repository | `Offline-STEM-Tutor` |
   | Workflow | `publish.yml` |
   | Environment | `pypi` (or `testpypi` on TestPyPI) |

4. In the repository's *Settings → Environments*, create `pypi` and `testpypi`. Adding
   yourself as a required reviewer on `pypi` means nothing is published by accident.

The workflow appears in the Actions tab once it is on the default branch.

## Every release

1. Update the version in `backend/pyproject.toml` and `package.json`, and `CHANGELOG.md`.
2. Run *Publish to PyPI* with `testpypi`, and check the page it creates.
3. Run it again with `pypi`.

Publish `stem-tutor` before `stem-tutor-half-life`, which depends on it. A version number can
be used only once, even if the release is deleted.
