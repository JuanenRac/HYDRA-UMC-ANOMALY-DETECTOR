# =============================================================================
# HYDRA-UMC-ANOMALY-DETECTOR - src/hydra_umc_anomaly_detector/follower.py
# Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>
# GPL-3.0-or-later - see LICENSE
# =============================================================================
"""Continuous service mode: read each configured series from DATALAKE as it grows, score it, write the verdicts back and raise alarms.

Until now a verdict existed only when somebody posted a window to `/detect`. The follower closes the loop for the series it is told
about (`--follow-config FILE`, everything tuned lives in that file):

  * every `intervalSeconds` it asks DATALAKE for the points of a series after the last one it used, cuts them wherever the sampling is
    not regular (a window made over a hole describes the hole), and scores every complete window with the detector of that series
    (the per-series detectors of `registry.py`: a series that was never fitted is reported, not guessed);
  * each verdict is written back as a sample of kind `scoreKind` (default `anomaly_score`) with the fields `<field>` (the score),
    `<field>_anomalous` (0 or 1) and `<field>_model` (the model version), timestamped with the last sample of the window;
  * a series that changes state (healthy -> anomalous or back) publishes a retained message to `<topicPrefix>/<sourceId>/<kind>/<field>/state`,
    and every anomalous window publishes `.../alarm`, over MQTT, when `mqtt` is configured;
  * with `publishVerdicts` on, the verdict of a series (`normal`, `suspect` or `anomalous`) is also left as a retained `anomaly-verdict/1` message
    at `<topicPrefix>/verdict/<sourceId>/<kind>/<field>` whenever it changes (the first verdict counts), for the server to read and relay.

A DATALAKE or broker that cannot be reached never stops the loop: the failure is counted, shown in `GET /stats` and tried again next time.
"""
from __future__ import annotations

import ipaddress
import json
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .baseline import BaselineError, save_baseline
from .datalake_client import DatalakeClient, DatalakeError, check_period_representable, fetch_windows_checked, split_runs
from .fleet import FleetConfig, FleetConfigError, FleetTracker, MaintenanceConfig, parse_fleet_config, parse_maintenance_config
from .mqtt_publish import MqttError, MqttPublisher, MqttTarget
from .registry import DetectorRegistry, RegistryError, SeriesKey, parse_key

DEFAULT_INTERVAL_S = 5.0
DEFAULT_MAX_WINDOWS_PER_TICK = 20
DEFAULT_TOPIC_PREFIX = "hydra/anomaly"
VERDICT_SCHEMA = "anomaly-verdict/1"
DEFAULT_SUSPECT_RATIO = 0.8   # a score from this share of the threshold up, but not over it, is "suspect"
# Without `staleAfterS` a series is stale after this many window lengths with nothing scored, and never sooner than MIN_STALE_AFTER_S.
STALE_AFTER_WINDOWS = 10
MIN_STALE_AFTER_S = 60.0


class FollowConfigError(ValueError):
    """The follow configuration cannot be used; the message says which key and why."""


@dataclass(frozen=True)
class TrainRange:
    """The healthy history DATALAKE is read for when a series has no baseline at start-up (unix ms). `end` is inclusive, `before` exclusive."""

    start: int
    end: int | None = None
    before: int | None = None
    max_points: int = 200_000


@dataclass(frozen=True)
class SeriesConfig:
    key: SeriesKey
    window_size: int
    train: TrainRange | None = None


@dataclass(frozen=True)
class FollowConfig:
    datalake_url: str
    series: tuple[SeriesConfig, ...]
    interval_s: float = DEFAULT_INTERVAL_S
    max_windows_per_tick: int = DEFAULT_MAX_WINDOWS_PER_TICK
    write_scores: bool = True
    score_kind: str = "anomaly_score"
    lookback_windows: int = 2
    gap_tolerance: float = 0.5
    mqtt: MqttTarget | None = None
    topic_prefix: str = DEFAULT_TOPIC_PREFIX
    publish_verdicts: bool = False
    suspect_ratio: float = DEFAULT_SUSPECT_RATIO
    fleet: FleetConfig = FleetConfig()
    maintenance: MaintenanceConfig = MaintenanceConfig()
    # None: worked out per series (STALE_AFTER_WINDOWS, MIN_STALE_AFTER_S); 0: a verdict never goes stale
    stale_after_s: float | None = None
    # off by default: with it on, a series that has no baseline at start-up is fitted from its own `train` range (see `Follower.fit_missing`)
    fit_on_start: bool = False


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _read_secret(path: object, label: str) -> str | None:
    if path is None:
        return None
    if not isinstance(path, str) or not path:
        raise FollowConfigError(f"{label} must be the path of a file")
    try:
        return Path(path).read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeDecodeError) as error:
        raise FollowConfigError(f"cannot read {label}: {error}") from error


