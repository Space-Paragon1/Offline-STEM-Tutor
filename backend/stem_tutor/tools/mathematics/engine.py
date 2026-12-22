"""The math itself: SymPy for the results, plus the steps a student would write.

Every function takes plain strings and returns ``(markdown, data)``. Results are
checked independently before they are shown: roots by substitution,
antiderivatives by differentiating, definite integrals numerically.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

import sympy as sp

from stem_tutor.tools.mathematics.parser import (
    MathError,
    parse,
    parse_equation,
    parse_variable,
)

Answer = tuple[str, dict[str, Any]]
MAX_STEPS = 12
_PREFERRED = "xyzt"


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------


def _tex(e: Any) -> str:
    return str(sp.latex(e, ln_notation=True, inv_trig_style="full"))


def _m(e: Any) -> str:
    return f"${_tex(e)}$"


def _text(e: Any) -> str:
    return str(e).replace("**", "^")


def _number(e: Any) -> float | None:
    """A float for the machine-readable result, or None if it isn't a real number."""
    try:
        value = complex(e.evalf(15))
    except (TypeError, ValueError):
        return None
    if abs(value.imag) > 1e-12 or not math.isfinite(value.real):
        return None
    return float(f"{value.real:.12g}")


def _display(tex: str) -> str:
    return f"$$\n{tex}\n$$"


def _group(e: Any) -> str:
    """Brackets around a sum, for use after an integral or limit sign."""
    return f"\\left({_tex(e)}\\right)" if e.is_Add else _tex(e)


def _thats(e: Any) -> str:
    text = _decimal(e)
    return text.replace(" = ", "That is exactly ").replace(" ≈ ", "That is about ") + "."


def _decimal(e: Any) -> str:
    """`` ≈ 1.4142`` when the exact form isn't already a whole number."""
    value = _number(e)
    if value is None or e.is_Integer:
        return ""
    short = f"{value:.6g}"
    exact = e.is_Rational and sp.Rational(short) == e
    return f" {'=' if exact else '≈'} {short}"


def _numbered(steps: list[str]) -> str:
    if len(steps) > MAX_STEPS:
        steps = [*steps[:MAX_STEPS], "…"]
    return "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1))


def _choose_variable(symbols: set[Any], name: str | None, *, real: bool = False) -> Any:
    if name:
        return parse_variable(name, real=real)
    if not symbols:
        return parse_variable("x", real=real)
    if len(symbols) == 1:
        return next(iter(symbols))
    by_name = {s.name: s for s in symbols}
    for letter in _PREFERRED:
        if letter in by_name:
            return by_name[letter]
    names = ", ".join(sorted(by_name))
    raise MathError(f"Which variable should I use: {names}?")


def _is_zero(e: Any) -> bool:
    """Symbolic check first, then numeric."""
    if e == 0:
        return True
    value = e.evalf(30)
    if value.is_number:
        return bool(abs(value) < 1e-9)
    return bool(sp.simplify(e) == 0)


# ---------------------------------------------------------------------------
# Solving
# ---------------------------------------------------------------------------


def solve(equation: str, variable: str | None = None) -> Answer:
    parts = [p for p in equation.replace("\n", ";").split(";") if p.strip()]
    if not parts:
        raise MathError("There's no equation to solve.")
    if len(parts) > 1:
        return _solve_system(parts)
    if "=" not in parts[0]:
        raise MathError("An equation needs an '=', e.g. x^2 - 5x + 6 = 0.")
    left, right = parse_equation(parts[0])
    x = _choose_variable(left.free_symbols | right.free_symbols, variable)
    expr = sp.expand(left - right)
    shown = sp.Eq(left, right, evaluate=False)
    intro = f"Solving {_m(shown)} for {_m(x)}."

    if x not in expr.free_symbols or sp.simplify(left - right) == 0:
        if sp.simplify(left - right) == 0:
            return (
                f"{intro}\n\nBoth sides are the same, so **every value of {_m(x)} works** "
                "(wherever both sides are defined).",
                {"variable": x.name, "solutions": "all"},
            )
        return (
            f"{intro}\n\nThe {_m(x)} terms cancel and leave ${_tex(expr)} = 0$, which is never "
            "true. **There is no solution.**",
            {"variable": x.name, "solutions": []},
        )

    steps: list[str] = []
    polynomial = (left - right).is_polynomial(x)
    degree = sp.degree(expr, x) if polynomial else None
    if degree == 1:
        roots = _linear(expr, x, steps)
    elif degree == 2:
        roots = _quadratic(expr, x, steps)
    else:
        periodic = None if polynomial else _periodic(left - right, x)
        if periodic is not None:
            text, data = periodic
            return f"{intro}\n\n{text}", data
        roots = _general(left - right, x, steps)
    return _present_roots(intro, left, right, x, roots, steps)


