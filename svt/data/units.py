"""
This module includes classes for managing physical units.
"""

from fractions import Fraction
from numbers import Real

import numpy as np
from svt._check import Check


class Unit:
    """
    This is a class for defining SI units
    """

    def __init__(
        self, symbol, dimension, prefix, alternate_symbol=None, alternate_prefix=None
    ) -> None:

        Check.object_class(symbol, Unit.Symbol, "Symbol")
        self.symbol = symbol
        self.alternate_symbol = symbol
        Check.object_class(dimension, Unit.Dimension, "Dimension")
        self.dimension = dimension
        Check.object_class(prefix, Unit.Prefix, "Prefix")
        self.prefix = prefix
        self.alternate_prefix = prefix

        if alternate_symbol is not None:
            Check.object_class(alternate_symbol, Unit.Symbol, "Alternate Symbol")
            self.alternate_symbol = alternate_symbol
        if alternate_prefix is not None:
            Check.object_class(alternate_prefix, Unit.Prefix, "Alternate Prefix")
            self.alternate_prefix = alternate_prefix

        self.prefix_ratio = self.prefix / self.alternate_prefix

    def __eq__(self, other):
        if isinstance(other, Unit):
            if (
                (self.symbol == other.symbol)
                and (self.dimension == other.dimension)
                and (self.prefix == other.prefix)
            ):
                return 1
            elif (self.symbol == other.symbol) and (self.dimension == other.dimension):
                return 0.5
            else:
                return 0
        elif isinstance(other, MiscUnit):
            return other.SI_unit == self
        return NotImplemented

    def __str__(self):
        return self._write(self.alternate_prefix, self.alternate_symbol)

    def __repr__(self):
        return "<Unit {0}>".format(self)

    def full_symbol(self):
        return self._write(self.prefix, self.symbol)

    def plot_symbol(self):
        return "${0}$".format(
            self._write(self.alternate_prefix, self.alternate_symbol, powers=True)
        )

    def is_dimensionless(self):
        return len(self.dimension) == 0

    @staticmethod
    def _attach_prefix(prefix, symbol):
        """
        Puts the prefix on the symbols it belongs to. A prefix on a repeated
        symbol is raised to the same power as the symbol, so 1e-6 m*m is mm*mm and
        not µ(m*m). Returns None if no SI prefix can write the prefix's power.
        """
        numerator, denominator = list(symbol.numerator), list(symbol.denominator)
        power = prefix.power
        if power == 0:
            return numerator, denominator, ""
        if len(set(numerator)) > 1:
            if prefix.multiplier == 1.0:
                return numerator, denominator, prefix.symbol
            return None
        prefixed = numerator if numerator else denominator
        if len(prefixed) == 0:
            return None
        share = power / len(prefixed) if numerator else -power / len(prefixed)
        if share not in Unit.Prefix.SI_powers():
            return None
        index = Unit.Prefix._find_closest_SI_power_index(share)
        prefixed[:] = [Unit.Prefix.SI_prefixes()[index] + i for i in prefixed]
        return numerator, denominator, ""

    @staticmethod
    def _write(prefix, symbol, powers=False):
        write = Unit._write_quotient_with_powers if powers else Unit._write_quotient
        attached = Unit._attach_prefix(prefix, symbol)
        if attached is not None:
            numerator, denominator, prefix_symbol = attached
            return prefix_symbol + write(numerator, denominator)
        factor = ("10^{{{0:g}}}" if powers else "10^{0:g}").format(prefix.power)
        if len(symbol.numerator) > 0:
            return factor + "*" + write(symbol.numerator, symbol.denominator)
        if len(symbol.denominator) > 0:
            return factor + write([], symbol.denominator)[1:]
        return factor

    def _normalized(self):
        """
        Returns a multiplier and a unit whose prefix can be written exactly, such
        that a value in this unit times the multiplier is in the returned unit
        """
        if self._attach_prefix(self.alternate_prefix, self.alternate_symbol):
            return 1.0, self
        return self._with_SI_prefix()

    def _with_SI_prefix(self):
        prefix = Unit.Prefix(self.alternate_prefix.symbol)
        return self.alternate_prefix.multiplier, Unit(
            self.symbol,
            self.dimension,
            prefix * self.prefix_ratio,
            self.alternate_symbol,
            prefix,
        )

    def _ratio_to(self, other):
        """Multiplier that takes values in this unit to a unit that matches it"""
        return 10.0 ** (self.prefix.power - other.prefix.power)

    def _has_alternate_symbol(self):
        return not (self.alternate_symbol == self.symbol)

    def _update_prefix(self, new_prefix):
        if isinstance(new_prefix, Unit.Prefix):
            multiplier = 10.0 ** (self.prefix / new_prefix).power
            return multiplier, Unit(
                self.symbol,
                self.dimension,
                new_prefix,
                self.alternate_symbol,
                new_prefix / self.prefix_ratio,
            )
        return NotImplemented

    def update_prefix(self, new_prefix: str):
        prefix = self.alternate_prefix.convert_to(new_prefix)
        return Unit(
            self.symbol,
            self.dimension,
            prefix * self.prefix_ratio,
            self.alternate_symbol,
            prefix,
        )

    def __mul__(self, other):
        if isinstance(other, Unit):
            return Unit(
                self.symbol * other.symbol,
                self.dimension * other.dimension,
                self.prefix * other.prefix,
                self.alternate_symbol * other.alternate_symbol,
                self.alternate_prefix * other.alternate_prefix,
            )
        return NotImplemented

    def __rmul__(self, other):
        if isinstance(other, Unit):
            return Unit(
                other.symbol * self.symbol,
                other.dimension * self.dimension,
                other.prefix * self.prefix,
                self.alternate_symbol * other.alternate_symbol,
                self.alternate_prefix * other.alternate_prefix,
            )
        return NotImplemented

    def __truediv__(self, other):
        if isinstance(other, Unit):
            return Unit(
                self.symbol / other.symbol,
                self.dimension / other.dimension,
                self.prefix / other.prefix,
                self.alternate_symbol / other.alternate_symbol,
                self.alternate_prefix / other.alternate_prefix,
            )
        return NotImplemented

    def __rtruediv__(self, other):
        if isinstance(other, Unit):
            return Unit(
                other.symbol / self.symbol,
                other.dimension / self.dimension,
                other.prefix / self.prefix,
                other.alternate_symbol / self.alternate_symbol,
                other.alternate_prefix / self.alternate_prefix,
            )
        elif isinstance(other, (int, float)):
            if (other == 1) or (other == 1.0):
                return Unit(
                    1 / self.symbol,
                    1 / self.dimension,
                    1 / self.prefix,
                    1 / self.alternate_symbol,
                    1 / self.alternate_prefix,
                )
        return NotImplemented

    def __pow__(self, exponent):
        if isinstance(exponent, Real):
            symbol = self.symbol**exponent
            dimension = self.dimension**exponent
            prefix = self.prefix**exponent
            try:
                alternate_symbol = self.alternate_symbol**exponent
            except ValueError:  # such as the square root of J/kg, which is m/s
                return Unit(symbol, dimension, prefix)
            return Unit(
                symbol,
                dimension,
                prefix,
                alternate_symbol,
                self.alternate_prefix**exponent,
            )
        return NotImplemented

    def convert_prefix_to(self, prefix: str):
        return Unit(
            self.symbol,
            self.dimension,
            self.alternate_prefix.convert_to(prefix) * self.prefix_ratio,
            self.alternate_symbol,
            self.alternate_prefix.convert_to(prefix),
        )

    @staticmethod
    def _simplify(numerator: list, denominator: list):
        for element in list(numerator):
            if element in denominator:
                numerator.remove(element)
                denominator.remove(element)

    @staticmethod
    def _write_product_symbol(product_list: list):
        product = ""
        for i in product_list:
            product += "*{0}".format(i)
        if len(product_list) == 0:
            return product
        if len(product_list) == 1:
            return product[1:]
        else:
            return "({0})".format(product[1:])

    @staticmethod
    def _write_product_with_powers_symbol(product_list: list):
        # dict.fromkeys keeps the order, so a label is the same on every run
        powers_list = [(x, product_list.count(x)) for x in dict.fromkeys(product_list)]
        product = ""
        for symbol, power in powers_list:
            if power == 1:
                product += "*{0}".format(symbol)
            elif power < 10:
                product += "*{0}^{1}".format(symbol, power)
            else:
                product += "*{0}^{{{1}}}".format(symbol, power)
        if len(powers_list) == 0:
            return product
        if len(powers_list) == 1:
            return product[1:]
        else:
            return "({0})".format(product[1:])

    @staticmethod
    def _write_quotient_with_powers(numerator_list: list, denominator_list: list):
        numerator_str = Unit._write_product_with_powers_symbol(numerator_list)
        denominator_str = Unit._write_product_with_powers_symbol(denominator_list)
        if len(denominator_list) == 0:
            str = "{0}".format(numerator_str)
        elif len(numerator_list) == 0:
            str = "1/{0}".format(denominator_str)
        else:
            str = "{0}/{1}".format(numerator_str, denominator_str)
        return str

    @staticmethod
    def _write_quotient(numerator_list: list, denominator_list: list):
        numerator_str = Unit._write_product_symbol(numerator_list)
        denominator_str = Unit._write_product_symbol(denominator_list)
        if len(denominator_list) == 0:
            str = "{0}".format(numerator_str)
        elif len(numerator_list) == 0:
            str = "1/{0}".format(denominator_str)
        else:
            str = "{0}/{1}".format(numerator_str, denominator_str)
        return str

    @staticmethod
    def unify_prefixes(unit_1, unit_2):
        Check.object_class(unit_1, Unit, "first unit")
        Check.object_class(unit_2, Unit, "second unit")
        max_prefix = max(unit_1.prefix, unit_2.prefix)
        m1, d1 = unit_1._update_prefix(max_prefix)
        m2, d2 = unit_2._update_prefix(max_prefix)
        if d1._has_alternate_symbol():
            new_unit = d1
            if d2._has_alternate_symbol():
                if Unit.Symbol._simpler_than(d2.alternate_symbol, d1.alternate_symbol):
                    new_unit = d2
        else:
            new_unit = d2
        return m1, m2, new_unit

    @staticmethod
    def unify_prefixes_with_second_symbol(unit_1, unit_2):
        Check.object_class(unit_1, Unit, "first unit")
        Check.object_class(unit_2, Unit, "second unit")
        max_prefix = max(unit_1.prefix, unit_2.prefix)
        m1, d1 = unit_1._update_prefix(max_prefix)
        m2, d2 = unit_2._update_prefix(max_prefix)
        return m1, m2, d2

    class Symbol:
        def __init__(
            self,
            numerator=[],
            denominator=[],
        ) -> None:
            Check.object_class(numerator, list, "Numerator symbols")
            Check.object_class(denominator, list, "Denominator symbols")
            for i in numerator:
                Check.object_class(i, str, "Numerator symbols")
            for i in denominator:
                Check.object_class(i, str, "Denominator symbols")
            numerator, denominator = list(numerator), list(denominator)
            Unit._simplify(numerator, denominator)
            self.numerator = numerator
            self.denominator = denominator
            self.symbol = Unit._write_quotient(numerator, denominator)
            self.symbol_with_powers = Unit._write_quotient_with_powers(
                numerator, denominator
            )

        def __eq__(self, other) -> bool:
            if isinstance(other, Unit.Symbol):
                return (sorted(self.numerator) == sorted(other.numerator)) and (
                    sorted(self.denominator) == sorted(other.denominator)
                )
            return False

        def __len__(self):
            return len(self.numerator) + len(self.denominator)

        def __str__(self) -> str:
            return "{0}".format(self.symbol)

        def _symbol_with_powers(self):
            return "{0}".format(self.symbol_with_powers)

        def __mul__(self, other):
            if isinstance(other, Unit.Symbol):
                return Unit.Symbol(
                    self.numerator + other.numerator,
                    self.denominator + other.denominator,
                )
            return NotImplemented

        def __rmul__(self, other):
            if isinstance(other, Unit.Symbol):
                return Unit.Symbol(
                    self.numerator + other.numerator,
                    self.denominator + other.denominator,
                )
            return NotImplemented

        def __truediv__(self, other):
            if isinstance(other, Unit.Symbol):
                return Unit.Symbol(
                    self.numerator + other.denominator,
                    self.denominator + other.numerator,
                )
            return NotImplemented

        def __rtruediv__(self, other):
            if isinstance(other, Unit.Symbol):
                return Unit.Symbol(
                    self.denominator + other.numerator,
                    self.numerator + other.denominator,
                )
            elif isinstance(other, (int, float)):
                if (other == 1) or (other == 1.0):
                    return Unit.Symbol(self.denominator, self.numerator)
            return NotImplemented

        def __pow__(self, exponent):
            if isinstance(exponent, Real):
                return Unit.Symbol(*self._raise(exponent))
            return NotImplemented

        def _raise(self, exponent):
            """Returns the numerator and denominator raised to an exponent"""
            exponent = Fraction(exponent).limit_denominator(1000)
            raised = []
            for symbols in (self.numerator, self.denominator):
                new_symbols = []
                for symbol in dict.fromkeys(symbols):
                    count = symbols.count(symbol) * abs(exponent)
                    if count.denominator != 1:
                        raise ValueError(
                            "Cannot raise {0} to the power {1}, the result would "
                            "have a fractional power of {2}".format(
                                self, exponent, symbol
                            )
                        )
                    new_symbols += int(count) * [symbol]
                raised.append(new_symbols)
            return raised if exponent >= 0 else raised[::-1]

        @staticmethod
        def _simpler_than(symbol1, symbol2):
            if len(symbol1) < len(symbol2):
                return True
            else:
                return False

    class Dimension(Symbol):
        def __init__(
            self,
            numerator=[],
            denominator=[],
        ) -> None:
            Check.object_class(numerator, list, "Numerator dimension list")
            Check.object_class(denominator, list, "Denominator dimension list")
            for dimension in numerator:
                Check.validity(
                    dimension, "Numerator dimensions", self.valid_dimensions()
                )
            for dimension in denominator:
                Check.validity(
                    dimension, "Denominator dimensions", self.valid_dimensions()
                )
            Unit.Symbol.__init__(self, numerator, denominator)

        def __mul__(self, other):
            if isinstance(other, Unit.Dimension):
                return Unit.Dimension(
                    self.numerator + other.numerator,
                    self.denominator + other.denominator,
                )
            return NotImplemented

        def __rmul__(self, other):
            if isinstance(other, Unit.Dimension):
                return Unit.Dimension(
                    self.numerator + other.numerator,
                    self.denominator + other.denominator,
                )
            return NotImplemented

        def __truediv__(self, other):
            if isinstance(other, Unit.Dimension):
                return Unit.Dimension(
                    self.numerator + other.denominator,
                    self.denominator + other.numerator,
                )
            return NotImplemented

        def __rtruediv__(self, other):
            if isinstance(other, Unit.Dimension):
                return Unit.Dimension(
                    self.denominator + other.numerator,
                    self.numerator + other.denominator,
                )
            elif isinstance(other, (int, float)):
                if (other == 1) or (other == 1.0):
                    return Unit.Dimension(self.denominator, self.numerator)
            return NotImplemented

        def __pow__(self, exponent):
            if isinstance(exponent, Real):
                return Unit.Dimension(*self._raise(exponent))
            return NotImplemented

        @staticmethod
        def valid_dimensions():
            return [
                "length",
                "mass",
                "time",
                "temperature",
                "current",
                "amount",
                "luminousity",
            ]

    class Prefix:
        def __init__(
            self,
            symbol: str,
            power=None,
        ) -> None:
            Check.validity(symbol, "SI prefix", self.SI_prefixes())
            self.symbol = symbol
            self.SI_power = self.SI_powers()[self._find_SI_prefix_index(symbol)]
            if power is None:
                self.power = self.SI_power
            else:
                self.power = power
            self.multiplier = 10.0 ** (self.power - self.SI_power)

        def __str__(self):
            if self.multiplier == 1.0:
                return self.symbol
            else:
                return str(self.multiplier) + self.symbol

        def __eq__(self, other):
            """Defines behavior for the equality operator (==)."""
            if isinstance(other, Unit.Prefix):
                return self.power == other.power
            return False

        def __ne__(self, other):
            """Defines behavior for the inequality operator (!=)."""
            return not self.__eq__(other)

        def __lt__(self, other):
            """Defines behavior for the less-than operator (<)."""
            if isinstance(other, Unit.Prefix):
                return self.power < other.power
            return NotImplemented

        def __gt__(self, other):
            """Defines behavior for the greater-than operator (>)."""
            if isinstance(other, Unit.Prefix):
                return self.power > other.power
            return NotImplemented

        def __le__(self, other):
            """Defines behavior for the less-than-or-equal-to operator (<=)."""
            if isinstance(other, Unit.Prefix):
                return self.power <= other.power
            return NotImplemented

        def __ge__(self, other):
            """Defines behavior for the greater-than-or-equal-to operator (>=)."""
            if isinstance(other, Unit.Prefix):
                return self.power >= other.power
            return NotImplemented

        def __mul__(self, other):
            if isinstance(other, Unit.Prefix):
                new_power = self.power + other.power
                new_symbol = self.SI_prefixes()[
                    self._find_closest_SI_power_index(new_power)
                ]
                return Unit.Prefix(new_symbol, new_power)
            return NotImplemented

        def __rmul__(self, other):
            if isinstance(other, Unit.Prefix):
                new_power = self.power + other.power
                new_symbol = self.SI_prefixes()[
                    self._find_closest_SI_power_index(new_power)
                ]
                return Unit.Prefix(new_symbol, new_power)
            return NotImplemented

        def __truediv__(self, other):
            if isinstance(other, Unit.Prefix):
                new_power = self.power - other.power
                new_symbol = self.SI_prefixes()[
                    self._find_closest_SI_power_index(new_power)
                ]
                return Unit.Prefix(new_symbol, new_power)
            return NotImplemented

        def __rtruediv__(self, other):
            if isinstance(other, Unit.Prefix):
                new_power = other.power - self.power
                new_symbol = self.SI_prefixes()[
                    self._find_closest_SI_power_index(new_power)
                ]
                return Unit.Prefix(new_symbol, new_power)
            elif isinstance(other, (int, float)):
                if (other == 1) or (other == 1.0):
                    new_power = -self.power
                    new_symbol = self.SI_prefixes()[
                        self._find_closest_SI_power_index(new_power)
                    ]
                return Unit.Prefix(new_symbol, new_power)
            return NotImplemented

        def __pow__(self, exponent):
            if isinstance(exponent, Real):
                new_power = exponent * self.power
                if new_power == int(new_power):
                    new_power = int(new_power)
                new_symbol = self.SI_prefixes()[
                    self._find_closest_SI_power_index(new_power)
                ]
                return Unit.Prefix(new_symbol, new_power)
            return NotImplemented

        def convert_to(self, prefix: str):
            Check.validity(prefix, "SI prefix", self.SI_prefixes())
            return Unit.Prefix(prefix, self.power)

        @staticmethod
        def SI_prefixes():
            return [
                "q",
                "r",
                "y",
                "z",
                "a",
                "f",
                "p",
                "n",
                "µ",
                "m",
                "c",
                "d",
                "",
                "da",
                "h",
                "k",
                "M",
                "G",
                "T",
                "P",
                "E",
                "Z",
                "Y",
                "R",
                "Q",
            ]

        @staticmethod
        def SI_powers():
            return np.array(
                [
                    -30,
                    -27,
                    -24,
                    -21,
                    -18,
                    -15,
                    -12,
                    -9,
                    -6,
                    -3,
                    -2,
                    -1,
                    0,
                    1,
                    2,
                    3,
                    6,
                    9,
                    12,
                    15,
                    18,
                    21,
                    24,
                    27,
                    30,
                ]
            )

        @staticmethod
        def _find_closest_SI_power_index(power: int):
            return np.argmin(abs((power - Unit.Prefix.SI_powers())))

        @staticmethod
        def _find_SI_prefix_index(prefix: str):
            Check.validity(prefix, "prefix", Unit.Prefix.SI_prefixes())
            return Unit.Prefix.SI_prefixes().index(prefix)

    class Collection:
        """
        A system of units. Units given without a name are used for every quantity of
        their dimension, and the last one given for a dimension is the one used.
        Units given as keyword arguments are looked up by that name.

            lab = Unit.Collection(SI.m("m"), SI.Pa("M"), MiscUnits.celsius())
            data.to(lab)

        Quantities whose dimension is not in the collection are converted using
        the units of length, mass, time etc. that are, so the collection above
        measures areas in mm^2.
        """

        def __init__(self, *args, **kwargs) -> None:
            self.shape = None
            self.dict = {}
            self.symbol_dict = {}
            self.append(*args, **kwargs)

        def append(self, *args, **kwargs):
            for key in kwargs.keys():
                self._check_unit(kwargs[key], "keyword argument")
                self._set(key, kwargs[key])
            for argument in args:
                self._check_unit(argument, "argument")
                dimension = self._dimension_of(argument)
                key = self._find_dimension(dimension)
                self._set(dimension.symbol if key is None else key, argument)

        @staticmethod
        def _check_unit(unit, name, error_msg=None):
            Check.object_class_validity(unit, [Unit, MiscUnit], name, error_msg)

        def _set(self, key, unit):
            self.dict[key] = unit
            self.symbol_dict[key] = unit.__str__()

        @staticmethod
        def _dimension_of(unit):
            return unit.dimension if isinstance(unit, Unit) else unit.SI_unit.dimension

        def _find_dimension(self, dimension):
            """
            Finds the key of the unit used for a dimension. The order in which a
            dimension is written does not matter, N*m and m*N are the same.
            """
            if dimension.symbol in self.dict:
                return dimension.symbol
            for key, unit in self.dict.items():
                unit_dimension = self._dimension_of(unit)
                if unit_dimension == dimension and unit_dimension.symbol == key:
                    return key
            return None

        def unit_for(self, unit):
            """
            Returns the unit that this collection measures the given unit's
            dimension in, or None if the collection has no unit related to it
            """
            self._check_unit(unit, "unit")
            dimension = self._dimension_of(unit)
            key = self._find_dimension(dimension)
            if key is not None:
                return self.dict[key]

            bases = {}
            for base in dimension.numerator + dimension.denominator:
                # a scale with an offset, such as °C, cannot be part of a product
                if base in self.dict:
                    base_unit = self.dict[base]
                    if isinstance(base_unit, Unit) or base_unit.is_linear():
                        bases[base] = base_unit
            if len(bases) == 0:
                return None

            result = None
            for base in dimension.numerator:
                base_unit = bases.get(base, _base_SI_unit(base))
                result = base_unit if result is None else result * base_unit
            for base in dimension.denominator:
                base_unit = bases.get(base, _base_SI_unit(base))
                result = 1 / base_unit if result is None else result / base_unit
            return result

        def __getitem__(self, key):
            Check.validity(key, "given key", self.dict.keys())
            return self.dict[key]

        def __setitem__(self, key, value):
            Check.validity(key, "given key", self.dict.keys())
            self._check_unit(
                value,
                "value",
                "To change a key in a Unit.Collection, the value given must be a Unit or a MiscUnit",
            )
            self._set(key, value)

        def __contains__(self, item):
            return item in self.dict.keys()

        def __str__(self) -> str:
            return self.symbol_dict.__str__()


