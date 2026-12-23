"""
Runs NumPy functions on Measured objects. Functions are grouped by what they do to
units, and a function that is not listed raises a TypeError instead of dropping units.
"""

import numpy as np


def _functions(*names):
    # not every NumPy version has every function
    return {getattr(np, name) for name in names if hasattr(np, name)}


# The result has the unit of the first argument
SAME_UNIT = _functions(
    *("mean", "average", "median", "percentile", "quantile", "min", "max"),
    *("amin", "amax", "nanmean", "nanmedian", "nanmin", "nanmax", "nanpercentile"),
    *("nanquantile", "sort", "transpose", "reshape", "ravel", "flip", "fliplr"),
    *("flipud", "roll", "squeeze", "expand_dims", "swapaxes", "moveaxis", "repeat"),
    *("tile", "broadcast_to", "round", "around", "copy", "atleast_1d", "atleast_2d"),
    *("zeros_like", "empty_like", "take", "diagonal"),
)

# The result has the unit of the first argument, unless that unit has an offset. A
# sum or difference of temperatures in °C is only meaningful in K.
SUMS_AND_DIFFERENCES = _functions(
    *("sum", "nansum", "cumsum", "nancumsum", "diff", "ediff1d", "ptp"),
    *("std", "nanstd", "trace"),
) | {np.linalg.norm}

VARIANCES = _functions("var", "nanvar")

# The result has no unit
NO_UNIT = _functions(
    *("argmin", "argmax", "nanargmin", "nanargmax", "argsort", "shape", "ndim"),
    *("size", "iscomplexobj", "isrealobj"),
)

JOINS = _functions(
    *("concatenate", "stack", "vstack", "hstack", "dstack", "column_stack")
)

PRODUCTS = _functions("dot", "vdot", "inner", "outer", "cross")

INTEGRALS = _functions("trapezoid", "trapz")

COMPARISONS = _functions("isclose", "allclose", "array_equal")

UFUNC_SAME_UNIT = {np.rint, np.floor, np.ceil, np.trunc}
UFUNC_NO_UNIT = {np.isfinite, np.isnan, np.isinf, np.signbit}
UFUNC_EXTREMES = {np.maximum, np.minimum, np.fmax, np.fmin}
UFUNC_COMPARISONS = {
    np.equal,
    np.not_equal,
    np.less,
    np.less_equal,
    np.greater,
    np.greater_equal,
}
UFUNC_POWERS = {np.sqrt: 0.5, np.cbrt: 1 / 3, np.square: 2, np.reciprocal: -1}

# Only defined for numbers, which includes angles
UFUNC_DIMENSIONLESS = {
    *(np.sin, np.cos, np.tan, np.arcsin, np.arccos, np.arctan),
    *(np.sinh, np.cosh, np.tanh, np.arcsinh, np.arccosh, np.arctanh),
    *(np.exp, np.exp2, np.expm1, np.log, np.log2, np.log10, np.log1p),
}


def _reject_out(kwargs):
    if kwargs.get("out") is not None:
        raise TypeError("The out argument cannot be used with Measured objects")
    kwargs.pop("out", None)


def _reject_measured(Measured, function, arguments):
    if any(isinstance(argument, Measured) for argument in arguments):
        raise TypeError(
            "{0} only takes a Measured object as its first argument".format(
                function.__name__
            )
        )


def _to_measured(Measured, data, like):
    """Data as a Measured object, plain numbers only match dimensionless data"""
    operands = Measured._coerce(data, like)
    if operands is None:
        raise TypeError(
            "Cannot combine plain numbers with Measured objects in {0}".format(
                like.display_unit
            )
        )
    return operands[0]


def _summable(measured):
    """The value and unit of data in a unit that has no offset"""
    if not measured.SI and measured.misc_unit.is_linear():
        return measured.value, measured.misc_unit
    return measured.SI_value, measured.unit