def _linear(expr: Any, x: Any, steps: list[str]) -> list[Any]:
    a, b = expr.coeff(x, 1), expr.coeff(x, 0)
    root = sp.simplify(-b / a)
    steps.append(
        f"Move the {_m(x)} terms to one side and the rest to the other: "
        f"${_tex(a * x)} = {_tex(-b)}$"
    )
    if a != 1:
        steps.append(f"Divide both sides by {_m(a)}: ${_tex(x)} = {_tex(root)}$")
    if a.free_symbols:
        steps.append(f"This needs ${_tex(a)} \\ne 0$.")
    return [root]


def _quadratic(expr: Any, x: Any, steps: list[str]) -> list[Any]:
    a, b, c = (expr.coeff(x, n) for n in (2, 1, 0))
    steps.append(f"Standard form: ${_tex(expr)} = 0$, so $a = {_tex(a)}$, $b = {_tex(b)}$, "
                 f"$c = {_tex(c)}$")  # fmt: skip
    disc = sp.simplify(b**2 - 4 * a * c)
    steps.append(f"Discriminant: $b^2 - 4ac = {_tex(disc)}$")
    if disc.is_number:
        if disc.is_positive:
            steps.append("It is positive, so there are two real solutions.")
        elif disc == 0:
            steps.append("It is zero, so there is one repeated solution.")
        else:
            steps.append("It is negative, so there are no real solutions, only two complex ones.")
    factored = sp.factor(expr)
    if factored.is_Mul and factored != expr and not factored.has(sp.I) and disc != 0:
        steps.append(f"Factor: ${_tex(factored)} = 0$. A product is zero when a factor is zero.")
    else:
        steps.append(
            r"Quadratic formula: $x = \dfrac{-b \pm \sqrt{b^2 - 4ac}}{2a}$".replace(
                "x =", f"{_tex(x)} ="
            )
        )
    root = sp.sqrt(disc)
    roots = [sp.simplify((-b - root) / (2 * a)), sp.simplify((-b + root) / (2 * a))]
    return roots[:1] if disc == 0 else roots


def _periodic(expr: Any, x: Any) -> Answer | None:
    """Trig equations have infinitely many solutions: give one period and the rule."""
    if not expr.has(sp.sin, sp.cos, sp.tan, sp.sec, sp.csc, sp.cot):
        return None
    if expr.free_symbols != {x}:
        return None
    u = sp.Symbol(x.name, real=True)
    f = expr.subs(x, u)
    period = sp.periodicity(f, u)
    if not period:
        return None
    found = sp.solveset(f, u, sp.Interval.Ropen(0, period))
    if found is sp.S.EmptySet:
        return (
            "**There is no real solution.**",
            {"variable": x.name, "solutions": []},
        )
    if not isinstance(found, sp.FiniteSet):
        return None
    roots = sorted((sp.simplify(r) for r in found), key=lambda r: float(r.evalf()))
    if not all(_is_zero(f.subs(u, r)) for r in roots):
        return None
    n = sp.Symbol("n")
    lines = "\n".join(f"- ${_tex(u)} = {_tex(r)} + {_tex(period * n)}$" for r in roots)
    listed = ", ".join(f"{_m(r)}{_decimal(r)}" for r in roots)
    return (
        f"The equation repeats every {_m(period)}, so it has infinitely many solutions:\n\n"
        f"{lines}\n\nwhere $n$ is any whole number.\n\n"
        f"1. Solutions with $0 \\le {_tex(u)} < {_tex(period)}$: {listed}\n"
        f"2. Add any multiple of the period {_m(period)} to each one.\n\n"
        "Check: substituting each solution makes both sides equal ✓",
        {
            "variable": x.name,
            "solutions": [_text(r) for r in roots],
            "values": [_number(r) for r in roots],
            "period": _text(period),
        },
    )


def _general(expr: Any, x: Any, steps: list[str]) -> list[Any]:
    numerator, denominator = sp.fraction(sp.together(expr))
    if denominator.has(x):
        steps.append(f"Put everything over one denominator: ${_tex(numerator / denominator)} = 0$")
        steps.append(f"The numerator must be zero: ${_tex(sp.expand(numerator))} = 0$")
    if numerator.is_polynomial(x):
        factored = sp.factor(numerator)
        if factored.is_Mul or factored.is_Pow:
            steps.append(f"Factor: ${_tex(factored)} = 0$. Set each factor to zero.")
    if not steps:
        steps += _inverse_step(expr, x)
    roots = _exact_roots(expr, x)
    # Cubics and quartics without nice roots come out as pages of nested radicals.
    readable = [
        r for r in roots or [] if sp.count_ops(r) <= 25 and not r.has(sp.CRootOf, sp.LambertW)
    ]
    if roots and len(readable) == len(roots):
        candidates = roots
    elif expr.free_symbols == {x}:
        candidates = _numeric_roots(expr, numerator, x)
        if candidates:
            steps.append("There's no simple exact form, so these solutions are found numerically.")
        elif roots is None:
            raise MathError("I couldn't find a real solution to that equation.")
    else:
        raise MathError("I couldn't solve that equation exactly.")
    if denominator.has(x) and numerator.is_polynomial(x):
        candidates = [r for r in candidates if not _is_zero(denominator.subs(x, r))]
        excluded = [r for r in sp.roots(sp.Poly(numerator, x)) if _is_zero(denominator.subs(x, r))]
        for r in excluded:
            steps.append(f"Reject ${_tex(x)} = {_tex(r)}$: it makes a denominator zero.")
    return candidates


