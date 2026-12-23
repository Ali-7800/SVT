"""Writes units as text for axis labels."""

from collections import Counter
from svt.data.units import Unit, MiscUnit

_PREFIXES = dict(zip(map(int, Unit.Prefix.SI_powers()), Unit.Prefix.SI_prefixes()))


def _attach_prefix(numerator, denominator, power):
    """Give the power of ten of a unit to one of its symbols.

    The data module keeps one prefix for the whole unit, so mm^2 is stored as
    micro and m^2. Written side by side they would read as µm^2, which is
    another unit, so the prefix has to be divided by the power of its symbol.

    Returns the prefixes by symbol, and the power of ten that is left over.
    """
    if "g" in numerator or "g" in denominator:
        # The SI unit of mass is kg, so prefer it, as in J/(kg K)
        rest = power - 3 * (numerator.get("g", 0) - denominator.get("g", 0))
        if rest == 0:
            return {"g": "k"}, 0
    if power == 0:
        return {}, 0
    signed = [*numerator.items(), *((s, -n) for s, n in denominator.items())]
    for symbol, exponent in signed:
        if power % exponent == 0 and power // exponent in _PREFIXES:
            return {symbol: _PREFIXES[power // exponent]}, 0
    return {}, power


def unit_label(unit, superscript="<sup>{0}</sup>".format):
    """Return a unit as text, such as kg·m<sup>2</sup>/s<sup>2</sup>.

    Parameters
    ----------
    unit : Unit or MiscUnit
    superscript : callable, optional
        Formats an exponent. [default=HTML, which plotly understands]
    """
    if isinstance(unit, MiscUnit):
        symbol, power = unit.symbol, 0
    else:
        symbol, power = unit.alternate_symbol, unit.alternate_prefix.power
    numerator = Counter(symbol.numerator)
    denominator = Counter(symbol.denominator)
    prefixes, power = _attach_prefix(numerator, denominator, power)

    def product(counts):
        return "·".join(
            prefixes.get(name, "") + name + (superscript(n) if n > 1 else "")
            for name, n in counts.items()
        )

    text = product(numerator)
    if denominator:
        below = product(denominator)
        text = (text or "1") + "/" + (f"({below})" if len(denominator) > 1 else below)
    if power:
        text = ("10" + superscript(power) + " " + text).strip()
    return text


def axis_label(name, unit, superscript="<sup>{0}</sup>".format):
    """Return the label of an axis, such as "Stress (MPa)"."""
    text = unit_label(unit, superscript)
    return f"{name} ({text})" if text else str(name)
