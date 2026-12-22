# =============================================================================
# HYDRA-UMC-ANOMALY-DETECTOR - tests/test_orders_edges.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Edge cases of order tracking: NaN, booleans, values that are not objects, and the limits."""
from __future__ import annotations

import numpy as np
import pytest

from hydra_umc_anomaly_detector.orders import (
    MAX_REVOLUTIONS,
    MIN_REVOLUTIONS,
    OrderError,
    OrderSettings,
    max_clean_order,
    order_spectrum,
    parse_order_settings,
    resample_by_angle,
)

FS = 1000.0
SIGNAL = np.sin(np.linspace(0.0, 40.0, 1000))


@pytest.mark.parametrize("raw", [[], "on", 5, 1.5, True, ("enabled",)])
def test_settings_that_are_not_an_object_are_refused(raw: object) -> None:
    with pytest.raises(OrderError, match="must be an object"):
        parse_order_settings(raw)


def test_no_settings_means_the_defaults() -> None:
    assert parse_order_settings(None) == OrderSettings()
    assert parse_order_settings({}) == OrderSettings()


def test_unknown_keys_are_listed_sorted() -> None:
    with pytest.raises(OrderError, match="zeta"):
        parse_order_settings({"zeta": 1, "alpha": 2})
    with pytest.raises(OrderError, match="alpha, zeta"):
        parse_order_settings({"zeta": 1, "alpha": 2})


@pytest.mark.parametrize("value", [1, 0, "true", None, 1.0])
def test_enabled_must_be_a_real_boolean(value: object) -> None:
    with pytest.raises(OrderError, match="enabled"):
        parse_order_settings({"enabled": value})


@pytest.mark.parametrize("value", [True, False, 7.5, "64", None, 7, 4097, -64, float("nan")])
def test_samples_per_rev_must_be_an_integer_in_range(value: object) -> None:
    with pytest.raises(OrderError, match="samplesPerRev"):
        parse_order_settings({"samplesPerRev": value})


@pytest.mark.parametrize("value", [8, 4096])
def test_samples_per_rev_limits_are_accepted(value: int) -> None:
    assert parse_order_settings({"samplesPerRev": value}).samples_per_rev == value


@pytest.mark.parametrize("value", [True, False, 1, -1, MAX_REVOLUTIONS + 1, 2.0, "3", float("nan")])
def test_revolutions_refuses_bool_float_and_out_of_range(value: object) -> None:
    with pytest.raises(OrderError, match="revolutions"):
        parse_order_settings({"revolutions": value})


@pytest.mark.parametrize("value", [0, MIN_REVOLUTIONS, MAX_REVOLUTIONS])
def test_revolutions_limits_are_accepted(value: int) -> None:
    assert parse_order_settings({"revolutions": value}).revolutions == value


@pytest.mark.parametrize("value", [True, False, 0, -5, 0.0, float("nan"), float("inf"), "30", None, [30]])
def test_min_rpm_must_be_a_positive_finite_number(value: object) -> None:
    with pytest.raises(OrderError, match="minRpm"):
        parse_order_settings({"minRpm": value})


def test_min_rpm_integer_becomes_a_float() -> None:
    assert parse_order_settings({"minRpm": 45}).min_rpm == 45.0
    assert isinstance(parse_order_settings({"minRpm": 45}).min_rpm, float)


@pytest.mark.parametrize(("rate", "rpm"), [(0.0, 100.0), (-1.0, 100.0), (100.0, 0.0), (100.0, -3.0)])
def test_max_clean_order_refuses_non_positive_values(rate: float, rpm: float) -> None:
    with pytest.raises(OrderError, match="must be positive"):
        max_clean_order(rate, rpm)


def test_max_clean_order_is_the_nyquist_order() -> None:
    assert max_clean_order(1000.0, 600.0) == pytest.approx(50.0)


@pytest.mark.parametrize("rpm", [["a", "b"], [[1.0, 2.0]], "fast", object()])
def test_rpm_that_is_not_numbers_is_refused(rpm: object) -> None:
    with pytest.raises(OrderError, match="rpm must be"):
        resample_by_angle(SIGNAL, FS, rpm)  # type: ignore[arg-type]