def _exact_roots(expr: Any, x: Any) -> list[Any] | None:
    """Roots SymPy finds exactly; None when it has no method for the equation."""
    try:
        return [sp.simplify(r) for r in sp.solve(expr, x)]
    except NotImplementedError:
        pass
    if expr.is_polynomial(x):
        return None
    u = sp.Symbol(x.name, real=True)  # |x - 2| = 5 is only solvable for real x
    try:
        return [sp.simplify(r) for r in sp.solve(expr.subs(x, u), u)]
    except NotImplementedError:
        return None


def _inverse_step(expr: Any, x: Any) -> list[str]:
    if sum(node == x for node in sp.preorder_traversal(expr)) != 1:
        return []  # with x in several places there's no single operation to undo
    if any(p.exp.has(x) for p in expr.atoms(sp.Pow, sp.exp) if hasattr(p, "exp")):
        return ["Isolate the power, then take the logarithm of both sides."]
    if expr.has(sp.log):
        return ["Isolate the logarithm, then raise the base to the power of both sides."]
    if expr.has(sp.Abs):
        return ["Split into two cases: the inside of $|\\ldots|$ is positive or negative."]
    if any(p.exp.is_Rational and not p.exp.is_Integer for p in expr.atoms(sp.Pow) if p.has(x)):
        return ["Isolate the root and raise both sides to remove it. This can add false solutions."]
    return []


def _numeric_roots(expr: Any, numerator: Any, x: Any) -> list[Any]:
    if numerator.is_polynomial(x):
        if not numerator.has(x):
            return []
        found = sp.Poly(numerator, x).nroots(n=15, maxsteps=200)
        return [sp.re(r) if abs(sp.im(r)) < 1e-12 else r for r in found]
    roots: list[Any] = []
    for start in (0.5, 1, -1, 2, -2, 5, -5, 10, -10, 0.01):
        try:
            r = sp.nsolve(expr, x, start)
        except (ValueError, ZeroDivisionError, TypeError, OverflowError):
            continue
        if not r.is_real or not _is_true_root(expr, x, r):
            continue
        if all(abs(r - other) > 1e-8 for other in roots):
            roots.append(_exact_if_rational(expr, x, r))
    return roots


def _is_true_root(expr: Any, x: Any, r: Any) -> bool:
    """A tiny value isn't enough: e^x is tiny at -30 but never zero.

    Near a real root the next Newton step is tiny too; on a curve that only
    approaches zero it isn't.
    """
    value = expr.subs(x, r).evalf(30)
    slope = sp.diff(expr, x).subs(x, r).evalf(30)
    if not (value.is_number and slope.is_number):
        return False
    return bool(value == 0 or abs(value) < 1e-6 * abs(slope))


def _exact_if_rational(expr: Any, x: Any, r: Any) -> Any:
    guess = sp.nsimplify(r, rational=True, tolerance=1e-9)
    return guess if guess.q <= 1000 and expr.subs(x, guess) == 0 else r


def _present_roots(
    intro: str, left: Any, right: Any, x: Any, roots: list[Any], steps: list[str]
) -> Answer:
    good = [r for r in roots if _satisfies(left, right, x, r)]
    if not good:
        body = f"\n\n{_numbered(steps)}" if steps else ""
        return (
            f"{intro}\n\n**There is no solution.**{body}",
            {"variable": x.name, "solutions": []},
        )
    good.sort(key=lambda r: (r.is_real is False, str(r) if _number(r) is None else _number(r) or 0))
    real = [r for r in good if r.is_real is not False]
    approximate = any(r.has(sp.Float) for r in good)

    def show(r: Any) -> str:
        if r.has(sp.Float):
            return f"${_tex(x)} \\approx {_tex(r.evalf(6))}$"
        return f"${_tex(x)} = {_tex(r)}${_decimal(r)}"

    main = " or ".join(show(r) for r in (real or good))
    extra = ""
    if real and len(real) < len(good):
        rest = ", ".join(_m(r.evalf(6) if r.has(sp.Float) else r) for r in good if r not in real)
        extra = f"\n\nThere are also complex solutions: {rest}."
    if approximate and not (left - right).is_polynomial(x):
        extra += "\n\nI searched numerically, so there may be other solutions."
    if not real:
        main = f"No real solutions. Complex solutions: {main}"
    check = "Check: substituting each solution makes both sides equal ✓"
    return (
        "\n\n".join(
            part
            for part in (intro, f"**Answer:** {main}", _numbered(steps), extra.strip(), check)
            if part
        ),
        {
            "variable": x.name,
            "solutions": [_text(r) for r in good],
            "values": [_number(r) for r in good],
        },
    )