def _base_SI_unit(dimension: str):
    symbol, prefix = {
        "length": ("m", ""),
        "mass": ("g", "k"),
        "time": ("s", ""),
        "temperature": ("K", ""),
        "current": ("A", ""),
        "amount": ("mol", ""),
        "luminousity": ("cd", ""),
    }[dimension]
    return Unit(Unit.Symbol([symbol]), Unit.Dimension([dimension]), Unit.Prefix(prefix))


class MiscUnit:
    """
    This is a class for defining units outside of SI by how their values convert to
    and from an SI unit. Units that are a multiple of an SI unit are easier to define
    with MiscUnit.from_factor, and can be multiplied, divided and raised to powers.
    """

    def __init__(
        self,
        symbol: Unit.Symbol,
        SI_unit_counterpart: Unit,
        convert_to_SI: callable,
        convert_from_SI: callable,
    ) -> None:
        Check.object_class(symbol, Unit.Symbol, "Symbol")
        self.symbol = symbol
        Check.object_class(SI_unit_counterpart, Unit, "SI Unit Counterpart")
        self.SI_unit = SI_unit_counterpart
        # need function checks
        self.convert_to_SI = convert_to_SI
        self.convert_from_SI = convert_from_SI

    @staticmethod
    def from_factor(symbol, SI_unit: Unit, factor: float):
        """
        Defines a unit that is a multiple of an SI unit, for example
        MiscUnit.from_factor("in", SI.m("c"), 2.54)
        """
        if isinstance(symbol, str):
            symbol = Unit.Symbol([symbol])
        return MiscUnit(
            symbol=symbol,
            SI_unit_counterpart=SI_unit,
            convert_to_SI=lambda x: x * factor,
            convert_from_SI=lambda x: x / factor,
        )

    def is_linear(self):
        """
        Whether the unit is a multiple of its SI unit, unlike °C, which has an offset
        """
        zero, one, two = [self.convert_to_SI(x) for x in (0.0, 1.0, 2.0)]
        return bool(zero == 0 and np.isclose(two, 2 * one, rtol=1e-12, atol=0))

    def __eq__(self, other):
        if isinstance(other, MiscUnit):
            if (self.SI_unit == other.SI_unit) == 1 and self.symbol == other.symbol:
                return True
            else:
                return False
        return NotImplemented  # a Unit compares itself to the SI unit

    def __str__(self):
        return self.symbol.__str__()

    def __repr__(self):
        return "<MiscUnit {0}>".format(self)

    def plot_symbol(self):
        return "${0}$".format(self.symbol._symbol_with_powers())

    @staticmethod
    def _parts(unit):
        """Returns the symbol, SI unit and factor of a unit used in a product"""
        if isinstance(unit, Unit):
            attached = Unit._attach_prefix(unit.alternate_prefix, unit.alternate_symbol)
            if attached is not None and attached[2] == "":
                symbol = Unit.Symbol(attached[0], attached[1])
            else:
                symbol = Unit.Symbol([str(unit)])
            return symbol, unit, 1.0
        if not unit.is_linear():
            raise ValueError(
                "{0} is not a multiple of an SI unit, so it cannot be part of "
                "another unit".format(unit)
            )
        return unit.symbol, unit.SI_unit, unit.convert_to_SI(1.0)

    def __mul__(self, other):
        if isinstance(other, (Unit, MiscUnit)):
            symbol, SI_unit, factor = self._parts(self)
            other_symbol, other_SI_unit, other_factor = self._parts(other)
            return MiscUnit.from_factor(
                symbol * other_symbol, SI_unit * other_SI_unit, factor * other_factor
            )
        return NotImplemented

    def __rmul__(self, other):
        return self * other

    def __truediv__(self, other):
        if isinstance(other, (Unit, MiscUnit)):
            return self * other**-1
        return NotImplemented

    def __rtruediv__(self, other):
        if isinstance(other, Unit):
            return self**-1 * other
        elif isinstance(other, (int, float)) and other == 1:
            return self**-1
        return NotImplemented

    def __pow__(self, exponent):
        if isinstance(exponent, Real):
            symbol, SI_unit, factor = self._parts(self)
            return MiscUnit.from_factor(
                symbol**exponent, SI_unit**exponent, factor**exponent
            )
        return NotImplemented
