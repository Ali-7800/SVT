import re
from pathlib import Path

import matplotlib
import numpy as np
import pytest

from svt import SI, MatplotlibFigure, Measured, MiscUnit, MiscUnits, Unit

matplotlib.use("Agg")

CELSIUS = MiscUnits.celsius()
FAHRENHEIT = MiscUnits.fahrenheit()
INCH = MiscUnits.inch()
MM = SI.m("m")


def array(values, unit):
    return Measured(np.array(values, dtype=float), unit)


def assert_measured(measured, value, unit):
    """The value is in exactly this unit, without a conversion"""
    assert isinstance(measured, Measured)
    assert str(measured.display_unit) == str(unit)
    assert measured.display_unit == unit and (measured.unit == unit) == 1
    np.testing.assert_allclose(measured.value, value, rtol=1e-12)


# Units


@pytest.mark.parametrize(
    "product, named",
    [
        (SI.V() / SI.A(), SI.ohm()),
        (1 / SI.ohm(), SI.S()),
        (SI.C() / SI.V(), SI.F()),
        (SI.V() * SI.s(), SI.Wb()),
        (SI.Wb() / SI.m() ** 2, SI.T()),
        (SI.Wb() / SI.A(), SI.H()),
        (SI.J() / SI.Kg(), SI.Gy()),
        (SI.J() / SI.s(), SI.W()),
        (SI.N("k") * MM, SI.J()),
        (SI.N() / MM**2, SI.Pa("M")),
        (SI.lm() / SI.m() ** 2, SI.lx()),
        (SI.mol() / SI.s(), SI.kat()),
    ],
)
def test_derived_units_match_their_definition(product, named):
    assert (product == named) == 1


@pytest.mark.parametrize(
    "unit, label",
    [
        (MM**2, "$mm^2$"),
        (SI.m("c") ** 3, "$cm^3$"),
        (1 / MM, "$1/mm$"),
        (SI.Kg() / SI.m() ** 3, "$kg/m^3$"),
        (SI.m("k") * SI.m("c"), "$10^{1}*m^2$"),
        (MM / SI.m(), "$10^{-3}$"),
        (SI.Pa("M"), "$MPa$"),
        (MiscUnits.pound_force() / INCH**2, "$lbf/in^2$"),
    ],
)
def test_labels_attach_the_prefix_to_the_powered_symbol(unit, label):
    assert unit.plot_symbol() == label


def test_repeated_symbols_cancel_completely():
    assert (SI.m() ** 5 / SI.m() ** 3 == SI.m() ** 2) == 1
    assert (SI.m() / SI.m()).is_dimensionless()


def test_unit_powers():
    assert (MM**-2 == 1 / MM**2) == 1
    assert ((SI.J() / SI.Kg()) ** 0.5 == SI.m() / SI.s()) == 1
    with pytest.raises(ValueError, match="fractional power"):
        SI.m() ** 0.5


def test_unit_lists_are_not_changed():
    numerator, denominator = ["m", "s"], ["s"]
    Unit.Symbol(numerator, denominator)
    assert (numerator, denominator) == (["m", "s"], ["s"])


@pytest.mark.parametrize("name", vars(MiscUnits))
def test_misc_units_convert_back(name):
    if name.startswith("__"):
        return
    unit = getattr(MiscUnits, name)()
    assert unit.convert_from_SI(unit.convert_to_SI(12.5)) == pytest.approx(12.5)
    assert unit.is_linear() == (name not in ("celsius", "fahrenheit"))


def test_misc_units_combine():
    pressure = Measured(1.0, MiscUnits.pound_force() / INCH**2)
    assert np.isclose(pressure, Measured(1.0, MiscUnits.psi()))
    speed = Measured(36.0, SI.m("k") / MiscUnits.hour())
    assert_measured(speed.to(SI.m() / SI.s()), 10.0, SI.m() / SI.s())
    with pytest.raises(ValueError, match="multiple"):
        CELSIUS * SI.m()