def _satisfies(left: Any, right: Any, x: Any, r: Any) -> bool:
    try:
        difference = left.subs(x, r) - right.subs(x, r)
    except (TypeError, ValueError, ZeroDivisionError):
        return False
    if difference.has(sp.zoo, sp.nan, sp.oo):
        return False
    if r.has(sp.Float):
        scale = 1 + abs(complex(left.subs(x, r).evalf()))
        return bool(abs(complex(difference.evalf())) < 1e-6 * scale)
    return _is_zero(difference)


def _solve_system(parts: list[str]) -> Answer:
    if len(parts) > 6:
        raise MathError("I can solve systems of up to 6 equations.")
    pairs = [parse_equation(p) for p in parts]
    equations = [sp.expand(a - b) for a, b in pairs]
    symbols = sorted(set().union(*(e.free_symbols for e in equations)), key=lambda s: s.name)
    if not symbols:
        raise MathError("These equations have no variables.")
    shown = "\n".join(f"- {_m(sp.Eq(a, b, evaluate=False))}" for a, b in pairs)
    try:
        found = sp.solve(equations, symbols, dict=True)
    except NotImplementedError:
        raise MathError("I couldn't solve that system exactly.") from None
    found = [
        s for s in found
        if all(_is_zero(e.subs(s)) for e in equations)
    ]  # fmt: skip
    if not found:
        return (
            f"Solving the system:\n\n{shown}\n\n**There is no solution** that satisfies every "
            "equation at once.",
            {"solutions": []},
        )
    lines = [
        ", ".join(f"${_tex(k)} = {_tex(v)}${_decimal(v)}" for k, v in s.items()) for s in found
    ]
    free = [s for s in symbols if any(s not in sol for sol in found)]
    head = f"**Answer:** {lines[0]}" if len(lines) == 1 else "**Answers:**\n\n" + "\n".join(
        f"- {line}" for line in lines
    )  # fmt: skip
    note = ""
    if free:
        names = ", ".join(_m(s) for s in free)
        note = f"\n\nThere are infinitely many solutions: {names} can be any value."
    steps = _elimination(equations, symbols) if not free and len(found) == 1 else []
    body = f"\n\n{_numbered(steps)}" if steps else ""
    return (
        f"Solving the system:\n\n{shown}\n\n{head}{body}{note}\n\n"
        "Check: the solution satisfies every equation ✓",
        {"solutions": [{str(k): _text(v) for k, v in s.items()} for s in found]},
    )


def _elimination(equations: list[Any], symbols: list[Any]) -> list[str]:
    """Substitution steps for two linear equations in two unknowns."""
    if len(equations) != 2 or len(symbols) != 2:
        return []
    if any(sp.Poly(e, *symbols).total_degree() != 1 for e in equations if e.is_polynomial()):
        return []
    x, y = symbols
    first, second = equations if equations[0].has(y) else equations[::-1]
    if not first.has(y) or not first.is_polynomial() or not second.is_polynomial():
        return []
    y_of_x = sp.expand(sp.solve(first, y)[0])
    steps = [f"Solve one equation for {_m(y)}: ${_tex(y)} = {_tex(y_of_x)}$"]
    substituted = sp.expand(second.subs(y, y_of_x))
    steps.append(f"Substitute it into the other: ${_tex(substituted)} = 0$")
    x_value = sp.solve(substituted, x)[0]
    steps.append(f"Solve for {_m(x)}: ${_tex(x)} = {_tex(x_value)}$")
    steps.append(f"Substitute back: ${_tex(y)} = {_tex(y_of_x.subs(x, x_value))}$")
    return steps


# ---------------------------------------------------------------------------
# Differentiation
# ---------------------------------------------------------------------------


