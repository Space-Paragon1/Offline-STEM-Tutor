# Quick start

For answers beyond the exact tools, plan for a 0.5 to 2.4 GB model download, and 2 to 8 GB
of memory depending on the model.

## Desktop app

Download the installer for your computer from the
[releases page](https://github.com/Space-Paragon1/Offline-STEM-Tutor/releases). It needs
nothing else. Installers start with version 0.9.0.

| Computer | File |
|---|---|
| Windows 10 or 11 | `…-setup.exe` |
| Mac with Apple Silicon (M1 or later) | `….dmg` |
| Debian 12, Ubuntu 22.04 or later | `….deb` |

The installers aren't signed yet, so your computer warns you the first time:

- **Windows:** choose **More info**, then **Run anyway**.
- **Mac:** open the app once and close the warning. Then go to **System Settings → Privacy &
  Security** and choose **Open Anyway**.

To be sure that a download is the published one, compare its SHA-256 checksum with
`SHA256SUMS.txt` on the releases page. On an Intel Mac, install with Python and use Ollama.

### Updates

From version 0.9.1, the app looks for a new version when it starts and shows a button if
there is one. Nothing is downloaded or installed until you agree, and your chats, progress
and models stay as they are. This asks GitHub for the newest version number and sends nothing
about you. To stop it, open **Updates** and clear **Look for updates when the app starts**.

## Install with Python

You need [Python](https://www.python.org/downloads/) 3.10 or newer.

!!! note
    The packaged app described here starts with version 0.9.0. For older versions, or to
    work on the code, use the steps in the
    [README](https://github.com/Space-Paragon1/Offline-STEM-Tutor#run-it-from-source).

```bash
python3 -m venv tutor
source tutor/bin/activate        # Windows: tutor\Scripts\activate
pip install "stem-tutor[llm,structures]" --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu
stem-tutor serve
```

Open <http://127.0.0.1:8123>. The app offers to download a model that suits your computer.
You can close that and still use the exact tools without a model.

Your documents, chats and models are kept in `.stem-tutor` in your home folder.

## Or use Ollama

If you already have [Ollama](https://ollama.com), the tutor can use its models:

```bash
pip install "stem-tutor[structures]"
ollama pull phi3:mini
STEM_TUTOR_LLM_PROVIDER=ollama stem-tutor serve
```

## Better search

By default, search matches words. This adds search by meaning, so "How does blood keep its
acidity steady?" finds a note about buffers. It downloads PyTorch, which is large:

```bash
pip install "stem-tutor[vector]"
stem-tutor ingest
```

## If something goes wrong

- **"llama-cpp-python isn't installed", or its installation fails:** there may be no
  ready-made build for your computer. Ollama avoids the problem.
- **Answers are slow:** choose a smaller model under **Models**. See the
  [benchmarks](BENCHMARKS.md).
- **Port 8123 is in use:** run `stem-tutor serve --port 8200` and open that port instead.
