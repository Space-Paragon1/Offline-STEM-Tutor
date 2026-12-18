"""Plain-language explanations of what went wrong when a student's program ran.

Deterministic and instant: a lookup from the exception and its message to the
usual cause in beginner code, phrased as a hint rather than a fix.
"""

from __future__ import annotations

import builtins
import difflib
import io
import keyword
import re
import tokenize

from stem_tutor.runner.sandbox import RunLimits, RunResult


def _at(line: int | None) -> str:
    return f" on line {line}" if line else ""


def _names_in(code: str) -> set[str]:
    names: set[str] = set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(code).readline):
            if tok.type == tokenize.NAME and not keyword.iskeyword(tok.string):
                names.add(tok.string)
    except (tokenize.TokenError, SyntaxError):
        pass
    return names


def _did_you_mean(name: str, code: str) -> str:
    candidates = (_names_in(code) | set(dir(builtins))) - {name}
    close = difflib.get_close_matches(name, sorted(candidates), n=1, cutoff=0.75)
    return f" Did you mean `{close[0]}`?" if close else ""


def explain(result: RunResult, code: str, limits: RunLimits | None = None) -> str | None:
    limits = limits or RunLimits()
    if result.status == "timeout":
        return (
            f"Your program was stopped after {limits.timeout_s:g} seconds. The usual cause is a "
            "loop that never ends: check that each `while` condition eventually becomes false. "
            "If it waits for `input()`, add the input in the box below the code."
        )
    if result.status == "output_limit":
        return (
            "Your program printed too much, so it was stopped. A `print` inside a loop that "
            "runs forever is the usual cause."
        )
    err = result.error
    if result.status != "error" or err is None:
        return None
    t, msg, line = err.type, err.message, err.line
    where = _at(line)

    if t == "PermissionError" and msg.startswith("The practice runner"):
        return f"{msg} That keeps practice code away from the rest of your computer."
    if t == "NameError":
        m = re.search(r"name '(\w+)' is not defined", msg)
        if m:
            name = m.group(1)
            return (
                f"Python doesn't know the name `{name}`{where}. Names are case-sensitive, and a "
                f"variable must be assigned before it's used.{_did_you_mean(name, code)}"
            )
    if t == "UnboundLocalError":
        return (
            f"A variable is used{where} before the function assigns it. Because the function "
            "assigns to it somewhere, Python treats it as local to the function. Pass the value "
            "in as a parameter, or return the new value instead."
        )
    if t == "TypeError":
        if (
            "can only concatenate str" in msg
            or ("'str' and 'int'" in msg)
            or ("'int' and 'str'" in msg)
        ):
            return (
                f"You're combining text and a number{where}. `input()` always gives text: use "
                "`int(...)` or `float(...)` to turn it into a number, or `str(...)` / an "
                'f-string like `f"{n} items"` to put a number into text.'
            )
        if "not subscriptable" in msg and "NoneType" in msg:
            return (
                f"Something{where} is `None`, so it can't be indexed. A function without a "
                "`return` gives `None`, and so do list methods like `.sort()` and `.append()`."
            )
        if "object is not callable" in msg:
            return (
                f"Something{where} is called with `( )` but isn't a function. Check for a "
                "variable that has the same name as a function, like `list = [1, 2]`."
            )
        if "required positional argument" in msg or "positional argument" in msg:
            return f"A function{where} was called with the wrong number of arguments. {msg}."
    if t == "AttributeError" and "'NoneType'" in msg:
        return (
            f"Something{where} is `None`. A function without a `return` gives `None`, and so do "
            "list methods like `.sort()` and `.append()`: they change the list in place."
        )
    if t == "AttributeError":
        return f"{msg}{where}. Check the spelling, or print `dir(obj)` to see what it has."
    if t == "ZeroDivisionError":
        return f"The program divided by zero{where}. Check the divisor before dividing."
    if t == "IndexError":
        return (
            f"An index{where} is past the end. A list with n items has indexes 0 to n − 1, so "
            "looping with `range(len(xs) + 1)` or using `xs[len(xs)]` goes one too far."
        )
    if t == "KeyError":
        return (
            f"The dictionary has no key {msg}{where}. Use `key in d` to check first, or "
            "`d.get(key, default)`."
        )
    if t == "ValueError" and "invalid literal for int()" in msg:
        return (
            f"`int()` can only convert text that looks like a whole number{where}: {msg}. "
            "Use `float()` for decimals, and `.strip()` to remove spaces."
        )
    if t == "RecursionError":
        return (
            "The function kept calling itself and never stopped. Check that it has a base case, "
            "and that every recursive call moves closer to it."
        )
    if t in ("IndentationError", "TabError"):
        return (
            f"The indentation{where} doesn't match the lines around it. Python groups lines by "
            "indentation: use 4 spaces for each level, and don't mix tabs and spaces."
        )
    if t == "SyntaxError":
        if "expected ':'" in msg:
            return (
                f"Python expected a colon{where}. Lines that start with `if`, `elif`, `else`, "
                "`for`, `while`, `def` and `class` end with `:`."
            )
        if "never closed" in msg or "unmatched" in msg or "unterminated" in msg:
            return f"A bracket or quote isn't closed{where}: {msg}. Check that they come in pairs."
        return (
            f"Python couldn't read line {line or '?'}: {msg}. Look for a missing bracket, quote "
            "or colon, or `=` where `==` was meant."
        )
    if t in ("ModuleNotFoundError", "ImportError"):
        return (
            f"{msg}. The tutor runs offline, so only Python's standard library and packages "
            "already installed on this computer are available."
        )
    if t == "EOFError":
        return (
            "Your program called `input()` but there was no input left. Type each value on its "
            "own line in the input box below the code."
        )
    if t == "MemoryError":
        return "Your program ran out of memory. A list that grows inside an endless loop is the usual cause."  # noqa: E501
    if t == "FileNotFoundError":
        return f"{msg}. Programs here run in their own empty folder, so other files aren't there."
    return None