def _number(raw: dict, key: str, default: float, minimum: float, maximum: float, integer: bool = False) -> float:
    value = raw.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or (integer and not isinstance(value, int)):
        raise FollowConfigError(f"{key} must be a {'whole ' if integer else ''}number")
    if not minimum <= value <= maximum:
        raise FollowConfigError(f"{key} must be between {minimum:g} and {maximum:g}")
    return value


def _whole(value: object, label: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise FollowConfigError(f"{label} must be a whole number of at least {minimum}")
    return value


def _parse_train(item: dict, label: str) -> TrainRange | None:
    raw = item.get("train")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise FollowConfigError(f"{label}.train must be an object")
    unknown = sorted(set(raw) - {"start", "end", "before", "maxPoints"})
    if unknown:
        raise FollowConfigError(f"{label}.train has unknown keys: {', '.join(unknown)}")
    if "start" not in raw:
        raise FollowConfigError(f"{label}.train.start is required (unix ms)")
    start = _whole(raw["start"], f"{label}.train.start")
    if ("end" in raw) == ("before" in raw):
        raise FollowConfigError(f"{label}.train needs exactly one of end (inclusive) or before (exclusive)")
    end = _whole(raw["end"], f"{label}.train.end") if "end" in raw else None
    before = _whole(raw["before"], f"{label}.train.before") if "before" in raw else None
    if (end if end is not None else before - 1) < start:  # type: ignore[operator]
        raise FollowConfigError(f"{label}.train ends before it starts")
    max_points = _whole(raw.get("maxPoints", 200_000), f"{label}.train.maxPoints", 1)
    return TrainRange(start=start, end=end, before=before, max_points=max_points)


def parse_follow_config(raw: object) -> FollowConfig:
    if not isinstance(raw, dict):
        raise FollowConfigError("the configuration must be a JSON object")
    datalake = raw.get("datalake")
    if not isinstance(datalake, dict) or not isinstance(datalake.get("url"), str) or not datalake["url"].startswith(("http://", "https://")):
        raise FollowConfigError("datalake.url must be an http:// or https:// address")
    series_raw = raw.get("series")
    if not isinstance(series_raw, list) or not series_raw:
        raise FollowConfigError("series must be a list with at least one series")
    series: list[SeriesConfig] = []
    for index, item in enumerate(series_raw):
        if not isinstance(item, dict):
            raise FollowConfigError(f"series[{index}] must be an object")
        try:
            key = parse_key(item.get("sourceId"), item.get("kind"), item.get("field"))  # type: ignore[arg-type]
        except RegistryError as error:
            raise FollowConfigError(f"series[{index}]: {error}") from error
        window_size = item.get("windowSize")
        if isinstance(window_size, bool) or not isinstance(window_size, int) or not 8 <= window_size <= 65536:
            raise FollowConfigError(f"series[{index}].windowSize must be a whole number from 8 to 65536")
        if any(existing.key == key for existing in series):
            raise FollowConfigError(f"series[{index}] repeats {key.source_id}/{key.kind}/{key.field}")
        series.append(SeriesConfig(key, window_size, _parse_train(item, f"series[{index}]")))
    fit_on_start = raw.get("fitOnStart", False)
    if not isinstance(fit_on_start, bool):
        raise FollowConfigError("fitOnStart must be true or false")
    if fit_on_start and not any(s.train is not None for s in series):
        raise FollowConfigError("fitOnStart is on but no series has a train range (series[].train.start with end or before)")
    score_kind = raw.get("scoreKind", "anomaly_score")
    try:
        score_kind = parse_key("x", score_kind, "x").kind
    except RegistryError as error:
        raise FollowConfigError(f"scoreKind: {error}") from error
    mqtt_target: MqttTarget | None = None
    topic_prefix = raw.get("topicPrefix", DEFAULT_TOPIC_PREFIX)
    if not isinstance(topic_prefix, str) or not topic_prefix or any(c in topic_prefix for c in "#+\x00") or topic_prefix.endswith("/"):
        raise FollowConfigError("topicPrefix must be a topic without wildcards and without a trailing slash")
    mqtt_raw = raw.get("mqtt")
    if mqtt_raw is not None:
        if not isinstance(mqtt_raw, dict) or not isinstance(mqtt_raw.get("host"), str) or not mqtt_raw["host"]:
            raise FollowConfigError("mqtt.host must be the address of the broker")
        host = mqtt_raw["host"]
        tls = bool(mqtt_raw.get("tls", False))
        allow_plaintext = bool(mqtt_raw.get("allowPlaintext", False))
        if not tls and not _is_loopback(host) and not allow_plaintext:
            raise FollowConfigError("mqtt.host is not on this machine: set mqtt.tls, or mqtt.allowPlaintext to say on purpose that plain text is fine")
        client_id = mqtt_raw.get("clientId", "hydra-umc-anomaly-detector")
        if not isinstance(client_id, str) or not 1 <= len(client_id) <= 64:
            raise FollowConfigError("mqtt.clientId must be 1 to 64 characters")
        mqtt_target = MqttTarget(
            host=host,
            port=int(_number(mqtt_raw, "port", 8883 if tls else 1883, 1, 65535, integer=True)),
            client_id=client_id,
            username=_read_secret(mqtt_raw.get("usernameFile"), "mqtt.usernameFile"),
            password=_read_secret(mqtt_raw.get("passwordFile"), "mqtt.passwordFile"),
            tls=tls,
            ca_file=mqtt_raw.get("caFile") if isinstance(mqtt_raw.get("caFile"), str) else None,
            timeout_s=float(_number(mqtt_raw, "timeoutSeconds", 5.0, 0.5, 60.0)),
        )
    try:
        fleet = parse_fleet_config(raw.get("fleet"))
        maintenance = parse_maintenance_config(raw.get("maintenance"), read_secret=_read_secret)
    except FleetConfigError as error:
        raise FollowConfigError(str(error)) from error
    if maintenance.mode != "off" and not fleet.enabled:
        raise FollowConfigError("maintenance.mode needs fleet.enabled: the proposal is made from the drift that the fleet view measures")
    return FollowConfig(
        datalake_url=datalake["url"],
        series=tuple(series),
        interval_s=float(_number(raw, "intervalSeconds", DEFAULT_INTERVAL_S, 0.1, 3600.0)),
        max_windows_per_tick=int(_number(raw, "maxWindowsPerTick", DEFAULT_MAX_WINDOWS_PER_TICK, 1, 1000, integer=True)),
        write_scores=bool(raw.get("writeScores", True)),
        score_kind=score_kind,
        lookback_windows=int(_number(raw, "lookbackWindows", 2, 1, 100, integer=True)),
        gap_tolerance=float(_number(raw, "gapTolerance", 0.5, 0.0, 0.99)),
        mqtt=mqtt_target,
        topic_prefix=topic_prefix,
        publish_verdicts=bool(raw.get("publishVerdicts", False)),
        suspect_ratio=float(_number(raw, "suspectRatio", DEFAULT_SUSPECT_RATIO, 0.1, 1.0)),
        stale_after_s=float(_number(raw, "staleAfterS", 0.0, 0.0, 604800.0)) if "staleAfterS" in raw else None,
        fleet=fleet,
        maintenance=maintenance,
        fit_on_start=fit_on_start,
    )


def load_follow_config(path: str) -> tuple[FollowConfig, dict]:
    """The parsed configuration and the raw object (the token files named in it are read by the caller)."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FollowConfigError(f"cannot read {path}: {error}") from error
    return parse_follow_config(raw), raw


def verdict_of(score: float, threshold: float | None, anomalous: bool, suspect_ratio: float = DEFAULT_SUSPECT_RATIO, no_signal: bool = False) -> str:
    """normal, suspect, anomalous or no_signal: a window over the threshold is anomalous (silent or not); a silent one is never normal; one at `suspect_ratio` of the threshold or more is suspect."""
    if anomalous:
        return "anomalous"
    if no_signal:
        return "no_signal"
    if threshold is not None and threshold > 0 and score >= suspect_ratio * threshold:
        return "suspect"
    return "normal"


def verdict_message(key: SeriesKey, timestamp: int, name: str, verdict) -> bytes:
    """The `anomaly-verdict/1` message of a series (the snake_case names of the contract the server reads)."""
    return json.dumps({
        "schema": VERDICT_SCHEMA, "source_id": key.source_id, "kind": key.kind, "field": key.field, "verdict": name,
        "score": verdict.score, "threshold": verdict.threshold, "model_version": verdict.model_version, "timestamp": timestamp,
    }).encode("utf-8")


@dataclass
class SeriesState:
    cursor: int | None = None  # timestamp (ms) of the last sample already used
    anomalous: bool | None = None
    verdict: str | None = None  # normal | suspect | anomalous, as last worked out
    last_score: float | None = None
    last_timestamp: int | None = None
    windows_scored: int = 0
    note: str = "waiting"
    scored_at: float | None = None  # the clock of this machine when a window was last scored (or when watching began)
    unsent: dict[str, bytes] = field(default_factory=dict)  # retained messages the broker has not taken yet, the newest per topic


@dataclass
class FollowerStats:
    ticks: int = 0
    windows_scored: int = 0
    anomalies: int = 0
    datalake_errors: int = 0
    write_errors: int = 0
    mqtt_errors: int = 0
    not_fitted: int = 0
    fitted_on_start: int = 0
    fit_errors: int = 0


class Follower:
    def __init__(
        self,
        config: FollowConfig,
        registry: DetectorRegistry,
        client: DatalakeClient,
        *,
        sample_rate: float,
        publisher: MqttPublisher | None = None,
        fleet: FleetTracker | None = None,
        clock=time.time,
        log=None,
    ) -> None:
        check_period_representable(sample_rate, config.gap_tolerance)
        self.config = config
        self.registry = registry
        self.client = client
        self.sample_rate = sample_rate
        self.publisher = publisher
        self.fleet = fleet
        self._clock = clock
        self._log = log or (lambda text: print(f"[anomaly-detector] {text}", file=sys.stderr))
        self.state: dict[SeriesKey, SeriesState] = {s.key: SeriesState() for s in config.series}
        self.stats = FollowerStats()
        self._lock = threading.Lock()
        self._warned: set[tuple[SeriesKey, str]] = set()

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {
                "ticks": self.stats.ticks, "windowsScored": self.stats.windows_scored, "anomalies": self.stats.anomalies,
                "datalakeErrors": self.stats.datalake_errors, "writeErrors": self.stats.write_errors, "mqttErrors": self.stats.mqtt_errors,
                "notFitted": self.stats.not_fitted,
                "fittedOnStart": self.stats.fitted_on_start, "fitErrors": self.stats.fit_errors,
                "series": [
                    {
                        "sourceId": key.source_id, "kind": key.kind, "field": key.field, "note": st.note,
                        "anomalous": st.anomalous, "verdict": st.verdict, "lastScore": st.last_score, "lastTimestamp": st.last_timestamp, "windowsScored": st.windows_scored,
                    }
                    for key, st in self.state.items()
                ],
            }

    def fleet_snapshot(self) -> dict[str, object]:
        """What GET /fleet shows: the last score and the drift of every followed series (empty without a tracker)."""
        if self.fleet is None:
            return {"series": []}
        return self.fleet.snapshot([s.key for s in self.config.series])

    def _warn_once(self, key: SeriesKey, what: str, text: str) -> None:
        if (key, what) not in self._warned:
            self._warned.add((key, what))
            self._log(text)

    def tick(self) -> int:
        """One pass over every series. Returns the number of windows scored."""
        scored = 0
        for series in self.config.series:
            count = self._follow(series)
            self._check_stale(series, count)
            scored += count
        with self._lock:
            self.stats.ticks += 1
        return scored

    def _stale_after(self, series: SeriesConfig) -> float:
        if self.config.stale_after_s is not None:
            return self.config.stale_after_s
        return max(MIN_STALE_AFTER_S, STALE_AFTER_WINDOWS * series.window_size / self.sample_rate)

    def _check_stale(self, series: SeriesConfig, scored: int) -> None:
        """A series with nothing scored for too long (it stopped arriving, its windows are refused, it lost its baseline) stops claiming its last verdict:
        a retained `stale` replaces it, also the one a former run of this service left on the broker."""
        key, st = series.key, self.state[series.key]
        now = self._clock()
        if scored or st.scored_at is None:
            st.scored_at = now
            return
        limit = self._stale_after(series)
        if limit <= 0 or now - st.scored_at <= limit or st.verdict == "stale":
            return
        if self.publisher is not None and self.config.publish_verdicts:
            message = json.dumps({
                "schema": VERDICT_SCHEMA, "source_id": key.source_id, "kind": key.kind, "field": key.field, "verdict": "stale",
                "score": st.last_score if st.last_score is not None else 0.0, "threshold": None, "model_version": None, "timestamp": int(now * 1000),
            }).encode("utf-8")
            try:
                self.publisher.publish(f"{self.config.topic_prefix}/verdict/{key.source_id}/{key.kind}/{key.field}", message, retain=True)
            except MqttError as error:
                with self._lock:
                    self.stats.mqtt_errors += 1
                self._warn_once(key, "mqtt", f"cannot publish that {key.source_id}/{key.kind}/{key.field} is stale: {error}")
                return  # tried again at the next pass
            st.unsent.pop(f"{self.config.topic_prefix}/verdict/{key.source_id}/{key.kind}/{key.field}", None)  # an older verdict is not sent over it
        with self._lock:
            st.verdict = "stale"

    def _send_retained(self, key: SeriesKey, st: SeriesState) -> None:
        """Publishes what is waiting. A message that fails stays and is tried again at the next pass: the retained topics must not keep an old value."""
        if self.publisher is None:
            return
        for topic in list(st.unsent):
            try:
                self.publisher.publish(topic, st.unsent[topic], retain=True)
            except MqttError as error:
                with self._lock:
                    self.stats.mqtt_errors += 1
                self._warn_once(key, "mqtt", f"cannot publish the verdict of {key.source_id}/{key.kind}/{key.field}: {error}")
                return
            del st.unsent[topic]
            self._warned.discard((key, "mqtt"))

    def _follow(self, series: SeriesConfig) -> int:
        key, st = series.key, self.state[series.key]
        self._send_retained(key, st)
        entry = self.registry.get(key)
        if entry is None or not entry.detector.is_fitted:
            with self._lock:
                st.note = "not fitted"
                self.stats.not_fitted += 1
            self._warn_once(key, "fit", f"{key.source_id}/{key.kind}/{key.field} has no baseline yet: fit it (POST /detectors/.../fit) and it will be scored")
            return 0
        self._warned.discard((key, "fit"))
        period_ms = 1000.0 / self.sample_rate
        start = st.cursor + 1 if st.cursor is not None else int(self._clock() * 1000 - series.window_size * period_ms * self.config.lookback_windows)
        limit = series.window_size * self.config.max_windows_per_tick + series.window_size
        try:
            points = self.client.query(source_id=key.source_id, kind=key.kind, field=key.field, start=start, limit=limit)
        except DatalakeError as error:
            with self._lock:
                st.note = "DATALAKE unreachable"
                self.stats.datalake_errors += 1
            self._warn_once(key, "datalake", f"cannot read {key.source_id}/{key.kind}/{key.field}: {error}")
            return 0
        self._warned.discard((key, "datalake"))
        if not points:
            with self._lock:
                st.note = "no new samples"
            return 0
        runs = split_runs(points, self.sample_rate, self.config.gap_tolerance)
        scored = 0
        for run_index, run in enumerate(runs):
            last_run = run_index == len(runs) - 1
            count = len(run) // series.window_size
            for window_index in range(count):
                if scored >= self.config.max_windows_per_tick:
                    break
                chunk = run[window_index * series.window_size : (window_index + 1) * series.window_size]
                self._score(series, entry, chunk[-1].timestamp, [p.value for p in chunk])
                scored += 1
                st.cursor = chunk[-1].timestamp
            if not last_run and scored < self.config.max_windows_per_tick and run:
                st.cursor = run[-1].timestamp  # a tail that a hole cut off can never become a window
        with self._lock:
            st.note = "following" if scored else "waiting for a whole window"
        return scored

    def _score(self, series: SeriesConfig, entry, timestamp: int, values: list[float]) -> None:
        key, st = series.key, self.state[series.key]
        try:
            with entry.lock:
                verdict = entry.detector.score(values)
        except Exception as error:  # a window the detector refuses (wrong length, not finite): reported, never fatal
            with self._lock:
                st.note = f"window refused: {error}"
            self._warn_once(key, "window", f"{key.source_id}/{key.kind}/{key.field}: a window was refused: {error}")
            return
        with self._lock:
            self.stats.windows_scored += 1
            st.windows_scored += 1
            st.last_score, st.last_timestamp = verdict.score, timestamp
            if verdict.anomalous:
                self.stats.anomalies += 1
            changed = st.anomalous is not None and st.anomalous != verdict.anomalous
            first = st.anomalous is None
            st.anomalous = verdict.anomalous
        # a silent window says nothing about the drift of the machine
        if self.fleet is not None and (verdict.anomalous or not verdict.no_signal):
            self.fleet.observe(key, verdict.score, timestamp, verdict.anomalous, verdict.threshold)
        if self.config.write_scores:
            fields = {key.field: verdict.score, f"{key.field}_anomalous": 1.0 if verdict.anomalous else 0.0, f"{key.field}_model": float(verdict.model_version)}
            try:
                self.client.ingest(source_id=key.source_id, kind=self.config.score_kind, timestamp=timestamp, fields=fields)
            except DatalakeError as error:
                with self._lock:
                    self.stats.write_errors += 1
                self._warn_once(key, "write", f"cannot write the verdict of {key.source_id}/{key.kind}/{key.field}: {error}")
            else:
                self._warned.discard((key, "write"))
        verdict_name = verdict_of(verdict.score, verdict.threshold, verdict.anomalous, self.config.suspect_ratio, verdict.no_signal)
        with self._lock:
            verdict_changed = st.verdict != verdict_name
            st.verdict = verdict_name
        if self.publisher is not None:
            message = json.dumps({
                "sourceId": key.source_id, "kind": key.kind, "field": key.field, "timestamp": timestamp, "score": verdict.score,
                "threshold": verdict.threshold, "anomalous": verdict.anomalous, "modelVersion": verdict.model_version,
            }).encode("utf-8")
            base = f"{self.config.topic_prefix}/{key.source_id}/{key.kind}/{key.field}"
            if self.config.publish_verdicts and verdict_changed:
                st.unsent[f"{self.config.topic_prefix}/verdict/{key.source_id}/{key.kind}/{key.field}"] = verdict_message(key, timestamp, verdict_name, verdict)
            if changed or first:
                st.unsent[f"{base}/state"] = message
            self._send_retained(key, st)
            if verdict.anomalous:
                try:
                    self.publisher.publish(f"{base}/alarm", message, retain=False)
                except MqttError as error:
                    with self._lock:
                        self.stats.mqtt_errors += 1
                    self._warn_once(key, "mqtt", f"cannot publish the alarm of {key.source_id}/{key.kind}/{key.field}: {error}")

    def fit_missing(self) -> int:
        """Fit, from its own `train` range in DATALAKE, every series that has no baseline yet (one restored from `--baseline-dir` or fitted
        by hand is left alone). Only with `fitOnStart`; returns how many series were fitted. A series that cannot be fitted (DATALAKE
        down, too few windows) is reported and counted, never guessed, and the follower goes on with the others."""
        if not self.config.fit_on_start:
            return 0
        fitted = 0
        for series in self.config.series:
            key, train = series.key, series.train
            if train is None or self.registry.get(key) is not None:
                continue
            label = f"{key.source_id}/{key.kind}/{key.field}"
            try:
                fetched = fetch_windows_checked(
                    self.client, source_id=key.source_id, kind=key.kind, field=key.field, window_size=series.window_size,
                    sample_rate=self.sample_rate, start=train.start, end=train.end, before=train.before, max_points=train.max_points,
                    tolerance=self.config.gap_tolerance,
                )
                if fetched.truncated:
                    self._log(f"the training history of {label} is longer than maxPoints; the baseline is made from its oldest part")
                detector = self.registry.new_detector()
                prepared = detector.prepare_fit(fetched.windows)
                entry = self.registry.insert(key, detector)
                with entry.lock:
                    entry.detector.adopt(prepared)
                    if entry.baseline_path is not None:
                        save_baseline(entry.baseline_path, entry.detector.baseline, entry.detector.model_version)  # type: ignore[arg-type]
            except (DatalakeError, BaselineError, RegistryError, ValueError, OSError) as error:
                with self._lock:
                    self.stats.fit_errors += 1
                self._log(f"cannot fit {label} from its training range: {error}")
                continue
            fitted += 1
            with self._lock:
                self.stats.fitted_on_start += 1
            self._log(f"fitted {label} from {len(fetched.windows)} window(s) of its training range")
        return fitted

    def run(self, stop: threading.Event) -> None:
        try:
            self.fit_missing()
        except Exception as error:  # a fit that fails must not stop the scoring of the other series
            self._log(f"fit at start failed: {error}")
        while not stop.is_set():
            try:
                self.tick()
            except Exception as error:  # the loop of a service does not die of one bad pass
                self._log(f"follower pass failed: {error}")
            stop.wait(self.config.interval_s)

    def start(self) -> tuple[threading.Thread, threading.Event]:
        stop = threading.Event()
        thread = threading.Thread(target=self.run, args=(stop,), name="anomaly-follower", daemon=True)
        thread.start()
        return thread, stop