def differentiate(
    expression: str, variable: str | None = None, order: int = 1, at: str | None = None
) -> Answer:
    f = parse(expression, real=True)
    x = _choose_variable(f.free_symbols, variable, real=True)
    steps: list[str] = []
    current = f
    for n in range(1, order + 1):
        if order > 1:
            steps.append(f"**Derivative {n}** of {_m(current)}:")
        _derivative_steps(current, x, steps)
        raw = sp.diff(current, x)
        current = _tidy(raw)
        if order > 1 or (current != raw and len(steps) > 1) or steps[0].startswith(_COMBINED):
            steps.append(f"Result: {_m(current)}")
    d = f"\\frac{{d}}{{d{_tex(x)}}}" if order == 1 else (
        f"\\frac{{d^{{{order}}}}}{{d{_tex(x)}^{{{order}}}}}"
    )  # fmt: skip
    text = _display(f"{d}\\left[{_tex(f)}\\right] = {_tex(current)}") + f"\n\n{_numbered(steps)}"
    data: dict[str, Any] = {"variable": x.name, "order": order, "derivative": _text(current)}
    if at is not None:
        point = parse(at, real=True)
        value = sp.simplify(current.subs(x, point))
        if value.has(sp.zoo, sp.nan, sp.oo):
            raise MathError(f"The derivative isn't defined at {x.name} = {at}.")
        text += (
            f"\n\nAt ${_tex(x)} = {_tex(point)}$ the derivative is "
            f"**{_m(value)}**{_decimal(value)}."
        )
        data |= {"at": _text(point), "value": _text(value), "approx": _number(value)}
    return text, data


_COMBINED = ("Product rule", "Quotient rule")


def _tidy(e: Any) -> Any:
    """The shortest of a few equivalent forms."""
    forms = [e, sp.expand(e), sp.factor(e), sp.simplify(e)]
    return min(forms, key=lambda f: (sp.count_ops(f), len(str(f))))


def _derivative_steps(f: Any, x: Any, steps: list[str], depth: int = 0) -> None:
    if depth > 6 or len(steps) > MAX_STEPS:
        return
    d = f"\\frac{{d}}{{d{_tex(x)}}}"

    def line(rule: str, detail: str = "") -> None:
        extra = f", {detail}" if detail else ""
        steps.append(f"{rule}{extra}: ${d}\\left[{_tex(f)}\\right] = {_tex(sp.diff(f, x))}$")

    if not f.has(x):
        if depth == 0:
            line("A constant doesn't change")
        return
    if f == x:
        if depth == 0:
            line("Power rule")
        return
    if f.is_Add:
        steps.append("Differentiate term by term (constants give 0)")
        for term in f.as_ordered_terms():
            if term.has(x) and term != x:
                _derivative_steps(term, x, steps, depth + 1)
        return
    if f.is_Mul:
        constant, rest = f.as_independent(x)
        numerator, denominator = sp.fraction(rest)
        if denominator.has(x) and numerator.has(x):
            line("Quotient rule $(u/v)' = (u'v - uv')/v^2$", _uv(numerator, denominator, x))
            _inner_steps((numerator, denominator), x, steps, depth)
            return
        factors = [a for a in rest.args if a.has(x)] if rest.is_Mul else [rest]
        if len(factors) > 1:
            u, v = factors[0], sp.Mul(*factors[1:])
            line("Product rule $(uv)' = u'v + uv'$", _uv(u, v, x))
            _inner_steps((u, v), x, steps, depth)
            return
        if constant != 1 and not (rest.is_Pow and rest.base == x) and rest != x:
            steps.append(f"Keep the constant factor {_m(constant)}")
            _derivative_steps(rest, x, steps, depth + 1)
            return
        line("Power rule")
        return
    if f.is_Pow or isinstance(f, sp.exp):
        base, exponent = f.as_base_exp()
        if not exponent.has(x):
            if base == x:
                line("Power rule")
            else:
                line("Chain rule with the power rule", _inner(base, x))
                _inner_steps((base,), x, steps, depth)
            return
        if not base.has(x):
            if exponent == x:
                line("Exponential rule")
            else:
                line("Chain rule with the exponential rule", _inner(exponent, x))
                _inner_steps((exponent,), x, steps, depth)
            return
        line("Write it as $e^{v \\ln u}$ and use the chain rule")
        return
    if f.args and f.args[0] == x:
        line("Standard derivative")
    elif f.args:
        line("Chain rule", _inner(f.args[0], x))
        _inner_steps((f.args[0],), x, steps, depth)
    else:
        line("Standard derivative")


def _uv(u: Any, v: Any, x: Any) -> str:
    return (
        f"$u = {_tex(u)}$, $u' = {_tex(sp.diff(u, x))}$, $v = {_tex(v)}$, "
        f"$v' = {_tex(sp.diff(v, x))}$"
    )


def _inner(u: Any, x: Any) -> str:
    return f"inner function $u = {_tex(u)}$, $u' = {_tex(sp.diff(u, x))}$"


def _inner_steps(parts: tuple[Any, ...], x: Any, steps: list[str], depth: int) -> None:
    """Explain parts that need a rule of their own; u' and v' are already shown."""
    for part in parts:
        simple = part.is_polynomial(x) or (part.args and part.args[0] == x)
        if not simple:
            _derivative_steps(part, x, steps, depth + 1)


