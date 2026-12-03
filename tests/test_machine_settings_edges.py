# =============================================================================
# HYDRA-UMC-ANOMALY-DETECTOR - tests/test_machine_settings_edges.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""What the description of a machine and the settings of the diagnosis refuse, and how a diagnosis reads a spectrum (synthetic signals only)."""
from __future__ import annotations

import numpy as np
import pytest

from hydra_umc_anomaly_detector.fft import Spectrum
from hydra_umc_anomaly_detector.machine import (
    BearingSpec,
    DiagnosisSettings,
    Machine,
    MachineError,
    characteristic_lines,
    diagnose,
    lines_summary,
    machine_names,
    message,
    parse_diagnosis_settings,
)

BEARING = {"name": "front", "balls": 9, "ballDiameter": 7.9, "pitchDiameter": 39.0}


def settings(**changes: object) -> dict[str, object]:
    return {"enabled": True, "machines": {"m": {"bearings": [BEARING]}}, **changes}


def test_a_complete_description_is_read_with_its_defaults() -> None:
    parsed = parse_diagnosis_settings(settings(machines={
        "pump": {"bearings": [{**BEARING, "contactAngleDeg": 15}], "belt": {"pulleyDiameter": 100, "length": 1200}, "gears": {"teeth": [20, 40], "shaftRatio": 2}},
        "fan": {"gears": {"teeth": [12]}},
    }))
    assert parsed.enabled and parsed.harmonics == 3 and parsed.tolerance_pct == 2.0 and parsed.peak_ratio == 5.0 and parsed.min_rpm == 30.0
    assert machine_names(parsed) == ["fan", "pump"]
    pump = parsed.machines["pump"]
    assert (pump.belt_pulley_diameter, pump.belt_length, pump.gear_teeth, pump.gear_shaft_ratio) == (100.0, 1200.0, (20, 40), 2.0)
    assert pump.bearings[0].contact_angle_deg == 15.0 and parsed.machines["fan"].gear_shaft_ratio == 1.0
    assert parse_diagnosis_settings(None) == DiagnosisSettings()


@pytest.mark.parametrize(
    "raw",
    [
        [], "on", 5,
        {"unknown": 1},
        {"enabled": "yes"}, {"enabled": 1},
        {"enabled": True, "machines": {}},  # enabled without a machine
        {"harmonics": 0}, {"harmonics": 11}, {"harmonics": True}, {"harmonics": 2.5},
        {"machines": []}, {"machines": {f"m{n}": {"bearings": [BEARING]} for n in range(65)}},
        {"machines": {"m": "x"}}, {"machines": {"m": {}}}, {"machines": {"m": {"bearings": [], "x": 1}}},
        {"machines": {"m": {"bearings": "x"}}}, {"machines": {"m": {"bearings": [BEARING] * 17}}},
        {"machines": {"m": {"bearings": ["x"]}}},
        {"machines": {"m": {"bearings": [{**BEARING, "extra": 1}]}}},
        {"machines": {"m": {"bearings": [{**BEARING, "name": ""}]}}}, {"machines": {"m": {"bearings": [{**BEARING, "name": "x" * 65}]}}},
        {"machines": {"m": {"bearings": [{**BEARING, "name": 5}]}}},
        {"machines": {"m": {"bearings": [{**BEARING, "balls": 2}]}}}, {"machines": {"m": {"bearings": [{**BEARING, "balls": 65}]}}},
        {"machines": {"m": {"bearings": [{**BEARING, "balls": True}]}}}, {"machines": {"m": {"bearings": [{**BEARING, "balls": 9.0}]}}},
        {"machines": {"m": {"bearings": [{**BEARING, "ballDiameter": 0}]}}}, {"machines": {"m": {"bearings": [{**BEARING, "ballDiameter": None}]}}},
        {"machines": {"m": {"bearings": [{**BEARING, "ballDiameter": 40}]}}},  # not smaller than the pitch
        {"machines": {"m": {"bearings": [{**BEARING, "ballDiameter": 39}]}}},
        {"machines": {"m": {"bearings": [{**BEARING, "contactAngleDeg": 61}]}}}, {"machines": {"m": {"bearings": [{**BEARING, "contactAngleDeg": -1}]}}},
        {"machines": {"m": {"belt": {"pulleyDiameter": 100}}}}, {"machines": {"m": {"belt": {"pulleyDiameter": 100, "length": 0}}}},
        {"machines": {"m": {"belt": {"pulleyDiameter": 100, "length": 10, "x": 1}}}}, {"machines": {"m": {"belt": "x"}}},
        {"machines": {"m": {"gears": {"teeth": []}}}}, {"machines": {"m": {"gears": {"teeth": [1]}}}}, {"machines": {"m": {"gears": {"teeth": [1001]}}}},
        {"machines": {"m": {"gears": {"teeth": [True]}}}}, {"machines": {"m": {"gears": {"teeth": [4.0]}}}}, {"machines": {"m": {"gears": {"teeth": [4] * 17}}}},
        {"machines": {"m": {"gears": {"teeth": [4], "shaftRatio": 0}}}}, {"machines": {"m": {"gears": {"teeth": [4], "shaftRatio": 1001}}}},
        {"machines": {"m": {"gears": {"teeth": [4], "x": 1}}}}, {"machines": {"m": {"gears": []}}},
    ],
)
def test_a_description_that_is_not_one_is_refused_with_a_machine_error(raw: object) -> None:
    with pytest.raises(MachineError):
        parse_diagnosis_settings(raw if isinstance(raw, (list, str, int)) else {"machines": {"m": {"bearings": [BEARING]}}, **raw})  # type: ignore[arg-type]