# Unit collections


def test_collections_look_up_units_by_name_and_dimension():
    assert str(SI()["Pa"]) == str(SI()["mass/(time*time*length)"]) == "Pa"
    assert str(SI()["1/time"]) == "Hz"
    assert str(MiscUnits()["temperature"]) == "°C"


def test_custom_system_converts_any_quantity():
    lab = Unit.Collection(MM, SI.Pa("M"), MiscUnits.minute(), CELSIUS)
    assert_measured(Measured(2.0, SI.m()).to(lab), 2000.0, MM)
    assert_measured(Measured(2.0, SI.m() ** 2).to(lab), 2e6, MM**2)
    stress = Measured(6.0, SI.N()) / Measured(2.0, MM**2)
    assert_measured(stress.to(lab), 3.0, SI.Pa("M"))
    speed = Measured(1.0, SI.m() / SI.s()).to(lab)
    assert_measured(speed, 60000.0, MM / MiscUnits.minute())
    # °C has an offset, so it is not used inside of other units
    conductivity = Measured(1.0, SI.W() / SI.m() / SI.K())
    assert "K" in str(conductivity.to(lab).display_unit)
    assert np.isclose(conductivity.to(lab), conductivity)
    # nothing in the collection is related to a mass
    assert_measured(Measured(2.0, SI.Kg()).to(lab), 2.0, SI.Kg())


def test_the_order_of_dimensions_does_not_matter():
    work = Measured(2.0, SI.N()) * Measured(3.0, MM)
    work.match_unit_to(SI())
    assert_measured(work, 0.006, SI.J())


def test_replacing_a_collection_unit():
    units = Unit.Collection(SI.m("c"))
    units.append(MM)
    assert str(units) == "{'length': 'mm'}"
    units["length"] = INCH
    assert str(units) == "{'length': 'in'}"


# Measured arrays


def test_creating_data_does_not_change_the_unit():
    unit = SI.m("k") * SI.m("c")  # 10 m^2, which no prefix can write
    assert Measured(5.0, unit) == Measured(5.0, unit) == Measured(50.0, SI.m() ** 2)
    assert_measured(Measured(5.0, SI.m("c") ** 2), 5.0, SI.m("c") ** 2)


def test_data_is_not_shared():
    values = np.array([1, 2])
    data = Measured(values, CELSIUS)
    copy = data.copy()
    data[0] = 2.5
    assert data.value[0] == 2.5
    assert values[0] == copy.value[0] == 1


@pytest.mark.parametrize(
    "value, start, target, expected",
    [
        (25.4, MM, INCH, 1.0),
        (1.0, INCH, SI.m("c"), 2.54),
        (12.0, INCH, MiscUnits.foot(), 1.0),
        (212.0, FAHRENHEIT, CELSIUS, 100.0),
        (300.0, SI.K("m"), CELSIUS, -272.85),
        (1.0, SI.N("k") / MM**2, SI.Pa("G"), 1.0),
        (180.0, MiscUnits.degree(), SI.rad(), np.pi),
    ],
)
def test_conversion(value, start, target, expected):
    data = array([value, value], start)
    assert_measured(data.to(target), [expected, expected], target)
    assert_measured(data, [value, value], start)
    data.match_unit_to(target)
    assert_measured(data, [expected, expected], target)


def test_conversion_to_other_data_and_prefix():
    assert_measured(Measured(1.0, INCH).to(Measured(3.0, MM)), 25.4, MM)
    assert_measured(Measured(5.0, SI.m()).convert_to("m"), 5000.0, MM)
    with pytest.raises(ValueError, match="do not match"):
        Measured(1.0, SI.m()).to(SI.s())


