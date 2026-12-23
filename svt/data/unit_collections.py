import numpy as np
from svt.data.units import (
    Unit,
    MiscUnit,
)


def _defined_units(collection_class, only_by_name=()):
    """
    Returns the units that a class defines as static methods: first those used for
    their dimension, then all of them by name. When units share a dimension, such as
    Hz and Bq, the one defined first is used for it. Units in only_by_name are never
    used for their dimension.
    """
    named = {
        name: method.__func__()
        for name, method in vars(collection_class).items()
        if isinstance(method, staticmethod)
    }
    by_dimension = []
    for name, unit in named.items():
        if name in only_by_name:
            continue
        dimension = Unit.Collection._dimension_of(unit)
        if len(dimension) > 0 and all(
            Unit.Collection._dimension_of(other) != dimension for other in by_dimension
        ):
            by_dimension.append(unit)
    return by_dimension, named


class SI(Unit.Collection):
    """
    This is a class for storing and defining SI units
    """

    def __init__(self) -> None:
        # m^2/s^2 is more often a speed squared than a dose, and cd/m^2 is a luminance
        by_dimension, named = _defined_units(SI, only_by_name=("Gy", "Sv", "lx"))
        Unit.Collection.__init__(self, *by_dimension, **named)

    @staticmethod
    def m(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["m"]),
            dimension=Unit.Dimension(["length"]),
            prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def s(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["s"]),
            dimension=Unit.Dimension(["time"]),
            prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def Hz(prefix=""):
        return Unit(
            symbol=Unit.Symbol([], ["s"]),
            dimension=Unit.Dimension([], ["time"]),
            prefix=Unit.Prefix(prefix),
            alternate_symbol=Unit.Symbol(["Hz"]),
        )

    @staticmethod
    def Kg(prefix="k"):
        return Unit(
            symbol=Unit.Symbol(["g"]),
            dimension=Unit.Dimension(["mass"]),
            prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def K(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["K"]),
            dimension=Unit.Dimension(["temperature"]),
            prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def A(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["A"]),
            dimension=Unit.Dimension(["current"]),
            prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def mol(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["mol"]),
            dimension=Unit.Dimension(["amount"]),
            prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def cd(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["cd"]),
            dimension=Unit.Dimension(["luminousity"]),
            prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def C(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["A", "s"]),
            dimension=Unit.Dimension(["current", "time"]),
            prefix=Unit.Prefix(prefix),
            alternate_symbol=Unit.Symbol(["C"]),
        )

    @staticmethod
    def V(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["g", "m", "m"], ["s", "s", "s", "A"]),
            dimension=Unit.Dimension(
                ["mass", "length", "length"], 3 * ["time"] + ["current"]
            ),
            prefix=Unit.Prefix(prefix) * Unit.Prefix("k"),
            alternate_symbol=Unit.Symbol(["V"]),
            alternate_prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def N(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["m", "g"], 2 * ["s"]),
            dimension=Unit.Dimension(["length", "mass"], 2 * ["time"]),
            prefix=Unit.Prefix(prefix) * Unit.Prefix("k"),
            alternate_symbol=Unit.Symbol(["N"]),
            alternate_prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def J(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["m", "m", "g"], 2 * ["s"]),
            dimension=Unit.Dimension(["length", "length", "mass"], 2 * ["time"]),
            prefix=Unit.Prefix(prefix) * Unit.Prefix("k"),
            alternate_symbol=Unit.Symbol(["J"]),
            alternate_prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def W(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["m", "m", "g"], 3 * ["s"]),
            dimension=Unit.Dimension(["length", "length", "mass"], 3 * ["time"]),
            prefix=Unit.Prefix(prefix) * Unit.Prefix("k"),
            alternate_symbol=Unit.Symbol(["W"]),
            alternate_prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def Pa(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["m", "g"], 2 * ["s", "m"]),
            dimension=Unit.Dimension(["length", "mass"], 2 * ["time", "length"]),
            prefix=Unit.Prefix(prefix) * Unit.Prefix("k"),
            alternate_symbol=Unit.Symbol(["Pa"]),
            alternate_prefix=Unit.Prefix(prefix) * Unit.Prefix(""),
        )

    @staticmethod
    def ohm(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["g", "m", "m"], ["s", "s", "s", "A", "A"]),
            dimension=Unit.Dimension(
                ["mass", "length", "length"],
                ["time", "time", "time", "current", "current"],
            ),
            prefix=Unit.Prefix(prefix) * Unit.Prefix("k"),
            alternate_symbol=Unit.Symbol(["Ω"]),
            alternate_prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def S(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["s", "s", "s", "A", "A"], ["g", "m", "m"]),
            dimension=Unit.Dimension(
                ["time", "time", "time", "current", "current"],
                ["mass", "length", "length"],
            ),
            prefix=Unit.Prefix(prefix) / Unit.Prefix("k"),
            alternate_symbol=Unit.Symbol(["S"]),
            alternate_prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def F(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["s", "s", "s", "s", "A", "A"], ["g", "m", "m"]),
            dimension=Unit.Dimension(
                ["time", "time", "time", "time", "current", "current"],
                ["mass", "length", "length"],
            ),
            prefix=Unit.Prefix(prefix) / Unit.Prefix("k"),
            alternate_symbol=Unit.Symbol(["F"]),
            alternate_prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def Wb(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["g", "m", "m"], ["s", "s", "A"]),
            dimension=Unit.Dimension(
                ["mass", "length", "length"], ["time", "time", "current"]
            ),
            prefix=Unit.Prefix(prefix) * Unit.Prefix("k"),
            alternate_symbol=Unit.Symbol(["Wb"]),
            alternate_prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def T(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["g"], ["s", "s", "A"]),
            dimension=Unit.Dimension(["mass"], ["time", "time", "current"]),
            prefix=Unit.Prefix(prefix) * Unit.Prefix("k"),
            alternate_symbol=Unit.Symbol(["T"]),
            alternate_prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def H(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["g", "m", "m"], ["s", "s", "A", "A"]),
            dimension=Unit.Dimension(
                ["mass", "length", "length"], ["time", "time", "current", "current"]
            ),
            prefix=Unit.Prefix(prefix) * Unit.Prefix("k"),
            alternate_symbol=Unit.Symbol(["H"]),
            alternate_prefix=Unit.Prefix(prefix),
        )

    @staticmethod
    def lx(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["cd"], ["m", "m"]),
            dimension=Unit.Dimension(["luminousity"], ["length", "length"]),
            prefix=Unit.Prefix(prefix),
            alternate_symbol=Unit.Symbol(["lx"]),
        )

    @staticmethod
    def lm(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["cd"], []),
            dimension=Unit.Dimension(["luminousity"], []),
            prefix=Unit.Prefix(prefix),
            alternate_symbol=Unit.Symbol(["lm"]),
        )

    @staticmethod
    def Bq(prefix=""):
        return Unit(
            symbol=Unit.Symbol([], ["s"]),
            dimension=Unit.Dimension([], ["time"]),
            prefix=Unit.Prefix(prefix),
            alternate_symbol=Unit.Symbol(["Bq"]),
        )

    @staticmethod
    def Gy(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["m", "m"], ["s", "s"]),
            dimension=Unit.Dimension(["length", "length"], ["time", "time"]),
            prefix=Unit.Prefix(prefix),
            alternate_symbol=Unit.Symbol(["Gy"]),
        )

    @staticmethod
    def Sv(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["m", "m"], ["s", "s"]),
            dimension=Unit.Dimension(["length", "length"], ["time", "time"]),
            prefix=Unit.Prefix(prefix),
            alternate_symbol=Unit.Symbol(["Sv"]),
        )

    @staticmethod
    def kat(prefix=""):
        return Unit(
            symbol=Unit.Symbol(["mol"], ["s"]),
            dimension=Unit.Dimension(["amount"], ["time"]),
            prefix=Unit.Prefix(prefix),
            alternate_symbol=Unit.Symbol(["kat"]),
        )

    @staticmethod
    def rad(prefix=""):
        return Unit(
            symbol=Unit.Symbol([], []),
            dimension=Unit.Dimension([], []),
            prefix=Unit.Prefix(prefix),
            alternate_symbol=Unit.Symbol(["rad"]),
        )

    @staticmethod
    def sr(prefix=""):
        return Unit(
            symbol=Unit.Symbol([], []),
            dimension=Unit.Dimension([], []),
            prefix=Unit.Prefix(prefix),
            alternate_symbol=Unit.Symbol(["sr"]),
        )

    @staticmethod
    def dimensionless():
        """The unit of plain numbers, such as ratios"""
        return Unit(
            symbol=Unit.Symbol([]),
            dimension=Unit.Dimension([]),
            prefix=Unit.Prefix(""),
        )


