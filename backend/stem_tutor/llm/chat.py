"""Turning a prompt into the chat message instruction-tuned models expect.

These models were trained on conversations marked up with their own template, such as
``<|im_start|>user``. Given bare text they continue it instead of answering: a small one
will happily write more instructions. The template itself is stored with the model, so
llama.cpp and Ollama apply it; this only prepares the message.
"""

from __future__ import annotations

import re

_CUE_RE = re.compile(r"\s*\n(?:Tutor|JSON):\s*$")


def to_messages(prompt: str) -> list[dict[str, str]]:
    """The whole prompt as one user message.

    There is no separate system message on purpose. Some templates silently drop it
    (Phi-3) and others reject it (Gemma), which would lose the tutor's rules. The closing
    cue ("Tutor:") goes, since the template already marks whose turn it is.
    """
    return [{"role": "user", "content": _CUE_RE.sub("", prompt)}]