def test_mixed_unit_arithmetic():
    total = array([1, 2], SI.m()) + array([1, 2], MM) - array([1, 1], INCH)
    np.testing.assert_allclose(total.to(SI.m()).value, [0.9756, 1.9766])
    mixed = Measured(1.0, MiscUnits.foot()) + Measured(6.0, INCH)
    assert_measured(mixed.to(INCH), 18.0, INCH)
    assert_measured(Measured(1.0, INCH) + Measured(2.0, INCH), 3.0, INCH)
    assert_measured(sum([Measured(1.0, INCH)] * 3), 3.0, INCH)
    with pytest.raises(ValueError):
        Measured(1.0, SI.m()) + Measured(1.0, SI.s())
    with pytest.raises(TypeError):
        Measured(1.0, SI.m()) + 1


def test_temperature_differences_are_in_kelvin():
    warm, cold = Measured(30.0, CELSIUS), Measured(50.0, FAHRENHEIT)
    assert_measured(warm - cold, 20.0, SI.K())
    assert_measured(warm - Measured(10.0, CELSIUS), 20.0, SI.K())
    assert_measured(((warm + cold) / 2).to(CELSIUS), 20.0, CELSIUS)
    assert_measured(np.mean(array([10, 30], CELSIUS)), 20.0, CELSIUS)
    assert_measured(np.std(array([10, 30], CELSIUS)), 10.0, SI.K())
    assert_measured(np.diff(array([50, 68], FAHRENHEIT)), [10.0], SI.K())


def test_dimensionless_data_mixes_with_numbers():
    ratio = Measured(5.0, MM) / Measured(1.0, SI.m())
    assert_measured(1 - ratio, 0.995, SI.dimensionless())
    assert float(ratio) == 0.005
    decay = np.exp(-array([0, 60], SI.s()) / Measured(1.0, MiscUnits.minute()))
    np.testing.assert_allclose(decay.value, [1, np.exp(-1)])
    assert np.isclose(np.sin(Measured(90.0, MiscUnits.degree())), 1.0)
    with pytest.raises(ValueError, match="dimensionless"):
        np.exp(Measured(1.0, SI.m()))


def test_multiplying_with_plain_arrays():
    factors = np.array([1.0, 2.0])
    for product in (factors * Measured(3.0, INCH), Measured(3.0, INCH) * factors):
        assert_measured(product, [3, 6], INCH)
    assert_measured(np.float64(2) * Measured(3.0, MM), 6.0, MM)
    assert_measured(factors / Measured(2.0, SI.s()), [0.5, 1], 1 / SI.s())
    assert_measured(1 / Measured(1.0, INCH), 1 / 0.0254, 1 / SI.m())


def test_powers():
    data = array([1, 4], MM**2)
    assert_measured(data**0.5, [1, 2], MM)
    assert_measured(np.sqrt(data), [1, 2], MM)
    assert_measured(data**-1, [1, 0.25], 1 / MM**2)
    assert_measured(Measured(2.0, INCH) ** 2, 0.0508**2, SI.m() ** 2)


def test_comparisons():
    lengths = array([1, 30], MM)
    np.testing.assert_array_equal(lengths > Measured(1.0, INCH), [False, True])
    np.testing.assert_array_equal(lengths != array([1, 2], MM), [False, True])
    assert np.allclose(lengths, array([0.001, 0.03], SI.m()))
    assert not np.isclose(Measured(1.0, SI.m("n")), Measured(2.0, SI.m("n")))
    assert (Measured(1.0, SI.m()) == 1) is False