@pytest.mark.parametrize("name", ["tolerancePct", "peakRatio", "minRpm"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1, 0, True, "5", None, 10**400, -(10**400), 1e308 * 10])
def test_a_number_that_is_not_a_usable_number_is_refused_not_a_crash(name: str, value: object) -> None:
    with pytest.raises(MachineError):
        parse_diagnosis_settings(settings(**{name: value}))


def test_a_number_beyond_the_range_of_a_float_in_a_machine_is_refused_too() -> None:
    with pytest.raises(MachineError):
        parse_diagnosis_settings(settings(machines={"m": {"belt": {"pulleyDiameter": 10**400, "length": 5}}}))
    with pytest.raises(MachineError):
        parse_diagnosis_settings(settings(machines={"m": {"bearings": [{**BEARING, "pitchDiameter": 10**400}]}}))


@pytest.mark.parametrize(("name", "low", "high"), [("tolerancePct", 0.1, 20.0), ("peakRatio", 1.5, 1000.0), ("minRpm", 1.0, 1e6)])
def test_the_limits_of_a_number_are_inclusive(name: str, low: float, high: float) -> None:
    assert getattr(parse_diagnosis_settings(settings(**{name: low})), {"tolerancePct": "tolerance_pct", "peakRatio": "peak_ratio", "minRpm": "min_rpm"}[name]) == low
    assert getattr(parse_diagnosis_settings(settings(**{name: high})), {"tolerancePct": "tolerance_pct", "peakRatio": "peak_ratio", "minRpm": "min_rpm"}[name]) == high
    for outside in (low / 2, high * 2):
        with pytest.raises(MachineError):
            parse_diagnosis_settings(settings(**{name: outside}))


def test_the_lines_of_a_machine_are_listed_in_orders_and_in_hertz() -> None:
    machine = Machine("m", (BearingSpec("b", 8, 10.0, 40.0),), belt_pulley_diameter=50.0, belt_length=500.0, gear_teeth=(10, 20), gear_shaft_ratio=2.0)
    lines = {(ln.code, ln.name): ln.order for ln in characteristic_lines(machine)}
    assert lines[("shaft", "")] == 1.0 and lines[("gear_mesh", "10")] == 20.0 and lines[("gear_mesh", "20")] == 40.0
    assert lines[("belt", "")] == pytest.approx(np.pi * 50.0 / 500.0)
    assert lines[("bpfo", "b")] == pytest.approx(4.0 * (1 - 0.25)) and lines[("bpfi", "b")] == pytest.approx(4.0 * 1.25)
    assert [ln.code for ln in characteristic_lines(machine, include_shaft=False)][0] != "shaft"
    assert {row["code"]: row["hz"] for row in lines_summary(Machine("s"), 120.0)} == {"shaft": 2.0}
    assert characteristic_lines(Machine("belt-without-length", belt_pulley_diameter=50.0)) == characteristic_lines(Machine("x"))


def test_the_text_of_a_finding_exists_in_the_eight_languages_and_an_unknown_one_is_refused() -> None:
    for lang in ("en", "es", "de", "fr", "it", "ja", "zh", "pt"):
        assert message("bpfo", lang, "front")
    with pytest.raises(MachineError):
        message("bpfo", "xx")


def spectrum_with(peaks: dict[float, float], top: float = 400.0, step: float = 0.5) -> Spectrum:
    freqs = np.arange(step, top, step)
    mags = np.ones_like(freqs)
    for hertz, height in peaks.items():
        mags[int(round(hertz / step)) - 1] = height
    return Spectrum(freqs=freqs, magnitudes=mags)