# ---------------------------------------------------------------------------
# Integration
# ---------------------------------------------------------------------------

_RULES = {
    "ConstantRule": "Constant rule", "PowerRule": "Power rule",
    "ReciprocalRule": "$\\int \\frac{1}{u}\\,du = \\ln|u|$", "ExpRule": "Exponential rule",
    "SinRule": "Standard integral", "CosRule": "Standard integral",
    "Sec2Rule": "Standard integral", "ArctanRule": "Standard integral (arctan)",
    "ArcsinRule": "Standard integral (arcsin)", "RewriteRule": "Rewrite, then integrate",
}  # fmt: skip


def integrate(
    expression: str,
    variable: str | None = None,
    lower: str | None = None,
    upper: str | None = None,
) -> Answer:
    if (lower is None) != (upper is None):
        raise MathError("A definite integral needs both a lower and an upper limit.")
    f = parse(expression, real=True)
    x = _choose_variable(f.free_symbols, variable, real=True)
    antiderivative = sp.integrate(f, x)
    known = not antiderivative.has(sp.Integral)
    if known and not _verify_antiderivative(antiderivative, f, x):
        raise MathError("I found an antiderivative but couldn't verify it, so I won't show it.")
    if lower is not None and upper is not None:
        a, b = parse(lower, real=True), parse(upper, real=True)
        return _definite(f, x, a, b, antiderivative if known else None)
    if not known:
        raise MathError("I couldn't find an antiderivative in terms of standard functions.")
    shown = _with_abs(antiderivative, f)
    steps = _integral_steps(f, x)
    steps.append(f"Check: differentiating {_m(shown)} gives back {_m(f)} ✓")
    return (
        _display(f"\\int {_group(f)}\\,d{_tex(x)} = {_tex(shown)} + C")
        + f"\n\n{_numbered(steps)}{_special_note(shown)}",
        {"variable": x.name, "antiderivative": _text(shown)},
    )


def _special_note(e: Any) -> str:
    if e.has(sp.erf, sp.erfi, sp.Si, sp.Ci, sp.Ei, sp.li, sp.fresnels, sp.fresnelc, sp.uppergamma):
        return (
            "\n\nThis can't be written with elementary functions, so the answer uses a "
            "special function."
        )
    return ""


def _sample_points(count: int = 7) -> list[Any]:
    return [sp.Rational(2 * k + 1, 7) for k in range(count)]


def _verify_antiderivative(antiderivative: Any, f: Any, x: Any) -> bool:
    difference = sp.diff(antiderivative, x) - f
    if difference == 0 or sp.simplify(difference) == 0:
        return True
    others = {s: sp.Rational(5, 3) + i for i, s in enumerate(sorted(f.free_symbols - {x}, key=str))}
    checked = 0
    for p in _sample_points():
        try:
            value = complex(difference.subs(others).subs(x, p).evalf(30))
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(value.real) and math.isfinite(value.imag)):
            continue
        if abs(value) > 1e-8:
            return False
        checked += 1
    return checked >= 3


def _with_abs(antiderivative: Any, f: Any) -> Any:
    """Write ln|u| as textbooks do, where SymPy writes log(u)."""
    if f.has(sp.log):
        return antiderivative
    return antiderivative.replace(
        sp.log, lambda u: sp.log(u) if u.is_positive or u.is_number else sp.log(sp.Abs(u))
    )


def _integral_steps(f: Any, x: Any) -> list[str]:
    from sympy.integrals.manualintegrate import integral_steps

    expanded = sp.expand(f)
    terms = f.as_ordered_terms()
    steps: list[str] = []
    if len(terms) == 1 and expanded.is_Add and expanded.is_polynomial(x):
        steps.append(f"Expand: {_m(expanded)}")
        terms = expanded.as_ordered_terms()
    if len(terms) > 1:
        steps.append("Integrate term by term")
    for term in terms:
        constant, rest = term.as_independent(x)
        try:
            rule = integral_steps(rest if constant != 1 and rest != 1 else term, x)
        except Exception:  # steps are a bonus; the answer is verified separately
            rule = None
        result = sp.integrate(term, x)
        if result.has(sp.Integral):
            continue
        steps.append(
            f"{_describe_rule(rule)}: $\\int {_tex(term)}\\,d{_tex(x)} = "
            f"{_tex(_with_abs(result, f))}$"
        )
    return steps