def apply_ufunc(Measured, ufunc, method, inputs, kwargs):
    _reject_out(kwargs)
    if method == "reduce" and ufunc in (np.add, np.maximum, np.minimum):
        reduction = {np.add: np.sum, np.maximum: np.max, np.minimum: np.min}[ufunc]
        kwargs.setdefault("axis", 0)
        return apply_function(Measured, reduction, inputs, kwargs)
    if method != "__call__" or kwargs:
        return NotImplemented

    first = inputs[0]
    second = inputs[1] if len(inputs) == 2 else None
    if ufunc is np.add:
        return Measured._combine(first, second, ufunc, "addition")
    if ufunc is np.subtract:
        return Measured._combine(first, second, ufunc, "subtraction")
    if ufunc is np.multiply:
        if isinstance(first, Measured):
            return first.__mul__(second)
        return second.__rmul__(first)
    if ufunc is np.divide:
        if isinstance(first, Measured):
            return first.__truediv__(second)
        return second.__rtruediv__(first)
    if ufunc is np.power:
        if isinstance(first, Measured):
            return first.__pow__(second)
        return NotImplemented
    if ufunc is np.matmul:
        return _product(Measured, ufunc, first, second)
    if ufunc in UFUNC_COMPARISONS:
        return Measured._compare(first, second, ufunc)
    if ufunc in UFUNC_EXTREMES:
        first, second = _pair(Measured, first, second)
        if Measured._same_display_unit(first, second):
            return Measured(ufunc(first.value, second.value), first.display_unit)
        first_value, second_value, unit = _align(Measured, ufunc, first, second)
        return Measured(ufunc(first_value, second_value), unit)
    if ufunc is np.hypot:
        first, second = _pair(Measured, first, second)
        first_value, second_value, unit = _align(Measured, ufunc, first, second)
        return Measured(ufunc(first_value, second_value), unit)
    if ufunc is np.arctan2:
        first, second = _pair(Measured, first, second)
        first_value, second_value, unit = _align(Measured, ufunc, first, second)
        return Measured(ufunc(first_value, second_value), unit**0)

    if ufunc is np.negative:
        return -first
    if ufunc is np.positive:
        return +first
    if ufunc in (np.absolute, np.fabs):
        return abs(first)
    if ufunc in UFUNC_POWERS:
        return first ** UFUNC_POWERS[ufunc]
    if ufunc in UFUNC_SAME_UNIT:
        return Measured(ufunc(first.value), first.display_unit)
    if ufunc in UFUNC_NO_UNIT:
        return ufunc(first.value)
    if ufunc is np.sign:
        return ufunc(first.SI_value)
    if ufunc in UFUNC_DIMENSIONLESS:
        return Measured(ufunc(first._plain()), first.unit**0)
    return NotImplemented


def _pair(Measured, first, second):
    if not isinstance(first, Measured):
        first = _to_measured(Measured, first, second)
    return first, _to_measured(Measured, second, first)


def _align(Measured, function, first, second):
    return Measured._align(
        first,
        second,
        "Measured objects must have matching units for {0}".format(function.__name__),
    )


def _product(Measured, function, first, second, *args, **kwargs):
    unit = None
    values = []
    for factor in (first, second):
        if isinstance(factor, Measured):
            values.append(factor.SI_value)
            unit = factor.unit if unit is None else unit * factor.unit
        else:
            values.append(factor)
    return Measured(function(*values, *args, **kwargs), unit)


def _join(Measured, function, arrays, *args, **kwargs):
    arrays = list(arrays)
    like = next((i for i in arrays if isinstance(i, Measured)), None)
    _reject_measured(Measured, function, [*args, *kwargs.values()])
    unit = like.display_unit
    values = [
        Measured._value_in(_to_measured(Measured, array, like), unit)
        for array in arrays
    ]
    return Measured(function(values, *args, **kwargs), unit)


def _append(Measured, function, array, values, axis=None):
    if axis is None:
        array, values = np.ravel(array), np.ravel(values)
        axis = 0
    return _join(Measured, np.concatenate, (array, values), axis=axis)


def _linspace(Measured, function, start, stop, *args, **kwargs):
    start, stop = _pair(Measured, start, stop)
    unit = start.display_unit
    if kwargs.get("retstep") or len(args) > 2:
        raise TypeError("linspace of Measured objects cannot return the step")
    return Measured(
        function(start.value, Measured._value_in(stop, unit), *args, **kwargs), unit
    )


def _meshgrid(Measured, function, *axes, **kwargs):
    grids = function(
        *[i.value if isinstance(i, Measured) else i for i in axes], **kwargs
    )
    return [
        Measured(grid, axis.display_unit) if isinstance(axis, Measured) else grid
        for grid, axis in zip(grids, axes)
    ]