def test_a_peak_at_a_characteristic_frequency_is_found_and_two_harmonics_give_high_confidence() -> None:
    machine = Machine("m", (BearingSpec("front", 9, 7.9, 39.0),))
    fixed = parse_diagnosis_settings(settings())
    bpfo = [ln for ln in characteristic_lines(machine) if ln.code == "bpfo"][0].order
    hertz = bpfo * 1800 / 60.0
    one = diagnose(spectrum_with({round(hertz * 2) / 2: 40.0}), 1800, machine, fixed)
    assert [(f["code"], f["confidence"]) for f in one["findings"]] == [("bpfo", "low")]  # type: ignore[index]
    two = diagnose(spectrum_with({round(hertz * 2) / 2: 40.0, round(hertz * 4) / 2: 60.0}), 1800, machine, fixed)
    assert [(f["code"], f["confidence"]) for f in two["findings"]] == [("bpfo", "high")]  # type: ignore[index]
    assert two["summary"] == two["findings"][0]["message"] and two["axis"] == "hz" and two["rpm"] == 1800.0  # type: ignore[index]
    assert diagnose(spectrum_with({}), 1800, machine, fixed)["findings"] == []
    assert "no peak" in diagnose(spectrum_with({}), 1800, machine, fixed)["summary"]  # type: ignore[operator]
    assert "ningún pico" in diagnose(spectrum_with({}), 1800, machine, fixed, lang="es")["summary"]  # type: ignore[operator]


def test_a_peak_that_is_too_small_or_beyond_the_spectrum_is_not_a_finding() -> None:
    machine = Machine("m", ())
    fixed = DiagnosisSettings(enabled=True, machines={"m": machine})
    assert diagnose(spectrum_with({30.0: 4.9}), 1800, machine, fixed)["findings"] == []  # below five times the median
    assert [f["code"] for f in diagnose(spectrum_with({30.0: 5.0}), 1800, machine, fixed)["findings"]] == ["shaft"]  # type: ignore[union-attr]
    assert diagnose(spectrum_with({}, top=20.0), 1800, machine, fixed)["findings"] == []


def test_the_speed_the_language_and_the_spectrum_are_checked() -> None:
    machine = Machine("m", ())
    fixed = DiagnosisSettings(enabled=True, machines={"m": machine})
    good = spectrum_with({30.0: 50.0})
    for rpm in (float("nan"), float("inf"), 29.9, True, "1800", None, 10**400):
        with pytest.raises(MachineError):
            diagnose(good, rpm, machine, fixed)  # type: ignore[arg-type]
    with pytest.raises(MachineError):
        diagnose(good, 1800, machine, fixed, lang="xx")
    with pytest.raises(MachineError, match="too short"):
        diagnose(Spectrum(freqs=np.array([1.0, 2.0, 3.0]), magnitudes=np.ones(3)), 1800, machine, fixed)
    with pytest.raises(MachineError, match="no energy"):
        diagnose(Spectrum(freqs=np.arange(1.0, 9.0), magnitudes=np.zeros(8)), 1800, machine, fixed)


def test_a_median_of_zero_falls_back_to_the_mean_of_the_spectrum() -> None:
    machine = Machine("m", ())
    fixed = DiagnosisSettings(enabled=True, machines={"m": machine})
    freqs = np.arange(0.5, 100.0, 0.5)
    mags = np.zeros_like(freqs)
    mags[59] = 10.0  # 30 Hz; the median is zero, the mean is small, so the peak stands out
    assert [f["code"] for f in diagnose(Spectrum(freqs, mags), 1800, machine, fixed)["findings"]] == ["shaft"]  # type: ignore[union-attr]


def test_on_an_order_axis_the_speed_only_labels_the_answer() -> None:
    machine = Machine("m", ())
    fixed = DiagnosisSettings(enabled=True, machines={"m": machine})
    orders = spectrum_with({1.0: 50.0}, top=20.0, step=0.01)
    answer = diagnose(orders, 600, machine, fixed, order_axis=True)
    assert answer["axis"] == "orders" and [f["code"] for f in answer["findings"]] == ["shaft"]  # type: ignore[union-attr]
    assert answer["findings"][0]["expectedHz"] == pytest.approx(10.0)  # type: ignore[index]


def test_an_integer_too_large_for_a_float_is_refused_in_every_settings_block_not_a_crash() -> None:
    from hydra_umc_anomaly_detector.finite import is_finite
    from hydra_umc_anomaly_detector.orders import OrderError, parse_order_settings
    from hydra_umc_anomaly_detector.robust import RobustError, RobustSettings

    assert is_finite(1) and is_finite(1.5) and not is_finite(float("nan")) and not is_finite(float("inf")) and not is_finite(10**400)
    with pytest.raises(OrderError):
        parse_order_settings({"minRpm": 10**400})
    with pytest.raises(RobustError):
        RobustSettings(quantile=10**400)
    from hydra_umc_anomaly_detector.orders import resample_by_angle

    with pytest.raises(OrderError):
        resample_by_angle(np.ones(64), 10**400, 1800.0)