def _describe_rule(rule: Any) -> str:
    # "Alternatives" lists several methods, the first being the simplest.
    while type(rule).__name__ == "AlternativeRule":
        rule = rule.alternatives[0]
    name = type(rule).__name__
    if name == "ConstantTimesRule":
        return _describe_rule(rule.substep)
    if name == "URule":
        return f"Substitution $u = {_tex(rule.u_func)}$"
    if name in ("PartsRule", "CyclicPartsRule"):
        first = rule.parts_rules[0] if name == "CyclicPartsRule" else rule
        return (
            f"Integration by parts, $u = {_tex(first.u)}$, "
            f"$dv = {_tex(first.dv)}\\,d{_tex(rule.variable)}$"
        )
    return _RULES.get(name, "Integrate")


def _definite(f: Any, x: Any, a: Any, b: Any, antiderivative: Any | None) -> Answer:
    integral = f"\\int_{{{_tex(a)}}}^{{{_tex(b)}}} {_group(f)}\\,d{_tex(x)}"
    value = sp.integrate(f, (x, a, b))
    data: dict[str, Any] = {"variable": x.name, "lower": _text(a), "upper": _text(b)}
    if value in (sp.oo, -sp.oo) or value.has(sp.zoo, sp.nan) or value.has(sp.AccumBounds):
        return (
            f"The integral ${integral}$ **diverges**: the area isn't finite, so it has no value.",
            {**data, "value": None, "diverges": True},
        )
    numeric = _quadrature(f, x, a, b)
    if value.has(sp.Integral):
        if numeric is None:
            raise MathError("I couldn't work out that integral.")
        return (
            _display(f"{integral} \\approx {numeric:.8g}")
            + "\n\nThere's no antiderivative in standard "
            "functions, so this value is computed numerically.",
            {**data, "value": None, "approx": numeric},
        )
    value = _tidy(value)
    approx = _number(value)
    if (
        numeric is not None
        and approx is not None
        and abs(numeric - approx) > 1e-4 * (1 + abs(approx))
    ):
        raise MathError("My exact and numeric results disagree, so I won't give an answer.")
    data |= {"value": _text(value), "approx": approx}
    steps = []
    if antiderivative is not None:
        F = _with_abs(antiderivative, f)
        steps.append(f"Antiderivative: $F({_tex(x)}) = {_tex(F)}$")
        if a.is_finite and b.is_finite:
            ends = [sp.simplify(F.subs(x, p)) for p in (b, a)]
            if not any(e.has(sp.zoo, sp.nan, sp.oo) for e in ends):
                steps.append(
                    f"Evaluate at the limits: $F({_tex(b)}) - F({_tex(a)}) = "
                    f"\\left({_tex(ends[0])}\\right) - \\left({_tex(ends[1])}\\right)$"
                )
        else:
            steps.append("Take the limit of $F$ as the bound goes to infinity.")
    if numeric is not None:
        steps.append(f"Check: numerical integration gives {numeric:.6g} ✓")
    return (
        _display(f"{integral} = {_tex(value)}")
        + "\n\n"
        + (f"{_thats(value)}\n\n" if _decimal(value) else "")
        + _numbered(steps),
        data,
    )


def _quadrature(f: Any, x: Any, a: Any, b: Any) -> float | None:
    """A numerical value to compare with, or None when it can't be trusted."""
    if f.free_symbols - {x} or a.free_symbols or b.free_symbols:
        return None
    try:
        func: Callable[[Any], Any] = sp.lambdify(x, f, "mpmath")
        from mpmath import inf, mp, quad

        def bound(p: Any) -> Any:
            return inf if p is sp.oo else -inf if p is -sp.oo else mp.mpf(str(p.evalf(20)))

        value, error = quad(func, [bound(a), bound(b)], error=True)
        if error > 1e-6 * (1 + abs(value)):
            return None
        return float(value)
    except Exception:  # singularities, complex values…
        return None


# ---------------------------------------------------------------------------
# Limits
# ---------------------------------------------------------------------------

_SIDES = {"both": "+-", "left": "-", "right": "+"}


def limit(expression: str, to: str, variable: str | None = None, side: str = "both") -> Answer:
    f = parse(expression, real=True)
    x = _choose_variable(f.free_symbols, variable, real=True)
    point = parse(to, real=True)
    infinite = point in (sp.oo, -sp.oo)
    mark = {"left": "^-", "right": "^+"}.get(side, "")
    lim = f"\\lim_{{{_tex(x)} \\to {_tex(point)}{mark}}} {_group(f)}"
    data: dict[str, Any] = {"variable": x.name, "to": _text(point), "side": side}

    if side == "both" and not infinite:
        left, right = (sp.limit(f, x, point, d) for d in "-+")
        if left != right and sp.simplify(left - right) != 0:
            return (
                f"${lim}$ **does not exist**, because the two sides disagree:\n\n"
                f"- from the left: {_m(left)}\n- from the right: {_m(right)}",
                {**data, "value": None, "left": _text(left), "right": _text(right)},
            )
        value = right
    else:
        value = sp.limit(f, x, point, "+" if infinite else _SIDES[side])
    if value.has(sp.Limit, sp.nan, sp.zoo):
        raise MathError("I couldn't work out that limit.")
    if value.has(sp.AccumBounds):
        return (
            f"${lim}$ **does not exist**: the function keeps oscillating.",
            {**data, "value": None},
        )

    value = sp.simplify(value)
    steps = _limit_steps(f, x, point, infinite)
    data |= {"value": _text(value), "approx": _number(value)}
    return (
        _display(f"{lim} = {_tex(value)}")
        + (f"\n\n{_thats(value)}" if _decimal(value) else "")
        + (f"\n\n{_numbered(steps)}" if steps else ""),
        data,
    )  # fmt: skip


