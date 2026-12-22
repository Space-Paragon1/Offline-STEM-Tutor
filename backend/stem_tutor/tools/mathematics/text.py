"""Finding the math inside a question, without importing SymPy."""

from __future__ import annotations

import re

FUNCTION_NAMES = frozenset(
    {
        *("sin", "cos", "tan", "sec", "csc", "cot", "asin", "acos", "atan"),
        *("arcsin", "arccos", "arctan", "sinh", "cosh", "tanh"),
        *("ln", "log", "exp", "sqrt", "cbrt", "abs"),
    }
)
GREEK = frozenset(["alpha", "beta", "gamma", "theta", "lambda", "phi", "omega"])
_WORDS = FUNCTION_NAMES | GREEK | {"pi", "infinity", "inf", "oo"}

_SUPERSCRIPT = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
_SUPERSCRIPT_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺]+")
_REPLACEMENTS = {
    "−": "-", "–": "-", "×": "*", "·": "*", "⋅": "*", "÷": "/", "π": " pi ", "∞": " infinity ",
    "√": " sqrt ", "θ": " theta ", "α": " alpha ", "β": " beta ", "λ": " lambda ",
}  # fmt: skip
_SPOKEN = [
    (re.compile(r"\s+squared\b", re.I), "^2"),
    (re.compile(r"\s+cubed\b", re.I), "^3"),
    (re.compile(r"\s+to\s+the\s+power\s+(?:of\s+)?", re.I), "^"),
    (re.compile(r"\bthe\s+(?=square|cube|natural)", re.I), ""),
    (re.compile(r"\bsquare\s+root\s+of\b", re.I), "sqrt"),
    (re.compile(r"\bcube\s+root\s+of\b", re.I), "cbrt"),
    (re.compile(r"\bnatural\s+log(?:arithm)?\s+of\b", re.I), "ln"),
    (re.compile(r"\s+plus\s+", re.I), " + "),
    (re.compile(r"\s+minus\s+", re.I), " - "),
    (re.compile(r"\s+times\s+", re.I), " * "),
    (re.compile(r"\s+divided\s+by\s+", re.I), " / "),
    (re.compile(r"\s+equals\s+", re.I), " = "),
]


def normalize(text: str) -> str:
    """Replace Unicode math characters with plain ASCII notation."""
    text = _SUPERSCRIPT_RE.sub(lambda m: f"^({m.group().translate(_SUPERSCRIPT)})", text)
    for old, new in _REPLACEMENTS.items():
        text = text.replace(old, new)
    text = re.sub(r"(\d+(?:\.\d+)?)\s*(?:°|degrees?\b)", r"(\1*pi/180)", text)
    # 1,000 → 1000
    return re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)


def spoken_to_symbols(question: str) -> str:
    """``x squared plus 3`` → ``x^2 + 3``."""
    text = normalize(question)
    for pattern, replacement in _SPOKEN:
        text = pattern.sub(replacement, text)
    return text


_PIECE_RE = re.compile(r"[A-Za-z]+|\d+(?:\.\d+)?|\.\d+|\*\*|[-+*/^()\[\]|!=]|\s+|.", re.DOTALL)


def _is_math_word(word: str) -> bool:
    """Is this run of letters math (``x``, ``sin``, ``xsin``), or English?"""
    if len(word) == 1 or word in _WORDS:
        return True
    # A function name glued to a variable: xsin(x), sinx. Two plain letters: xy.
    rest = word
    for name in sorted(_WORDS, key=len, reverse=True):
        if name in rest and len(name) > 1:
            rest = rest.replace(name, "", 1)
            return len(rest) <= 1
    return word in _PRODUCTS


# Two letters are usually English ("is", "of"); these are the products students write.
_PRODUCTS = frozenset({"xy", "yz", "xz", "ab", "ac", "bc", "bx", "cx", "ax", "xe", "mx", "kx"})


def math_runs(text: str) -> list[str]:
    """Every stretch of the text that reads as math, in order."""
    runs: list[str] = []
    current: list[str] = []

    def flush() -> None:
        run = "".join(current).strip()
        current.clear()
        if run:
            runs.append(run)

    pieces = _PIECE_RE.findall(text)
    for i, piece in enumerate(pieces):
        if piece.isalpha() and piece.isascii():
            if piece in ("a", "A", "I") and _is_article(pieces, i):
                flush()
            elif _is_math_word(piece):
                current.append(piece)
            else:
                flush()
        elif piece.isspace() or re.fullmatch(r"\d+(?:\.\d+)?|\.\d+|\*\*|[-+*/^()\[\]|!=]", piece):
            current.append(piece)
        else:
            flush()
    flush()
    cleaned = [_trim(r) for r in runs]
    return [r for r in cleaned if re.search(r"[A-Za-z0-9]", r)]


def _is_article(pieces: list[str], i: int) -> bool:
    """``a`` followed by a space and an English word."""
    if i + 2 >= len(pieces) or not pieces[i + 1].isspace():
        return i > 0 and pieces[i - 1].isspace() and i + 1 >= len(pieces)
    following = pieces[i + 2]
    return following.isalpha() and not _is_math_word(following)


def _trim(run: str) -> str:
    """Drop punctuation left over from the sentence: a trailing ``!``, ``=`` or operator."""
    run = run.strip()
    run = re.sub(r"^[\s*/^)\]!=]+", "", run)
    run = re.sub(r"[\s+*/^(\[=-]+$", "", run)
    # "(x + 1" from "(solve x + 1)": an unmatched bracket at either end
    if run.count("(") < run.count(")") and run.endswith(")"):
        run = run[:-1].rstrip()
    if run.count("(") > run.count(")") and run.startswith("("):
        run = run[1:].lstrip()
    return run


def _weight(run: str) -> int:
    return len(run.replace(" ", ""))


def find_expression(text: str) -> str | None:
    """The longest expression without ``=``; ``f(x) = …`` and ``y = …`` give the right side."""
    candidates = []
    for run in math_runs(text):
        run = re.sub(r"^(?:[a-zA-Z]\s*(?:\([a-z]\))?|)\s*=\s*", "", run)
        candidates += [p.strip() for p in run.split("=") if p.strip()]
    return max(candidates, key=_weight, default=None)


def find_equations(text: str) -> list[str]:
    return [
        r for r in math_runs(text) if r.count("=") == 1 and all(p.strip() for p in r.split("="))
    ]