def _interp(Measured, function, x, xp, fp):
    if isinstance(x, Measured) or isinstance(xp, Measured):
        x, xp = _pair(Measured, x, xp)
        x, xp, _ = _align(Measured, function, x, xp)
    if isinstance(fp, Measured):
        return Measured(function(x, xp, fp.value), fp.display_unit)
    return function(x, xp, fp)


def _trapezoid(Measured, function, y, x=None, dx=1.0, axis=-1):
    unit = None
    values = []
    for factor in (y, x if x is not None else dx):
        if isinstance(factor, Measured):
            values.append(factor.SI_value)
            unit = factor.unit if unit is None else unit * factor.unit
        else:
            values.append(factor)
    spacing = {"dx": values[1]} if x is None else {"x": values[1]}
    return Measured(function(values[0], axis=axis, **spacing), unit)


def _gradient(Measured, function, data, *spacing, **kwargs):
    if len(spacing) > 1 or np.ndim(data) != 1:
        raise TypeError("gradient of Measured objects only supports 1D data")
    if isinstance(data, Measured):
        value, unit = _summable(data)
    else:
        value, unit = data, None
    if spacing and isinstance(spacing[0], Measured):
        spacing = spacing[0]
        if unit is None:
            unit = 1 / spacing.unit
        else:
            unit = data.unit / spacing.unit
            value = data.SI_value
        return Measured(function(value, spacing.SI_value, **kwargs), unit)
    return Measured(function(value, *spacing, **kwargs), unit)


def _where(Measured, function, condition, *choices):
    if len(choices) != 2 or isinstance(condition, Measured):
        raise TypeError("where needs a condition without a unit and two choices")
    first, second = _pair(Measured, *choices)
    unit = first.display_unit
    return Measured(
        function(condition, first.value, Measured._value_in(second, unit)), unit
    )


def _clip(Measured, function, data, *bounds, **kwargs):
    raise TypeError(
        "np.clip is not supported for Measured objects. Use np.minimum and np.maximum "
        "to limit values, or Measured.clip to drop values that are out of range"
    )


SPECIAL = {
    np.append: _append,
    np.linspace: _linspace,
    np.meshgrid: _meshgrid,
    np.interp: _interp,
    np.gradient: _gradient,
    np.where: _where,
    np.clip: _clip,
    **{function: _join for function in JOINS},
    **{function: _product for function in PRODUCTS},
    **{function: _trapezoid for function in INTEGRALS},
}


def apply_function(Measured, function, args, kwargs):
    kwargs = dict(kwargs)
    _reject_out(kwargs)
    if function in SPECIAL:
        return SPECIAL[function](Measured, function, *args, **kwargs)

    if function in COMPARISONS:
        first, second = _pair(Measured, *args[:2])
        if function is np.array_equal and not (first.unit == second.unit) > 0:
            return False
        first_value, second_value, unit = _align(Measured, function, first, second)
        if isinstance(kwargs.get("atol"), Measured):
            atol = kwargs["atol"]
            kwargs["atol"] = Measured._value_in(atol, unit)
        elif function is not np.array_equal and len(args) < 4:
            # NumPy's default of 1e-8 would depend on the unit
            kwargs.setdefault("atol", 0.0)
        return function(first_value, second_value, *args[2:], **kwargs)

    if len(args) == 0 or not isinstance(args[0], Measured):
        raise TypeError(
            "{0} needs a Measured object as its first argument".format(
                function.__name__
            )
        )
    data, *args = args
    _reject_measured(Measured, function, [*args, *kwargs.values()])
    if function in NO_UNIT:
        return function(data.value, *args, **kwargs)
    if function in SAME_UNIT:
        return Measured(function(data.value, *args, **kwargs), data.display_unit)
    if function in SUMS_AND_DIFFERENCES:
        value, unit = _summable(data)
        return Measured(function(value, *args, **kwargs), unit)
    if function in VARIANCES:
        return Measured(function(data.SI_value, *args, **kwargs), data.unit**2)
    raise TypeError(
        "{0} is not supported for Measured objects, use .value to run it on the "
        "numbers without their unit".format(function.__name__)
    )