def _limit_steps(f: Any, x: Any, point: Any, infinite: bool) -> list[str]:
    if not infinite:
        direct = f.subs(x, point)
        if direct.is_finite and not direct.has(sp.nan, sp.zoo):
            return [f"The function is continuous there, so substitute: {_m(direct)}"]
    steps: list[str] = []
    top, bottom = sp.fraction(sp.together(f))
    for _ in range(3):
        a, b = sp.limit(top, x, point), sp.limit(bottom, x, point)
        if a == 0 and b == 0:
            form = "0/0"
        elif a in (sp.oo, -sp.oo) and b in (sp.oo, -sp.oo):
            form = r"\infty/\infty"
        else:
            break
        dtop, dbottom = sp.simplify(sp.diff(top, x)), sp.simplify(sp.diff(bottom, x))
        steps.append(
            f"Substituting gives the indeterminate form ${form}$. By L'Hôpital's rule, "
            f"differentiate top and bottom: $\\dfrac{{{_tex(dtop)}}}{{{_tex(dbottom)}}}$"
        )
        top, bottom = sp.fraction(sp.simplify(dtop / dbottom))
    if steps:
        steps.append(f"Take the limit of {_m(top / bottom)}")
    return steps


# ---------------------------------------------------------------------------
# Simplifying
# ---------------------------------------------------------------------------


def simplify(expression: str, operation: str = "simplify") -> Answer:
    e = parse(expression)
    if e.is_number:
        # The parser already does exact arithmetic, so e is the evaluated number.
        value = sp.nsimplify(sp.simplify(e)) if e.is_Rational else sp.simplify(e)
        if operation == "factor" and value.is_Integer and abs(value) > 1:
            if abs(value) > 10**18:
                raise MathError("That number is too large to factor here.")
            factors = sp.factorint(value)
            shown = " \\times ".join(
                f"{p}^{{{k}}}" if k > 1 else str(p) for p, k in factors.items()
            )
            return f"${_tex(value)} = {shown}$", {
                "factors": {str(p): k for p, k in factors.items()}
            }
        return (
            f"**{_m(value)}**{_decimal(value)}",
            {"result": _text(value), "approx": _number(value)},
        )
    operations: dict[str, Callable[[Any], Any]] = {
        "simplify": lambda v: _tidy(sp.simplify(v)),
        "factor": sp.factor,
        "expand": sp.expand,
    }
    result = operations[operation](e)
    verb = {"simplify": "Simplified", "factor": "Factored", "expand": "Expanded"}[operation]
    lines = [f"{verb}:", _display(f"{_tex(e)} = {_tex(result)}")]
    if result == e:
        lines = [f"{_m(e)} is already as simple as it gets."]
    if operation == "factor" and not (result.is_Mul or result.is_Pow):
        lines = [f"{_m(e)} can't be factored further using whole numbers and fractions."]
    lost = _lost_restrictions(e, result)
    if lost:
        lines.append(f"This holds for {' and '.join(lost)}, where the original is defined.")
    return "\n\n".join(lines), {"operation": operation, "result": _text(result)}


def _lost_restrictions(before: Any, after: Any) -> list[str]:
    """Values excluded by the original denominators but not by the simplified form."""
    if len(before.free_symbols) != 1:
        return []
    x = next(iter(before.free_symbols))
    denominator, remaining = sp.S.One, sp.fraction(sp.together(after))[1]
    for power in before.atoms(sp.Pow):
        if power.exp.is_negative:
            denominator *= power.base
    if not denominator.is_polynomial(x) or not denominator.has(x):
        return []
    excluded = [r for r in sp.roots(sp.Poly(denominator, x)) if r.is_real]
    lost = [r for r in excluded if not _is_zero(remaining.subs(x, r))]
    return [f"${_tex(x)} \\ne {_tex(r)}$" for r in sorted(lost, key=float)]


OPERATIONS: dict[str, Callable[..., Answer]] = {
    "solve": solve,
    "differentiate": differentiate,
    "integrate": integrate,
    "limit": limit,
    "simplify": simplify,
}