def test_rpm_with_the_wrong_length_or_shape_is_refused() -> None:
    with pytest.raises(OrderError, match="one number per sample"):
        resample_by_angle(SIGNAL, FS, np.full(10, 600.0))
    with pytest.raises(OrderError, match="one number per sample"):
        resample_by_angle(SIGNAL, FS, np.full((len(SIGNAL), 2), 600.0))


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_rpm_is_refused(bad: float) -> None:
    speed = np.full(len(SIGNAL), 600.0)
    speed[10] = bad
    with pytest.raises(OrderError, match="finite"):
        resample_by_angle(SIGNAL, FS, speed)
    with pytest.raises(OrderError, match="finite"):
        resample_by_angle(SIGNAL, FS, bad)


def test_a_boolean_rpm_is_not_a_scalar_speed() -> None:
    # True is not one revolution per minute: it is not taken as the scalar speed, so it cannot match one number per sample
    with pytest.raises(OrderError, match="rpm must be"):
        resample_by_angle(SIGNAL, FS, True)  # type: ignore[arg-type]


def test_rpm_below_the_minimum_is_refused_even_for_one_sample() -> None:
    speed = np.full(len(SIGNAL), 600.0)
    speed[500] = 29.9
    with pytest.raises(OrderError, match="at least 30"):
        resample_by_angle(SIGNAL, FS, speed)
    assert len(resample_by_angle(SIGNAL, FS, 30.0 * 20, min_rpm=30.0)) > 0
    with pytest.raises(OrderError, match="at least 30"):
        resample_by_angle(SIGNAL, FS, 29.999)


@pytest.mark.parametrize("data", [np.array([1.0]), np.array([]), np.ones((4, 4)), 5.0])
def test_signal_must_be_a_1d_array_of_two_samples_or_more(data: object) -> None:
    with pytest.raises(OrderError, match="1-D array"):
        resample_by_angle(data, FS, 600.0)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_signal_is_refused(bad: float) -> None:
    data = SIGNAL.copy()
    data[3] = bad
    with pytest.raises(OrderError, match="finite"):
        resample_by_angle(data, FS, 600.0)


@pytest.mark.parametrize("rate", [0.0, -1.0, float("nan"), float("inf")])
def test_sample_rate_must_be_positive_and_finite(rate: float) -> None:
    with pytest.raises(OrderError, match="sample_rate"):
        resample_by_angle(SIGNAL, rate, 600.0)


def test_samples_per_rev_below_eight_is_refused_but_eight_is_not() -> None:
    with pytest.raises(OrderError, match="at least 8"):
        resample_by_angle(SIGNAL, FS, 600.0, samples_per_rev=7)
    assert len(resample_by_angle(SIGNAL, FS, 600.0, samples_per_rev=8)) % 8 == 0


def test_a_window_with_fewer_than_two_revolutions_is_refused() -> None:
    # 1000 samples at 1000 Hz and 90 rpm is 1.5 revolutions
    with pytest.raises(OrderError, match="at least 2"):
        resample_by_angle(SIGNAL, FS, 90.0)


def test_a_fixed_number_of_revolutions_longer_than_the_window_is_refused() -> None:
    # 1000 samples at 1000 Hz and 600 rpm is 10 revolutions
    with pytest.raises(OrderError, match="fewer than the 11 asked for"):
        resample_by_angle(SIGNAL, FS, 600.0, revolutions=11)
    assert len(resample_by_angle(SIGNAL, FS, 600.0, samples_per_rev=16, revolutions=9)) == 9 * 16


def test_the_number_of_revolutions_is_capped_without_a_setting() -> None:
    long_signal = np.zeros(200_000)
    out = resample_by_angle(long_signal, 1000.0, 60.0 * 1000.0 * 0.05, samples_per_rev=8)  # 50 rev/s, 200 s: 10000 turns
    assert len(out) == MAX_REVOLUTIONS * 8


def test_order_spectrum_without_settings_uses_the_defaults() -> None:
    spectrum = order_spectrum(SIGNAL, FS, 600.0)
    assert len(spectrum.freqs) > 0
    assert np.isfinite(np.asarray(spectrum.freqs)).all()
