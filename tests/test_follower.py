# =============================================================================
# HYDRA-UMC-ANOMALY-DETECTOR - tests/test_follower.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Continuous service mode, against a real HTTP DATALAKE stand-in and a real TCP broker stand-in: the points it reads, the verdicts it
writes back, the alarms it publishes, and what it does when either of them is not there."""
from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pytest

from fake_datalake import running_fake_datalake
from hydra_umc_anomaly_detector.datalake_client import DatalakeClient
from hydra_umc_anomaly_detector.detector import AnomalyDetector
from hydra_umc_anomaly_detector.follower import FollowConfigError, Follower, parse_follow_config
from hydra_umc_anomaly_detector.main import main
from hydra_umc_anomaly_detector.mqtt_publish import MqttError, MqttPublisher, connect_packet, encode_length, publish_packet
from hydra_umc_anomaly_detector.registry import DetectorRegistry, SeriesKey

RATE = 1000.0
WINDOW = 200
KEY = SeriesKey("motor-1", "vibration", "value")


def _sine(freq_hz: float, start_index: int, n: int = WINDOW, amplitude: float = 1.0) -> list[float]:
    t = (np.arange(n) + start_index) / RATE
    return list(amplitude * np.sin(2 * np.pi * freq_hz * t))


def _points(values: list[float], first_timestamp: int, key: SeriesKey = KEY, step_ms: int = 1) -> list[dict]:
    return [
        {"sourceId": key.source_id, "kind": key.kind, "field": key.field, "timestamp": first_timestamp + i * step_ms, "value": float(v)}
        for i, v in enumerate(values)
    ]


def _factory() -> AnomalyDetector:
    return AnomalyDetector(sample_rate=RATE, threshold=4.0)


def _registry_with_fitted_series() -> DetectorRegistry:
    registry = DetectorRegistry(_factory)
    detector = registry.new_detector()
    detector.fit([_sine(50.0, 0) for _ in range(6)])
    registry.insert(KEY, detector)
    return registry


def _config(url: str, **over) -> object:
    raw = {"datalake": {"url": url}, "series": [{"sourceId": KEY.source_id, "kind": KEY.kind, "field": KEY.field, "windowSize": WINDOW}], "intervalSeconds": 0.5}
    raw.update(over)
    return parse_follow_config(raw)


class FakeBroker:
    """Accepts one connection at a time, answers CONNECT with CONNACK and records what is published."""

    def __init__(self, return_code: int = 0) -> None:
        self.messages: list[tuple[str, bytes, bool]] = []
        self.return_code = return_code
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(5)
        self.port = self.listener.getsockname()[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    @staticmethod
    def _read_packet(connection: socket.socket) -> tuple[int, bytes] | None:
        first = connection.recv(1)
        if not first:
            return None
        multiplier, length = 1, 0
        while True:
            digit = connection.recv(1)[0]
            length += (digit & 127) * multiplier
            multiplier *= 128
            if not digit & 128:
                break
        data = b""
        while len(data) < length:
            chunk = connection.recv(length - len(data))
            if not chunk:
                break
            data += chunk
        return first[0], data

    def _serve(self) -> None:
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            with connection:
                connection.settimeout(3)
                try:
                    packet = self._read_packet(connection)
                    if packet is None or packet[0] != 0x10:
                        continue
                    connection.sendall(bytes([0x20, 0x02, 0x00, self.return_code]))
                    while True:
                        packet = self._read_packet(connection)
                        if packet is None or packet[0] == 0xE0:
                            break
                        if packet[0] & 0xF0 == 0x30:
                            topic_length = int.from_bytes(packet[1][:2], "big")
                            topic = packet[1][2:2 + topic_length].decode()
                            self.messages.append((topic, packet[1][2 + topic_length:], bool(packet[0] & 1)))
                except (OSError, IndexError):
                    continue

    def wait_for(self, count: int, seconds: float = 5.0) -> None:
        """The broker records on its own thread: a publisher that has returned has sent, not necessarily been read."""
        deadline = time.monotonic() + seconds
        while len(self.messages) < count and time.monotonic() < deadline:
            time.sleep(0.02)

    def close(self) -> None:
        self.listener.close()


@contextmanager
def broker(**kwargs) -> Iterator[FakeBroker]:
    b = FakeBroker(**kwargs)
    try:
        yield b
    finally:
        b.close()


# ---------------------------------------------------------------------------------------------------------- the configuration
def test_a_good_configuration_gets_its_defaults():
    config = _config("http://127.0.0.1:8095")
    assert config.score_kind == "anomaly_score" and config.write_scores is True and config.mqtt is None
    assert config.series[0].key == KEY and config.series[0].window_size == WINDOW


@pytest.mark.parametrize("change", [
    {"datalake": {"url": "ftp://x"}},
    {"datalake": {}},
    {"series": []},
    {"series": [{"sourceId": "a b", "kind": "k", "field": "f", "windowSize": 64}]},
    {"series": [{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 3}]},
    {"series": [{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64}, {"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64}]},
    {"intervalSeconds": 0},
    {"intervalSeconds": "5"},
    {"maxWindowsPerTick": 0},
    {"scoreKind": "bad kind"},
    {"topicPrefix": "a/#"},
    {"topicPrefix": "a/"},
    {"mqtt": {}},
    {"mqtt": {"host": "broker.example.com"}},
    {"mqtt": {"host": "127.0.0.1", "port": 70000}},
    {"mqtt": {"host": "127.0.0.1", "usernameFile": "/does/not/exist"}},
])
def test_a_bad_configuration_is_refused_with_the_key_that_is_wrong(change):
    raw = {"datalake": {"url": "http://127.0.0.1:8095"}, "series": [{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64}]}
    raw.update(change)
    with pytest.raises(FollowConfigError):
        parse_follow_config(raw)


def test_a_broker_off_this_machine_needs_tls_or_a_stated_choice():
    raw = {"datalake": {"url": "http://127.0.0.1:8095"}, "series": [{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64}]}
    assert parse_follow_config({**raw, "mqtt": {"host": "broker.example.com", "tls": True}}).mqtt.port == 8883
    assert parse_follow_config({**raw, "mqtt": {"host": "broker.example.com", "allowPlaintext": True}}).mqtt.port == 1883
    assert parse_follow_config({**raw, "mqtt": {"host": "localhost"}}).mqtt.tls is False


# ---------------------------------------------------------------------------------------------------------- the packets
def test_mqtt_lengths_and_packets_are_encoded_as_the_standard_says():
    assert encode_length(0) == b"\x00" and encode_length(127) == b"\x7f" and encode_length(128) == b"\x80\x01" and encode_length(16384) == b"\x80\x80\x01"
    connect = connect_packet("cid", "u", "p")
    assert connect[0] == 0x10 and b"MQTT\x04" in connect and connect[connect.index(b"MQTT") + 5] == 0xC2
    assert publish_packet("a/b", b"x") == b"\x30\x06\x00\x03a/bx"
    assert publish_packet("a/b", b"x", retain=True)[0] == 0x31


def test_a_topic_with_a_wildcard_is_never_published():
    with pytest.raises(MqttError):
        publish_packet("a/+/b", b"x")


# ---------------------------------------------------------------------------------------------------------- following a series
def test_a_healthy_series_is_scored_window_by_window_and_the_verdicts_are_written_back():
    with running_fake_datalake() as (url, datalake):
        datalake.points = _points(_sine(50.0, 0, WINDOW * 3 + 50), 10_000)
        follower = Follower(_config(url), _registry_with_fitted_series(), DatalakeClient(url), sample_rate=RATE, clock=lambda: 10.05)
        assert follower.tick() == 3
        assert [i["body"]["timestamp"] for i in datalake.ingested] == [10_000 + WINDOW - 1, 10_000 + 2 * WINDOW - 1, 10_000 + 3 * WINDOW - 1]
        first = datalake.ingested[0]["body"]
        assert first["kind"] == "anomaly_score" and first["sourceId"] == KEY.source_id
        assert set(first["fields"]) == {"value", "value_anomalous", "value_model"} and first["fields"]["value_anomalous"] == 0.0
        # the 50 samples left do not make a window; nothing new arrives, so nothing is scored and nothing is scored twice
        assert follower.tick() == 0 and len(datalake.ingested) == 3
        snapshot = follower.snapshot()
        assert snapshot["windowsScored"] == 3 and snapshot["series"][0]["anomalous"] is False


def test_new_points_continue_where_the_last_window_ended():
    with running_fake_datalake() as (url, datalake):
        datalake.points = _points(_sine(50.0, 0, WINDOW + 20), 10_000)
        follower = Follower(_config(url), _registry_with_fitted_series(), DatalakeClient(url), sample_rate=RATE, clock=lambda: 10.0)
        assert follower.tick() == 1
        datalake.points += _points(_sine(50.0, WINDOW + 20, WINDOW), 10_000 + WINDOW + 20)
        assert follower.tick() == 1
        assert datalake.ingested[-1]["body"]["timestamp"] == 10_000 + 2 * WINDOW - 1  # the 20 left over from the first pass are the start of the second window


def test_an_anomalous_window_is_flagged_written_and_announced_over_mqtt():
    with running_fake_datalake() as (url, datalake), broker() as mqtt:
        values = _sine(50.0, 0, WINDOW) + _sine(50.0, 0, WINDOW) + [a + b for a, b in zip(_sine(50.0, 0, WINDOW), _sine(220.0, 0, WINDOW, 3.0), strict=False)] + _sine(50.0, 0, WINDOW)
        datalake.points = _points(values, 20_000)
        config = _config(url, mqtt={"host": "127.0.0.1", "port": mqtt.port})
        follower = Follower(config, _registry_with_fitted_series(), DatalakeClient(url), sample_rate=RATE, publisher=MqttPublisher(config.mqtt), clock=lambda: 20.0)
        assert follower.tick() == 4
        mqtt.wait_for(4)
        flags = [i["body"]["fields"]["value_anomalous"] for i in datalake.ingested]
        assert flags == [0.0, 0.0, 1.0, 0.0]
        topics = [(t, retain) for t, _, retain in mqtt.messages]
        base = "hydra/anomaly/motor-1/vibration/value"
        # the first verdict says the state (retained), the alarm of the bad window, then the return to healthy changes the state again
        assert topics == [(f"{base}/state", True), (f"{base}/state", True), (f"{base}/alarm", False), (f"{base}/state", True)]
        alarm = json.loads(mqtt.messages[2][1])
        assert alarm["anomalous"] is True and alarm["score"] > alarm["threshold"] and alarm["sourceId"] == "motor-1"
        assert follower.snapshot()["anomalies"] == 1


def test_the_verdict_levels_and_the_message_of_the_contract():
    from hydra_umc_anomaly_detector.follower import verdict_message, verdict_of

    assert verdict_of(0.5, 1.0, False) == "normal"
    assert verdict_of(0.8, 1.0, False) == "suspect"
    assert verdict_of(0.79, 1.0, False) == "normal"
    assert verdict_of(0.6, 1.0, False, suspect_ratio=0.5) == "suspect"
    assert verdict_of(2.0, 1.0, True) == "anomalous"
    assert verdict_of(5.0, None, False) == "normal"   # no threshold, nothing to compare with

    class V:
        score, threshold, model_version = 0.9, 1.0, 3

    message = json.loads(verdict_message(KEY, 123, "suspect", V))
    assert message == {"schema": "anomaly-verdict/1", "source_id": "motor-1", "kind": "vibration", "field": "value", "verdict": "suspect",
                       "score": 0.9, "threshold": 1.0, "model_version": 3, "timestamp": 123}


def test_verdicts_are_published_retained_only_when_asked_and_only_on_a_change():
    with running_fake_datalake() as (url, datalake), broker() as mqtt:
        values = _sine(50.0, 0, WINDOW) + _sine(50.0, 0, WINDOW) + [a + b for a, b in zip(_sine(50.0, 0, WINDOW), _sine(220.0, 0, WINDOW, 3.0), strict=False)] + _sine(50.0, 0, WINDOW)
        datalake.points = _points(values, 20_000)
        config = _config(url, mqtt={"host": "127.0.0.1", "port": mqtt.port}, publishVerdicts=True)
        follower = Follower(config, _registry_with_fitted_series(), DatalakeClient(url), sample_rate=RATE, publisher=MqttPublisher(config.mqtt), clock=lambda: 20.0)
        assert follower.tick() == 4
        mqtt.wait_for(7)
        verdicts = [(t, json.loads(m)["verdict"], retain) for t, m, retain in mqtt.messages if "/verdict/" in t]
        topic = "hydra/anomaly/verdict/motor-1/vibration/value"
        assert verdicts == [(topic, "normal", True), (topic, "anomalous", True), (topic, "normal", True)]
        assert json.loads(next(m for t, m, _ in mqtt.messages if "/verdict/" in t))["schema"] == "anomaly-verdict/1"


def test_without_the_switch_no_verdict_message_is_published():
    with running_fake_datalake() as (url, datalake), broker() as mqtt:
        datalake.points = _points(_sine(50.0, 0, WINDOW * 2), 20_000)
        config = _config(url, mqtt={"host": "127.0.0.1", "port": mqtt.port})
        assert config.publish_verdicts is False
        follower = Follower(config, _registry_with_fitted_series(), DatalakeClient(url), sample_rate=RATE, publisher=MqttPublisher(config.mqtt), clock=lambda: 20.0)
        assert follower.tick() == 2
        mqtt.wait_for(1)
        assert not any("/verdict/" in t for t, _, _ in mqtt.messages)


def test_the_suspect_ratio_must_be_a_share_of_the_threshold():
    base = {"datalake": {"url": "http://127.0.0.1:1"}, "series": [{"sourceId": "m", "kind": "vibration", "field": "value", "windowSize": 64}]}
    assert parse_follow_config({**base, "suspectRatio": 0.5}).suspect_ratio == 0.5
    for bad in (0.0, 1.5, "high"):
        with pytest.raises(FollowConfigError):
            parse_follow_config({**base, "suspectRatio": bad})


def test_a_series_nobody_fitted_is_reported_and_scored_once_it_is():
    with running_fake_datalake() as (url, datalake):
        datalake.points = _points(_sine(50.0, 0, WINDOW), 30_000)
        registry = DetectorRegistry(_factory)
        messages: list[str] = []
        follower = Follower(_config(url), registry, DatalakeClient(url), sample_rate=RATE, clock=lambda: 30.0, log=messages.append)
        assert follower.tick() == 0 and follower.tick() == 0
        assert len(messages) == 1 and "no baseline" in messages[0]  # said once, not every pass
        assert follower.snapshot()["series"][0]["note"] == "not fitted" and datalake.ingested == []
        detector = registry.new_detector()
        detector.fit([_sine(50.0, 0) for _ in range(6)])
        registry.insert(KEY, detector)
        assert follower.tick() == 1


def test_a_hole_in_the_series_cuts_the_window_and_the_tail_before_it_is_dropped():
    with running_fake_datalake() as (url, datalake):
        first = _points(_sine(50.0, 0, WINDOW + 30), 40_000)
        second = _points(_sine(50.0, 0, WINDOW), 40_000 + WINDOW + 30 + 500)  # 500 ms of silence
        datalake.points = first + second
        follower = Follower(_config(url), _registry_with_fitted_series(), DatalakeClient(url), sample_rate=RATE, clock=lambda: 40.0)
        assert follower.tick() == 2  # one window before the hole, one after; the 30 samples before the hole never became a window
        stamps = [i["body"]["timestamp"] for i in datalake.ingested]
        assert stamps == [40_000 + WINDOW - 1, 40_000 + WINDOW + 30 + 500 + WINDOW - 1]


def test_a_datalake_that_is_down_is_counted_and_the_loop_goes_on():
    registry = _registry_with_fitted_series()
    messages: list[str] = []
    client = DatalakeClient("http://127.0.0.1:9", max_attempts=1, timeout_s=0.5)
    follower = Follower(_config("http://127.0.0.1:9"), registry, client, sample_rate=RATE, clock=lambda: 1.0, log=messages.append)
    assert follower.tick() == 0 and follower.tick() == 0
    assert follower.snapshot()["datalakeErrors"] == 2 and len(messages) == 1


def test_a_write_that_fails_does_not_lose_the_verdict_or_stop_the_follower():
    with running_fake_datalake() as (url, datalake):
        datalake.points = _points(_sine(50.0, 0, WINDOW * 2), 50_000)
        datalake.fail_ingest = True
        follower = Follower(_config(url), _registry_with_fitted_series(), DatalakeClient(url), sample_rate=RATE, clock=lambda: 50.0, log=lambda text: None)
        assert follower.tick() == 2
        snapshot = follower.snapshot()
        assert snapshot["writeErrors"] == 2 and snapshot["windowsScored"] == 2


def test_a_broker_that_refuses_is_counted_and_does_not_stop_the_scoring():
    with running_fake_datalake() as (url, datalake), broker(return_code=5) as mqtt:
        datalake.points = _points(_sine(50.0, 0, WINDOW), 60_000)
        config = _config(url, mqtt={"host": "127.0.0.1", "port": mqtt.port})
        follower = Follower(config, _registry_with_fitted_series(), DatalakeClient(url), sample_rate=RATE, publisher=MqttPublisher(config.mqtt), clock=lambda: 60.0, log=lambda text: None)
        assert follower.tick() == 1
        assert follower.snapshot()["mqttErrors"] == 1 and len(datalake.ingested) == 1


def test_verdicts_are_not_written_when_the_configuration_says_so():
    with running_fake_datalake() as (url, datalake):
        datalake.points = _points(_sine(50.0, 0, WINDOW), 70_000)
        follower = Follower(_config(url, writeScores=False), _registry_with_fitted_series(), DatalakeClient(url), sample_rate=RATE, clock=lambda: 70.0)
        assert follower.tick() == 1 and datalake.ingested == []


def test_the_loop_runs_and_stops_on_request():
    with running_fake_datalake() as (url, datalake):
        datalake.points = _points(_sine(50.0, 0, WINDOW), 80_000)
        follower = Follower(_config(url, intervalSeconds=0.1), _registry_with_fitted_series(), DatalakeClient(url), sample_rate=RATE, clock=lambda: 80.0)
        thread, stop = follower.start()
        deadline = threading.Event()
        for _ in range(50):
            if datalake.ingested:
                break
            deadline.wait(0.1)
        stop.set()
        thread.join(timeout=3)
        assert not thread.is_alive() and len(datalake.ingested) == 1


# ---------------------------------------------------------------------------------------------------------- tokens and the command
def test_the_client_sends_the_token_of_each_role():
    with running_fake_datalake() as (url, datalake):
        datalake.points = _points([1.0, 2.0], 90_000)
        client = DatalakeClient(url, read_token="r" * 20, ingest_token="i" * 20)
        client.query(source_id="motor-1", kind="vibration", field="value")
        client.ingest(source_id="motor-1", kind="anomaly_score", timestamp=1, fields={"value": 1.0})
        assert datalake.query_authorizations == ["Bearer " + "r" * 20]
        assert datalake.ingested[0]["authorization"] == "Bearer " + "i" * 20
        anonymous = DatalakeClient(url)
        anonymous.query(source_id="motor-1")
        assert datalake.query_authorizations[-1] is None


def test_the_command_refuses_a_follow_configuration_that_is_wrong(tmp_path: Path, capsys, monkeypatch):
    monkeypatch.delenv("HYDRA_UMC_ANOMALY_TOKEN", raising=False)
    bad = tmp_path / "follow.json"
    bad.write_text(json.dumps({"datalake": {"url": "nonsense"}}), encoding="utf-8")
    assert main(["--addr", "127.0.0.1", "--port", "0", "--follow-config", str(bad)]) == 2
    assert "--follow-config" in capsys.readouterr().err
    assert main(["--addr", "127.0.0.1", "--port", "0", "--follow-config", str(tmp_path / "missing.json")]) == 2


def test_the_stats_route_shows_the_follower(tmp_path: Path):
    import urllib.request

    from hydra_umc_anomaly_detector.api import DetectorServer

    server = DetectorServer(("127.0.0.1", 0), AnomalyDetector(RATE, threshold=4.0))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/stats"
        assert "follower" not in json.loads(urllib.request.urlopen(url, timeout=5).read())
        server.follower_snapshot = lambda: {"ticks": 7}
        assert json.loads(urllib.request.urlopen(url, timeout=5).read())["follower"] == {"ticks": 7}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


# ---------------------------------------------------------------- fit at start-up from a training range (off by default)
def _train_config(url: str, **over) -> object:
    series = [{"sourceId": KEY.source_id, "kind": KEY.kind, "field": KEY.field, "windowSize": WINDOW, "train": {"start": 0, "before": 6 * WINDOW}}]
    return _config(url, series=series, **over)


def _healthy_history(windows: int = 6) -> list[dict]:
    return _points(_sine(50.0, 0, WINDOW * windows), 0)


def test_fit_on_start_is_off_unless_the_configuration_turns_it_on():
    with running_fake_datalake() as (url, datalake):
        datalake.points = _healthy_history()
        registry = DetectorRegistry(_factory)
        follower = Follower(_train_config(url), registry, DatalakeClient(url), sample_rate=RATE, clock=lambda: 30.0, log=lambda _text: None)
        assert _train_config(url).fit_on_start is False
        assert follower.fit_missing() == 0 and registry.get(KEY) is None


def test_a_series_without_a_baseline_is_fitted_from_its_own_training_range():
    with running_fake_datalake() as (url, datalake):
        datalake.points = _healthy_history() + _points(_sine(50.0, 0, WINDOW), 100_000)
        registry = DetectorRegistry(_factory)
        messages: list[str] = []
        follower = Follower(_train_config(url, fitOnStart=True), registry, DatalakeClient(url), sample_rate=RATE, clock=lambda: 100.2, log=messages.append)
        assert follower.fit_missing() == 1
        entry = registry.get(KEY)
        assert entry is not None and entry.detector.is_fitted and entry.detector.baseline.n_windows == 6
        assert follower.snapshot()["fittedOnStart"] == 1 and follower.snapshot()["fitErrors"] == 0
        assert any("fitted" in m for m in messages)
        assert follower.fit_missing() == 0  # now it has one: left alone
        assert follower.tick() == 1  # and it is scored


def test_the_training_range_is_the_one_in_the_configuration():
    with running_fake_datalake() as (url, datalake):
        # healthy history in the range, then a different signal after it: the baseline must not learn the second one
        datalake.points = _healthy_history() + _points(_sine(180.0, 0, 6 * WINDOW), 10_000)
        registry = DetectorRegistry(_factory)
        follower = Follower(_train_config(url, fitOnStart=True), registry, DatalakeClient(url), sample_rate=RATE, log=lambda _t: None)
        assert follower.fit_missing() == 1
        entry = registry.get(KEY)
        assert entry.detector.score(_sine(50.0, 0)).anomalous is False
        assert entry.detector.score(_sine(180.0, 0)).anomalous is True


def test_a_series_that_already_has_a_baseline_is_not_refitted():
    with running_fake_datalake() as (url, datalake):
        datalake.points = _healthy_history()
        registry = _registry_with_fitted_series()
        before = registry.get(KEY).detector.model_version
        follower = Follower(_train_config(url, fitOnStart=True), registry, DatalakeClient(url), sample_rate=RATE, log=lambda _t: None)
        assert follower.fit_missing() == 0
        assert registry.get(KEY).detector.model_version == before


def test_a_range_that_cannot_be_fitted_is_reported_and_the_series_stays_unfitted():
    with running_fake_datalake() as (url, datalake):
        datalake.points = _points(_sine(50.0, 0, 2 * WINDOW), 0)  # too few windows for a baseline
        registry = DetectorRegistry(lambda: AnomalyDetector(sample_rate=RATE, threshold=4.0, min_windows=10))
        messages: list[str] = []
        follower = Follower(_train_config(url, fitOnStart=True), registry, DatalakeClient(url), sample_rate=RATE, log=messages.append)
        assert follower.fit_missing() == 0
        assert registry.get(KEY) is None and follower.snapshot()["fitErrors"] == 1
        assert any("cannot fit" in m for m in messages)


def test_a_datalake_that_is_down_at_start_does_not_stop_the_follower():
    registry = DetectorRegistry(_factory)
    follower = Follower(_train_config("http://127.0.0.1:9", fitOnStart=True), registry, DatalakeClient("http://127.0.0.1:9"), sample_rate=RATE, log=lambda _t: None)
    assert follower.fit_missing() == 0 and follower.snapshot()["fitErrors"] == 1
    stop = threading.Event()
    stop.set()
    follower.run(stop)  # runs the fit, then returns at once


def test_the_fit_is_saved_when_the_registry_has_a_baseline_directory(tmp_path):
    with running_fake_datalake() as (url, datalake):
        datalake.points = _healthy_history()
        registry = DetectorRegistry(_factory, tmp_path)
        follower = Follower(_train_config(url, fitOnStart=True), registry, DatalakeClient(url), sample_rate=RATE, log=lambda _t: None)
        assert follower.fit_missing() == 1
        again = DetectorRegistry(_factory, tmp_path)
        restored, problems = again.restore_all()
        assert restored == 1 and not problems  # a restart finds the baseline and fits nothing


@pytest.mark.parametrize("change", [
    {"fitOnStart": "yes"},
    {"fitOnStart": True},  # on, but no series has a range
    {"series": [{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64, "train": "x"}]},
    {"series": [{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64, "train": {"end": 5}}]},
    {"series": [{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64, "train": {"start": 0}}]},
    {"series": [{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64, "train": {"start": 0, "end": 5, "before": 6}}]},
    {"series": [{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64, "train": {"start": 9, "end": 5}}]},
    {"series": [{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64, "train": {"start": 0, "before": 0}}]},
    {"series": [{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64, "train": {"start": -1, "end": 5}}]},
    {"series": [{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64, "train": {"start": 0, "end": 5, "maxPoints": 0}}]},
    {"series": [{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64, "train": {"start": 0, "end": 5, "extra": 1}}]},
])
def test_a_bad_training_range_or_switch_is_refused(change):
    with pytest.raises(FollowConfigError):
        _config("http://127.0.0.1:8095", **change)


def test_a_good_training_range_is_parsed_and_the_switch_stays_off_by_default():
    config = _config("http://127.0.0.1:8095", series=[{"sourceId": "a", "kind": "k", "field": "f", "windowSize": 64, "train": {"start": 10, "end": 99, "maxPoints": 500}}])
    assert config.fit_on_start is False
    train = config.series[0].train
    assert (train.start, train.end, train.before, train.max_points) == (10, 99, None, 500)


def test_a_retained_verdict_the_broker_did_not_take_is_sent_again_at_the_next_pass():
    class OnceDown:
        def __init__(self):
            self.down, self.retained = True, {}

        def publish(self, topic, payload, retain=False):
            if self.down:
                raise MqttError("down")
            if retain:
                self.retained[topic] = json.loads(payload)

    with running_fake_datalake() as (url, datalake):
        datalake.points = _points(_sine(50.0, 0, WINDOW), 90_000)
        publisher = OnceDown()
        follower = Follower(_config(url, publishVerdicts=True), _registry_with_fitted_series(), DatalakeClient(url), sample_rate=RATE, publisher=publisher, clock=lambda: 90.0, log=lambda text: None)
        assert follower.tick() == 1 and publisher.retained == {}
        publisher.down = False
        assert follower.tick() == 0
        assert any("/verdict/" in topic for topic in publisher.retained)
        assert any(topic.endswith("/state") for topic in publisher.retained)