def test_numpy_functions():
    data = array([3, 1, 2], INCH)
    assert_measured(np.sort(data), [1, 2, 3], INCH)
    assert_measured(np.sum(data), 6.0, INCH)
    assert_measured(np.add.reduce(data), 6.0, INCH)
    assert_measured(np.maximum(data, Measured(2.0, INCH)), [3, 2, 2], INCH)
    assert_measured(np.var(array([1, 3], MM)), 1.0, MM**2)
    assert np.argmax(data) == 0
    joined = np.concatenate([array([1], SI.m()), array([1], MM), array([1], INCH)])
    assert_measured(joined, [1, 0.001, 0.0254], SI.m())
    line = np.linspace(Measured(0.0, MM), Measured(1.0, SI.m("c")), 3)
    assert_measured(line, [0, 5, 10], MM)
    x, y = array([0, 1], SI.s("m")), array([2, 4], SI.N())
    assert_measured(np.interp(Measured(5e-4, SI.s()), x, y), 3.0, SI.N())
    integrate = getattr(np, "trapezoid", None) or np.trapz  # renamed in NumPy 2
    assert np.isclose(integrate(y, x), Measured(0.003, SI.N() * SI.s()))
    assert np.allclose(np.gradient(y, x), Measured(2000.0, SI.N() / SI.s()))
    where = np.where([True, False], array([1, 1], SI.m()), Measured(5.0, MM))
    assert_measured(where, [1, 0.005], SI.m())


def test_units_are_never_dropped_silently():
    data = array([1, 2], MM)
    with pytest.raises(TypeError, match="unit"):
        np.asarray(data)
    with pytest.raises(TypeError, match="unit"):
        np.array([Measured(1.0, MM), Measured(1.0, SI.m())])
    with pytest.raises(TypeError, match="not supported"):
        np.fft.fft(data)
    with pytest.raises(TypeError):
        np.concatenate([data, np.array([1.0])])


def test_array_joins_mixed_units():
    joined = Measured.array([Measured(1.0, INCH), Measured(1.0, SI.m("c")), 5], MM)
    assert_measured(joined, [25.4, 10, 5], MM)


@pytest.mark.parametrize("unit", [MM, INCH])
def test_editing_in_place(unit):
    data = array([1, 2], unit)
    data.scale(3)
    assert_measured(data, [3, 6], unit)
    data[0] = Measured(0.0254, SI.m())
    data[1] = 7
    data.append(8)
    data.append(Measured(0.0254, SI.m()))
    first = Measured(1.0, INCH).to(unit).value
    assert_measured(data, [first, 7, 8, first], unit)
    assert np.allclose(data, Measured(data.value, unit))
    data.vstack(array([1, 1, 1, 1], unit))
    assert data.shape == (2, 4)


def test_clip():
    data = array([1, 2, 3], SI.m("c"))
    assert_measured(data.clip(1.5), [2, 3], SI.m("c"))
    assert_measured(data.clip(max_value=Measured(1.0, INCH)), [1, 2], SI.m("c"))


# Measured collections


def heating_curve(hours, temperatures):
    return Measured.Curve(
        x=array(hours, MiscUnits.hour()), y=array(temperatures, CELSIUS)
    )


def test_converting_a_dataset():
    curve = heating_curve([0, 1], [10, 20])
    lab = Unit.Collection(MiscUnits.minute(), FAHRENHEIT)
    other = Measured.Curve(array([1, 2], MiscUnits.minute()), array([3, 4], FAHRENHEIT))
    for target in (lab, other):
        converted = curve.to(target)
        assert isinstance(converted, Measured.Curve)
        assert_measured(converted.x, [0, 60], MiscUnits.minute())
        assert_measured(converted.y, [50, 68], FAHRENHEIT)
    assert_measured(curve.x, [0, 1], MiscUnits.hour())
    only_x = curve.to(x=SI.s())
    assert_measured(only_x.x, [0, 3600], SI.s())
    assert_measured(only_x.y, [10, 20], CELSIUS)
    with pytest.raises(ValueError):
        curve.to(z=SI.s())


def test_collections_act_like_tuples():
    point = Measured.Point(Measured(1.0, MM), Measured(2.0, SI.s()))
    x, y = point
    assert x is point.x is point[0] is point["x"] and y is point[-1]
    collection = Measured.Collection(a=x)
    collection.append(a=y)
    assert len(collection) == 1
    with pytest.raises(ValueError, match="name"):
        collection.append(keys=x)


def test_interpolation_keeps_units():
    curve = heating_curve([0, 1], [10, 20])
    new_x = array([0, 30], MiscUnits.minute())
    result = Measured.Curve.interpolate_based_on_new_x(curve, new_x)
    assert_measured(result.y, [10, 15], CELSIUS)
    assert_measured(new_x, [0, 30], MiscUnits.minute())