class MiscUnits(Unit.Collection):
    """
    This is a class for storing and defining commmon non SI units
    """

    def __init__(self) -> None:
        by_dimension, named = _defined_units(MiscUnits)
        Unit.Collection.__init__(self, *by_dimension, **named)

    @staticmethod
    def celsius():
        return MiscUnit(
            symbol=Unit.Symbol(["°C"]),
            SI_unit_counterpart=SI.K(),
            convert_from_SI=lambda x: x - 273.15,
            convert_to_SI=lambda x: x + 273.15,
        )

    @staticmethod
    def per_celsius():
        return MiscUnit(
            symbol=Unit.Symbol([], ["°C"]),
            SI_unit_counterpart=1 / SI.K(),
            convert_from_SI=lambda x: x,
            convert_to_SI=lambda x: x,
        )

    @staticmethod
    def fahrenheit():
        return MiscUnit(
            symbol=Unit.Symbol(["°F"]),
            SI_unit_counterpart=SI.K(),
            convert_from_SI=lambda x: 1.8 * (x - 273.15) + 32,
            convert_to_SI=lambda x: ((x - 32) / 1.8) + 273.15,
        )

    @staticmethod
    def minute():
        return MiscUnit.from_factor("min", SI.s(), 60.0)

    @staticmethod
    def hour():
        return MiscUnit.from_factor("h", SI.s(), 3600.0)

    @staticmethod
    def day():
        return MiscUnit.from_factor("d", SI.s(), 86400.0)

    @staticmethod
    def degree():
        return MiscUnit.from_factor("°", SI.rad(), np.pi / 180)

    @staticmethod
    def inch():
        return MiscUnit.from_factor("in", SI.m(), 0.0254)

    @staticmethod
    def foot():
        return MiscUnit.from_factor("ft", SI.m(), 0.3048)

    @staticmethod
    def mile():
        return MiscUnit.from_factor("mi", SI.m(), 1609.344)

    @staticmethod
    def liter():
        return MiscUnit.from_factor("L", SI.m() ** 3, 1e-3)

    @staticmethod
    def pound():
        return MiscUnit.from_factor("lb", SI.Kg(), 0.45359237)

    @staticmethod
    def pound_force():
        return MiscUnit.from_factor("lbf", SI.N(), 4.4482216152605)

    @staticmethod
    def bar():
        return MiscUnit.from_factor("bar", SI.Pa(), 1e5)

    @staticmethod
    def atm():
        return MiscUnit.from_factor("atm", SI.Pa(), 101325.0)

    @staticmethod
    def psi():
        return MiscUnit.from_factor("psi", SI.Pa(), 4.4482216152605 / 0.0254**2)

    @staticmethod
    def calorie():
        return MiscUnit.from_factor("cal", SI.J(), 4.184)

    @staticmethod
    def electronvolt():
        return MiscUnit.from_factor("eV", SI.J(), 1.602176634e-19)
