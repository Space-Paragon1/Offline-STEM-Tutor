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
   check them all with `python3 scripts/release_notes.py v0.9.1`.
2. Merge that, then tag it:

    ```bash
    git tag v0.9.1 origin/NASA && git push origin v0.9.1
    ```

3. *Desktop app* builds the installers, installs and tests each one, and puts them in a
   **draft** release with the notes from the changelog. Try one yourself, then publish the
   draft on the releases page. Installed apps offer the update from then on.
4. Run *Publish documentation*, so the download links on the home page lead to the new version.
5. Run *Publish to PyPI* with `testpypi`, and check the page it creates. Run it again with
   `pypi`.

Publish `stem-tutor` before `stem-tutor-half-life`, which depends on it. A version number can
be used only once on PyPI, even if the release is deleted.

## Updates for installed apps

The desktop app looks for a newer version when it starts, by reading `latest.json` from the
newest published release. It downloads one only when the student agrees, and installs it only
if it was signed with our key. This key is free and has nothing to do with the paid
certificates below.

### Once

1. On your own computer, make the key. Choose a password when it asks, because Tauri can't
   use a key without one:

    ```bash
    npx tauri signer generate -w ~/.tauri/stem-tutor.key
    ```

2. In the repository, open *Settings → Secrets and variables → Actions*. On the **Secrets**
   tab, add:

    | Name | Value |
    |---|---|
    | `TAURI_SIGNING_PRIVATE_KEY` | everything in `~/.tauri/stem-tutor.key` |
    | `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | the password |

3. On the **Variables** tab, add `UPDATER_PUBLIC_KEY` with everything in
   `~/.tauri/stem-tutor.key.pub`. This half isn't secret.
4. Keep a copy of the private key and its password somewhere safe, such as a password
   manager. Installed apps accept no other key, so if it is lost, everyone has to download
   the next version by hand. Never commit it or send it to anyone.

Without `UPDATER_PUBLIC_KEY`, releases still work, but their apps can't update themselves.
Version 0.9.0 has no updater either, so anyone who has it needs to install the next version
by hand.

Pull requests build the app with a throwaway key and check on each system that the
installed app replaces itself and starts again (`scripts/smoke_update.py`).

## Signing the installers

Without a certificate, Windows and macOS warn people before the first start. Removing the
warnings needs an [Apple Developer](https://developer.apple.com/programs/) membership and a
Windows code signing certificate, both paid. Tauri reads them from secrets: see its guides for
[macOS](https://v2.tauri.app/distribute/sign/macos/) and
[Windows](https://v2.tauri.app/distribute/sign/windows/).