def test_curves_in_different_units_compare():
    celsius = heating_curve([0, 1, 2], [10, 20, 30])
    fahrenheit = Measured.Curve(
        array([0, 3600, 7200], SI.s()), array([68, 68, 68], FAHRENHEIT)
    )
    lower = Measured.Curve.min(celsius, fahrenheit)
    upper = Measured.Curve.max(celsius, fahrenheit)
    assert_measured(lower.x, [0, 3600, 7200], SI.s())
    np.testing.assert_allclose(lower.y.to(CELSIUS).value, [10, 20, 20])
    np.testing.assert_allclose(upper.y.to(CELSIUS).value, [20, 20, 30])
    same_unit = Measured.Curve.min(celsius, celsius)
    assert_measured(same_unit.y, [10, 20, 30], CELSIUS)


def test_common_axis():
    first = Measured.Curve(array([0, 0.1, 0.3], SI.m()), array([1, 2, 3], SI.N()))
    second = Measured.Curve(array([100, 200, 300], MM), array([4, 5, 6], SI.N()))
    common = Measured.Curve.find_common_axis(first, second)
    np.testing.assert_allclose(common.to(MM).value, [100, 200, 300])
    # each axis uses its own range
    common = Measured.Curve.find_common_axis(
        first, Measured.Curve(second.x, array([2, 2.5, 9], SI.N())), "y"
    )
    np.testing.assert_allclose(common.value, [2, 2.5, 3])


def test_surface_shapes():
    grid = array(np.zeros((2, 3)), SI.m())
    with pytest.raises(ValueError, match="same shape"):
        Measured.Surface(grid, array(np.zeros((3, 2)), SI.m()))
    surface = Measured.Surface(array([1, 2, 3], MM), array([1, 2], SI.s()), grid)
    assert surface.shape == surface.x.shape == surface.y.shape == (2, 3)
    assert_measured(surface.x[0], [1, 2, 3], MM)


def test_saving(tmp_path):
    curve = heating_curve([0, 1], [10, 20])
    curve.save_to("curve", str(tmp_path) + "/")
    loaded = Measured.Collection.load(tmp_path / "curve.dat")
    assert_measured(loaded.y.to(FAHRENHEIT), [50, 68], FAHRENHEIT)
    assert_measured(loaded.x.to(MiscUnits.minute()), [0, 60], MiscUnits.minute())


def test_plotting_curves_in_mixed_units():
    import matplotlib.pyplot as plt

    plt.close("all")
    figure = MatplotlibFigure(x_unit=MiscUnits.minute(), y_unit=FAHRENHEIT)
    curves = [
        heating_curve([0, 1], [10, 20]),
        Measured.Curve(array([0, 3600], SI.s()), array([293.15, 283.15], SI.K())),
    ]
    figure.plotCurvesAsShadedRegion(curves, "range")
    lower, upper = plt.gca().get_lines()
    np.testing.assert_allclose(lower.get_xdata(), [0, 60])
    np.testing.assert_allclose(lower.get_ydata(), [50, 50])
    np.testing.assert_allclose(upper.get_ydata(), [68, 68])
    plt.close("all")


def test_readme_examples():
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8")
    section = readme.split("### Data with units")[1].split("\n### ")[0]
    names = {}
    for block in re.findall("```python\n(.*?)```", section, re.DOTALL):
        exec(block, names)
    assert_measured(names["stress"].to(SI.Pa("M")), [40, 80, 120], SI.Pa("M"))
    assert_measured(names["curve"].to(names["lab"]).y, [20, 30, 40], CELSIUS)


def test_custom_misc_unit_from_functions():
    unit = MiscUnit(Unit.Symbol(["dB"]), SI.W(), lambda x: 10 ** (x / 10), None)
    assert not unit.is_linear()
