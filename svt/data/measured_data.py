from svt.data.units import Unit, MiscUnit
from svt.data import _numpy_support
from svt._check import Check
import numpy as np
from numbers import Real
from typing import Union
from scipy import interpolate
import dill


class Measured:
    """
    Numbers with a unit. The value is a number or a NumPy array, and the unit is a
    Unit or a MiscUnit:

        length = Measured(np.array([1.0, 2.0]), SI.m("m"))

    Arithmetic, comparisons and NumPy functions work on measured data in any mix of
    units and compute the unit of the result. Units that do not match, such as a
    length plus a time, raise an error. Results of operations on MiscUnits are in SI
    units, except where the unit stays the same, such as inches plus inches.

    Attributes:
        value: the numbers in the unit the data was given in or converted to.
        SI: whether that unit is a Unit. If False, it is a MiscUnit.
        unit: the Unit of the data, or for a MiscUnit its SI counterpart.
        misc_unit: the MiscUnit of the data, only if SI is False.
        SI_value: the numbers in the unit attribute, which can have a prefix.
        shape: the shape of an array, and 1 for a single number.
    """

    def __init__(self, value, unit: Union[Unit, MiscUnit]):
        Check.object_class_validity(unit, [Unit, MiscUnit], "unit")
        Check.object_class_validity(value, self.valid_values(), "value")
        # multiplying also copies the value, so it is never shared with the caller
        if isinstance(unit, Unit):
            multiplier, self.unit = unit._normalized()
            self.SI_value = value * multiplier
            self.value = self.SI_value
            self.SI = True
        else:
            multiplier, self.unit = unit.SI_unit._normalized()
            self.misc_unit = unit
            self.value = value * 1.0
            self.SI_value = unit.convert_to_SI(self.value) * multiplier
            self.SI = False
        self.shape = self._shape()

    @property
    def display_unit(self):
        """The Unit or MiscUnit that value is in"""
        return self.unit if self.SI else self.misc_unit

    def to(self, target):
        """
        Returns a copy converted to a Unit, a MiscUnit, the unit of other measured
        data, or the unit that a Unit.Collection uses for this kind of data. Data
        that the collection has no units for keeps its unit.
        """
        if isinstance(target, Measured):
            target = target.display_unit
        elif isinstance(target, Unit.Collection):
            target = target.unit_for(self.display_unit)
            if target is None:
                return self.copy()
        Check.object_class_validity(target, [Unit, MiscUnit], "target unit")
        Check.condition(
            (self.unit == target) > 0,
            ValueError,
            "Cannot convert {0} to {1}, the units do not match".format(
                self.display_unit, target
            ),
        )
        if isinstance(target, Unit):
            return Measured(self.SI_value * self.unit._ratio_to(target), target)
        if not self.SI and self.misc_unit == target:
            return self.copy()
        SI_value = self.SI_value * self.unit._ratio_to(target.SI_unit)
        return Measured(target.convert_from_SI(SI_value), target)

    def match_unit_to(
        self, unit_to_match: Union[Unit.Collection, Unit, MiscUnit], name=None
    ):
        """
        Converts this object in place, see Measured.to for the conversion that
        returns a copy. With a name, uses the unit of that name in the collection.
        """
        if name is not None and isinstance(unit_to_match, Unit.Collection):
            Check.condition(
                name in unit_to_match,
                ValueError,
                "Given name is not in Unit.Collection",
            )
            unit_to_match = unit_to_match[name]
        self._replace_with(self.to(unit_to_match))

    def _replace_with(self, other):
        self.__dict__.pop("misc_unit", None)
        self.__dict__.update(other.__dict__)

    def convert_to(self, prefix: str):
        if self.SI:
            multiplier, new_unit = self.unit.update_prefix(prefix)._with_SI_prefix()
            return Measured(self.SI_value * multiplier, new_unit)
        else:
            raise ValueError("Cannot convert non SI unit to different prefix")

    def clip(self, min_value=-np.inf, max_value=np.inf):
        """
        Returns the elements between two bounds, dropping the others. Bounds are
        measured data, or numbers in the unit that value is in.
        """
        if self.shape == 1:
            raise ValueError("Cannot clip Measure of shape 1")
        lower, upper = [
            bound if isinstance(bound, Measured) else Measured(bound, self.display_unit)
            for bound in (min_value, max_value)
        ]
        return self[(self >= lower) & (self <= upper)]

    # NumPy looks these up to run its functions on Measured objects
    def __array_ufunc__(self, ufunc, method, *inputs, **kwargs):
        return _numpy_support.apply_ufunc(Measured, ufunc, method, inputs, kwargs)

    def __array_function__(self, function, types, args, kwargs):
        return _numpy_support.apply_function(Measured, function, args, kwargs)

    def __array__(self, dtype=None, copy=None):
        raise TypeError(
            "Converting a Measured object to a plain array would drop its unit, "
            "use .value to do that, or Measured.array to join Measured objects"
        )

    def __iter__(self):
        for val in self.value:
            yield Measured(val, self.display_unit)

    def __len__(self):
        return len(self.value)

    def __float__(self):
        if self.shape != 1 or not self.unit.is_dimensionless():
            raise TypeError("Only a dimensionless number can be converted to float")
        return float(self._plain())

    def _plain(self):
        """The value of dimensionless data as plain numbers"""
        if not self.unit.is_dimensionless():
            raise ValueError(
                "Must be dimensionless, instead it has the unit {0}".format(
                    self.display_unit
                )
            )
        return self.SI_value * 10.0**self.unit.prefix.power

    @staticmethod
    def _coerce(first, second):
        """
        Returns both operands as Measured objects, or None if they cannot be
        combined. Plain numbers can only be combined with dimensionless data.
        """
        operands = []
        for operand, other in ((first, second), (second, first)):
            if isinstance(operand, Measured):
                operands.append(operand)
            elif (
                isinstance(operand, (Real, np.ndarray))
                and other.unit.is_dimensionless()
            ):
                operands.append(Measured(operand, other.unit**0))
            else:
                return None
        return operands

    @staticmethod
    def _align(first, second, error_msg):
        """Returns the SI values of both operands in one unit, and that unit"""
        Check.condition((first.unit == second.unit) > 0, ValueError, error_msg)
        m1, m2, new_unit = Unit.unify_prefixes(first.unit, second.unit)
        return m1 * first.SI_value, m2 * second.SI_value, new_unit

    @staticmethod
    def _same_display_unit(first, second):
        """Whether both values can be compared without a conversion"""
        if first.SI != second.SI:
            return False
        if not first.SI:
            return first.misc_unit == second.misc_unit
        return (first.unit == second.unit) == 1 and (
            first.unit.alternate_symbol == second.unit.alternate_symbol
        )

    @staticmethod
    def _compare(first, second, operation):
        operands = Measured._coerce(first, second)
        if operands is None:
            return NotImplemented
        first_value, second_value, _ = Measured._align(
            *operands, "Cannot compare Measured objects of different units"
        )
        return operation(first_value, second_value)

    def __eq__(self, other):
        """Defines behavior for the equality operator (==)."""
        return self._compare(self, other, np.equal)

    def __ne__(self, other):
        """Defines behavior for the inequality operator (!=)."""
        return self._compare(self, other, np.not_equal)

    def __lt__(self, other):
        """Defines behavior for the less-than operator (<)."""
        return self._compare(self, other, np.less)

    def __gt__(self, other):
        """Defines behavior for the greater-than operator (>)."""
        return self._compare(self, other, np.greater)

    def __le__(self, other):
        """Defines behavior for the less-than-or-equal-to operator (<=)."""
        return self._compare(self, other, np.less_equal)

    def __ge__(self, other):
        """Defines behavior for the greater-than-or-equal-to operator (>=)."""
        return self._compare(self, other, np.greater_equal)

    def __neg__(self):
        return Measured(-self.value, self.display_unit)

    def __pos__(self):
        return self.copy()

    def __abs__(self):
        return Measured(abs(self.value), self.display_unit)

    @staticmethod
    def _combine(first, second, operation, name):
        operands = Measured._coerce(first, second)
        if operands is None:
            return NotImplemented
        first, second = operands
        if (
            not first.SI
            and Measured._same_display_unit(first, second)
            and first.misc_unit.is_linear()
        ):
            return Measured(operation(first.value, second.value), first.misc_unit)
        # Units with an offset, such as °C, always end up here: the difference
        # between 30 °C and 10 °C is 20 K, and not 20 °C
        first_value, second_value, new_unit = Measured._align(
            first,
            second,
            "Measured objects must have the same unit symbols and dimensions for "
            + name,
        )
        return Measured(operation(first_value, second_value), new_unit)

    def __add__(self, other):
        return self._combine(self, other, np.add, "addition")

    def __radd__(self, other):
        if isinstance(other, Real) and other == 0:  # the built-in sum starts with 0
            return self.copy()
        return self._combine(other, self, np.add, "addition")

    def __sub__(self, other):
        return self._combine(self, other, np.subtract, "subtraction")

    def __rsub__(self, other):
        return self._combine(other, self, np.subtract, "subtraction")

    def __mul__(self, other):
        if isinstance(other, Measured):
            return Measured(
                self.SI_value * other.SI_value, self.unit * other.unit
            )  # this will always return the SI unit
        elif isinstance(other, (Real, np.ndarray)):
            return Measured(self.value * other, self.display_unit)
        return NotImplemented

    def __rmul__(self, other):
        return self.__mul__(other)

    def __truediv__(self, other):
        if isinstance(other, Measured):
            return Measured(self.SI_value / other.SI_value, self.unit / other.unit)
        elif isinstance(other, (Real, np.ndarray)):
            return Measured(self.value / other, self.display_unit)
        return NotImplemented

    def __rtruediv__(self, other):
        if isinstance(other, (Real, np.ndarray)):
            return Measured(other / self.SI_value, 1 / self.unit)
        return NotImplemented

    def __pow__(self, exponent):
        if isinstance(exponent, Real):
            return Measured(self.SI_value**exponent, self.unit**exponent)
        return NotImplemented

    def __getitem__(self, key):
        return Measured(self.value[key], self.display_unit)

    def _value_of(self, values):
        """Values to store in this object, converted to its unit if measured"""
        if isinstance(values, Measured):
            return values.to(self).value
        return np.array(values)

    def _set_value(self, value):
        self._replace_with(Measured(value, self.display_unit))

    def __setitem__(self, key, value):
        self.value[key] = self._value_of(value)
        if not self.SI:  # otherwise value and SI_value are the same array
            self.SI_value[key] = self[key].SI_value

    def __str__(self):
        return "{0} {1}".format(self.value, self.display_unit).rstrip()

    def __repr__(self):
        return "<Measured {0} {1}>".format(self.value, self.display_unit)

    def _shape(self):
        return 1 if np.ndim(self.SI_value) == 0 else self.SI_value.shape

    @property
    def ndim(self):
        return np.ndim(self.value)

    @property
    def size(self):
        return np.size(self.value)

    @property
    def T(self):
        return self.transpose()

    def transpose(self):
        return Measured(np.transpose(self.value), self.display_unit)

    def reshape(self, *shape):
        return Measured(np.reshape(self.value, shape), self.display_unit)

    def flatten(self):
        return Measured(np.ravel(self.value), self.display_unit)

    def sum(self, axis=None):
        return np.sum(self, axis=axis)

    def mean(self, axis=None):
        return np.mean(self, axis=axis)

    def std(self, axis=None):
        return np.std(self, axis=axis)

    def min(self, axis=None):
        return np.min(self, axis=axis)

    def max(self, axis=None):
        return np.max(self, axis=axis)

    def scale(self, factor):
        """Multiplies this object in place"""
        Check.object_class_validity(factor, [Real, Measured], "factor")
        self._replace_with(self * factor)

    def copy(self):
        return Measured(self.value, self.display_unit)

    def valid_values(self):
        return [int, float, np.integer, np.floating, np.ndarray]

    def append(self, values):
        """
        Adds values to the end in place. Plain numbers are taken to be in the unit
        that value is in, and measured data is converted to it.
        """
        self._set_value(np.append(self.value, self._value_of(values)))

    def vstack(self, values):
        """Adds rows in place, see append for the unit of the values"""
        self._set_value(np.vstack((self.value, self._value_of(values))))

    @staticmethod
    def empty(shape, unit):
        return Measured(np.empty(shape), unit)

    @staticmethod
    def array(elements: list, unit):
        """
        Creates measured data from a list. Elements that are Measured objects are
        converted to the unit, so they can be in a mix of units, and other elements
        are taken to be in it already.
        """
        Check.object_class_validity(unit, [Unit, MiscUnit], "unit")

        def value_of(element):
            if isinstance(element, Measured):
                return Measured._value_in(element, unit)
            if isinstance(element, (list, tuple)):
                return [value_of(i) for i in element]
            return element

        return Measured(np.array(value_of(list(elements))), unit)

    @staticmethod
    def _value_in(measured, unit):
        """
        The value in exactly this unit. The value attribute differs from it for
        units whose prefix cannot be written, such as 1e4 m.
        """
        converted = measured.to(unit)
        if isinstance(unit, Unit):
            return converted.SI_value * converted.unit._ratio_to(unit)
        return converted.value

    class Collection:
        """
        Named measured data, which can be of different units. Components are
        attributes, and iterating goes over them in the order they were given.
        """

        def __init__(self, **kwargs) -> None:
            self.shape = None
            self.keys = []
            self.append(**kwargs)

        def append(self, **kwargs):
            for key in kwargs.keys():
                Check.object_class(kwargs[key], Measured, "keyword argument/component")
                Check.condition(
                    key not in ("shape", "keys") and not hasattr(type(self), key),
                    ValueError,
                    "{0} cannot be the name of a component".format(key),
                )
                self._shape_check(kwargs[key])
                setattr(self, key, kwargs[key])
                if key not in self.keys:
                    self.keys.append(key)

        def __len__(self):
            return len(self.keys)

        def __iter__(self):
            for key in self.keys:
                yield getattr(self, key)

        def __getitem__(self, key):
            """Returns a component by its name or its position"""
            if isinstance(key, str):
                Check.validity(key, "component", self.keys)
                return getattr(self, key)
            return getattr(self, self.keys[key])

        def __repr__(self):
            return "<{0} {1}>".format(
                type(self).__name__,
                ", ".join("{0}={1!r}".format(key, self[key]) for key in self.keys),
            )

        def _shape_check(self, data):
            # any Measured object can be appended to a Collection
            pass

        def copy(self):
            return self._with_components([component.copy() for component in self])

        def _with_components(self, components):
            new = type(self).__new__(type(self))
            new.shape = self.shape
            new.keys = list(self.keys)
            for key, component in zip(self.keys, components):
                setattr(new, key, component)
            return new

        def to(self, target=None, **units):
            """
            Returns a copy with converted units. The target is a Unit.Collection,
            another Measured.Collection whose components of the same name set the
            units, or one unit for every component. Keyword arguments set the unit
            of single components instead, and the rest keep theirs without a target:

                curve.to(other_curve)
                curve.to(x=SI.s("m"), y=MiscUnits.celsius())
            """
            for key in units:
                Check.validity(key, "component", self.keys)
            components = []
            for key in self.keys:
                component_target = units.get(key, target)
                if isinstance(component_target, Measured.Collection):
                    component_target = getattr(component_target, key, None)
                if component_target is None:
                    components.append(self[key].copy())
                else:
                    components.append(self[key].to(component_target))
            return self._with_components(components)

        def save_to(self, name: str, folder="/"):
            Check.condition(
                folder[-1] == "/", ValueError, "Folder path must end with /"
            )
            if folder == "/":
                folder = ""
            with open("{0}{1}.dat".format(folder, name), "wb") as file:
                dill.dump(self, file)

        @staticmethod
        def load(file_path: str):
            with open(file_path, "rb") as file:
                collection = dill.load(file)
                Check.object_class(collection, Measured.Collection, "Loaded file")
            return collection

        @staticmethod
        def load_list(file_path: str):
            with open(file_path, "rb") as file:
                data = dill.load(file)
                Check.list_class(data, Measured.Collection, "Element", "Loaded list")
            return data

    class Point(Collection):
        def __init__(self, x, y, z=None) -> None:
            if z is None:
                Measured.Collection.__init__(self, x=x, y=y)
            else:
                Measured.Collection.__init__(
                    self,
                    x=x,
                    y=y,
                    z=z,
                )

        def _shape_check(self, data):
            Check.condition(
                data.shape == 1, ValueError, "All Point components must be of shape 1"
            )

    class Curve(Collection):
        def __init__(self, x, y, z=None) -> None:
            if z is None:
                Measured.Collection.__init__(self, x=x, y=y)
            else:
                Measured.Collection.__init__(
                    self,
                    x=x,
                    y=y,
                    z=z,
                )

        def _shape_check(self, data):
            if self.shape is None:
                Check.condition(
                    data.shape != 1,
                    ValueError,
                    "Must have more than one point for Curve",
                )
                Check.condition(
                    len(data.shape) == 1,
                    ValueError,
                    "Must be a 1D array for a Curve component",
                )
                self.shape = data.shape
            else:
                Check.condition(
                    self.shape == data.shape,
                    ValueError,
                    "All Curve components must have the same shape",
                )

        @staticmethod
        def find_common_range(first_curve, second_curve, axis="x"):
            """
            Returns the start and end of the range that both curves cover on an axis,
            in SI units
            """
            Check.object_class(first_curve, Measured.Curve, "First Curve")
            Check.object_class(second_curve, Measured.Curve, "Second Curve")
            Check.validity(axis, "Axis", ["x", "y", "z"])
            first_values, second_values, unit = Measured._align(
                getattr(first_curve, axis),
                getattr(second_curve, axis),
                "Curve axes units must match to find common axis",
            )
            return (
                Measured(max(first_values.min(), second_values.min()), unit),
                Measured(min(first_values.max(), second_values.max()), unit),
            )

        @staticmethod
        def find_common_axis(first_curve, second_curve, axis="x"):
            """
            Returns the points of both curves on an axis that are in the range that
            both curves cover, in SI units
            """
            range_min, range_max = Measured.Curve.find_common_range(
                first_curve, second_curve, axis
            )
            Check.condition(
                range_min <= range_max, ValueError, "The curves have no common range"
            )
            first_values, second_values, unit = Measured._align(
                getattr(first_curve, axis), getattr(second_curve, axis), ""
            )
            values = np.union1d(first_values, second_values)
            # converting units rounds, so points that are the same in both curves can
            # differ in the last digits, and points on the ends can be just outside
            tolerance = 1e-12 * np.max(np.abs(values))
            lower, upper = range_min.SI_value, range_max.SI_value
            values = values[
                (values >= lower - tolerance) & (values <= upper + tolerance)
            ]
            values = np.clip(values, lower, upper)
            is_new = np.append(True, np.diff(values) > tolerance)
            return Measured(values[is_new], unit)

        @staticmethod
        def interpolate_based_on_new_x(curve, new_x_axis):
            """
            Returns the curve interpolated at new x values, in the units of the curve
            """
            Check.object_class(new_x_axis, Measured, "New x-axis")
            Check.condition(
                (curve.x.unit == new_x_axis.unit) > 0,
                ValueError,
                "New x axis units must match Measured.Curve x to interpolate",
            )
            new_x_axis = new_x_axis.to(curve.x)
            new_x_values = new_x_axis.value
            # rounding when units are converted can move the ends just outside
            lower, upper = curve.x.value.min(), curve.x.value.max()
            tolerance = 1e-9 * max(abs(lower), abs(upper))
            within = np.clip(new_x_values, lower, upper)
            new_x_values = np.where(
                np.abs(within - new_x_values) <= tolerance, within, new_x_values
            )
            components = [Measured(new_x_values, curve.x.display_unit)]
            for component in list(curve)[1:]:
                interpolated = interpolate.interp1d(
                    curve.x.value, component.value, axis=0
                )(new_x_values)
                components.append(Measured(interpolated, component.display_unit))
            return Measured.Curve(*components)

        @staticmethod
        def _combine_on_common_x(first_curve, second_curve, operation, name):
            Check.object_class(first_curve, Measured.Curve, "First Curve")
            Check.object_class(second_curve, Measured.Curve, "Second Curve")
            if (len(first_curve) != 2) or (len(second_curve) != 2):
                raise ValueError(
                    "Both curves must be 2D for {0} operation".format(name)
                )
            new_x_axis = Measured.Curve.find_common_axis(first_curve, second_curve, "x")
            first_y, second_y = [
                Measured.Curve.interpolate_based_on_new_x(curve, new_x_axis).y
                for curve in (first_curve, second_curve)
            ]
            return Measured.Curve(
                x=new_x_axis.to(second_curve.x), y=operation(first_y, second_y)
            )

        @staticmethod
        def min(first_curve, second_curve):
            """
            Returns the lower envelope of two curves on their common x range. x is in
            the unit of the second curve, and y is in SI units unless both curves
            have the same y unit.
            """
            return Measured.Curve._combine_on_common_x(
                first_curve, second_curve, np.minimum, "min"
            )

        @staticmethod
        def max(first_curve, second_curve):
            """Returns the upper envelope of two curves, see Measured.Curve.min"""
            return Measured.Curve._combine_on_common_x(
                first_curve, second_curve, np.maximum, "max"
            )

    class Surface(Collection):
        """
        2 or 3 arrays of the same shape. For a surface over a grid, x and y can also
        be the 1D axes of the columns and rows of a 2D z.
        """

        def __init__(self, x, y, z=None) -> None:
            if z is None:
                Measured.Collection.__init__(self, x=x, y=y)
            else:
                if (
                    all(isinstance(i, Measured) for i in (x, y, z))
                    and x.ndim == y.ndim == 1
                    and z.shape == (y.size, x.size)
                ):
                    x, y = np.meshgrid(x, y)
                Measured.Collection.__init__(
                    self,
                    x=x,
                    y=y,
                    z=z,
                )

        def _shape_check(self, data):
            if self.shape is None:
                Check.condition(
                    data.shape != 1,
                    ValueError,
                    "Must have more than one point for Surface",
                )
                self.shape = data.shape
            else:
                Check.condition(
                    self.shape == data.shape,
                    ValueError,
                    "All Surface components must have the same shape",
                )
