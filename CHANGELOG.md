# Changelog

All notable changes to this project are documented here.

## [Unreleased]

- Repository structure: the number of automated tests shown in the tree and in the picture is the current one (674).
- READMEs: the number of automated tests is the one of the last run on GitHub (674).

## [0.3.0] - Verdicts are sent again until the broker takes them

### Fixed

- **A verdict the broker did not take is sent again:** the retained verdict and state topics are retried at every pass until published, so they no longer stay at `normal` after a broker restart while the machine is anomalous.
- `fft.py`: the Welch power starts as an array of zeros, so the type check of CI passes again (same results).

- READMEs: the safety note says which real machines motion commands have moved (a 3D printer and a pick and place machine, not a CNC or a laser).

### Added

- A screenshot in the README, in the eight languages, from a real run with made-up sample data.
- Tests of the edge cases of order tracking: settings that are not an object, booleans and NaN where numbers are expected, speeds and signals that are not finite, and the limits of the number of samples and revolutions.

### Changed

- The README files in the eight languages state the current number of automated tests, 673.
- The identity module is the current shared copy.
- The headers of the host guard are typed, so the type check passes.
- The lock of the shared tools records the current text of `tools/status_lights.py` and `tools/universal_readme_check.py`.
- The name and e-mail of the author are now in the file headers.

## [0.2.9] - Current shared tools and README, no scheduled workflows

- **The shared project tool is refreshed:** `doctor` counts a CHANGELOG note written right under the version heading, and the ecosystem release check reports a clear problem when `repositories` is not a list.
- **The README is regenerated from its source:** the iOS app is listed as SwiftUI in the related repositories, in the eight languages.

- **The shared tool lock no longer names the removed workflow:** `tools/shared_tools.lock.json` drops `dashboard-dispatch.yml`, which is not part of the repository any more.

- **No workflow runs on a timer any more:** the scheduled triggers (and the notice sent to the central dashboard, where there was one) are removed, so GitHub Actions only works on the software of this repository when it changes or when a person starts it.

## [0.2.8] - Hardening and fixes

- **A token is no longer sent on to another address by a redirect:** requests that carry a credential followed a `3xx` answer and took the `Authorization` header with them, even to another host. A redirect is now an error: give the final address in the configuration.

- **A web page can no longer use this service through the browser of its own machine:** with no token configured, a page opened on the same computer could point its domain at 127.0.0.1 (DNS rebinding) and read from and post to the API. While the service listens on loopback with no token, a request whose `Host` or `Origin` header does not name this machine now gets `421`; `HYDRA_UMC_ANOMALY_DETECTOR_ALLOWED_HOSTS` lists other names to accept (comma separated). A service with a token is not affected.

- **A number too large for a float is refused instead of failing with an overflow:** every check of a finite number now goes through one helper, and a test keeps `math.isfinite` from being called anywhere else in the package.

## [0.2.7] - Oversized numbers refused, secret files with a byte order mark and a higher coverage floor

- **The coverage floor of the tests follows the measured value:** it goes from 92 to 95 percent, so a drop in the coverage of the tests is caught by the CI.
- **A number larger than a float in the settings of the diagnosis, of the order tracking, of the robust baseline or in a sample rate is refused instead of ending in an unhandled error:** JSON allows integers of any size, and checking that one is finite raised an overflow error. The machine description, the settings of the diagnosis and the reading of a spectrum are now covered by tests of every refusal.

- **Token and password files saved with a byte order mark are read:** a file written by an editor of Windows as "UTF-8 with BOM" kept the mark in front of the secret, so the credential was refused or could not be sent in a header. The mark is dropped now; a file in another encoding (UTF-16) is refused with a clear message. The same holds for the identity key file of the server (shared module of the SDK).

## [0.2.6] - Retried slow or cut answers and honest no-signal and stale series

- **A slow, reset or cut answer is retried and reported instead of ending the pass:** a timeout or a cut while an answer of the data lake or of the job dispatcher was being read, or an answer that is not JSON, escaped as an unhandled error, so one bad answer skipped every remaining series of that pass or ended the command with a traceback.

- **A silent or vanished series is no longer shown as healthy:** a window with almost no signal (its RMS below `noSignalFraction`, 0.05 by default, of the training windows) is reported as `no_signal` (`/detect` adds `noSignal`), and a followed series with nothing scored for `staleAfterS` seconds (by default ten window lengths, at least 60 s) replaces its retained verdict with `stale`. Both are on by default and can be set to 0. Baselines saved earlier still load and give no `no_signal` until fitted again. The server has to know the two new words. Synthetic signals only.

## [0.2.5]

- **A sampling rate that the time stamps of DATALAKE cannot carry is refused at start-up (`--follow-config`):** time stamps are whole milliseconds, so at 2000 Hz or 800 Hz no run of evenly spaced samples ever reached a window and the series waited without an error; the command now exits with code 2 and names the rate, its period and the accepted spacing. Tests cover the accepted and the refused rates and the follower.
- **Comments describe what the code does, not what it used to do:** the docstrings and notes of `baseline.py`, `detector.py`, `main.py`, `metrics.py` and `tests/test_metrics.py` say the present behaviour and the reason for it. Comments only: no behaviour changes.
- **The SDK pin and the shared tools are up to date:** the SDK dependency names the newest release tag, and the shared tools are the canonical copies again.
- **A relative floor for the spread of each bin, off by default (`--relative-floor`, or `relativeFloor` in the detector configuration file):** a fraction from 0 to 1 of the level of each frequency bin below which its spread is never taken. A very steady motor has a spread so small that the smallest change of load scores in the hundreds, and the absolute floor cannot tell a quiet bin from a loud one; with 0.05, a bin is never judged on less than 5 % of its own level. A value outside 0 to 1 is refused at start. The minimum of ten windows and the sample standard deviation were already the default; the quantile threshold and the normalisation by amplitude need recordings of a real motor and are not part of this step, and no threshold is claimed for any real machine. `tests/test_relative_floor.py` (10 tests, synthetic motors with a seed: simulator evidence only).
- **A short-time spectrogram and a finder of transients (`spectrogram.py`):** `compute_spectrogram` cuts a signal into overlapping Hann-windowed frames and gives the amplitude of each frequency in each frame (`frame_energy`, `band_energy`); `find_transients` flags the frames whose energy, in the logarithm, is more than a threshold of robust deviations (median and MAD) above the median, and says nothing when the frames are too alike to judge. A knock that the whole-window spectrum averages away shows up in a few frames. 11 tests on simulated signals; nothing here has been checked on a machine.

- Build version synchronized with `hydra-umc.project.json` and the repository-native version source.
- **A simulation bench for the service loop:** `tests/test_simulation_bench.py` runs the real follower, registry and data lake client against a seeded fleet of synthetic motors, a real HTTP stand-in of the data lake and a real TCP stand-in of the broker, with a wearing bearing, a data lake that is down or refuses the verdicts, a broker that refuses the connection, a hole in the sampling and a sensor that sends a value that is not a number. The workflow "Simulation bench" runs it on every change and `docs/SIMULATION.md` describes it. The manifest now declares the evidence level `simulator`.
- **The coverage of the tests is measured on every change:** the workflow "Coverage floor" runs the whole suite under line and branch coverage and fails when it falls under 92 %.
- **The MQTT publisher and the metrics text are tested at their edges:** `tests/test_mqtt_and_metrics_edges.py` checks packets over the size the standard allows, a broker that is not there, an answer that is not CONNACK, every refusal code, a broker that hangs up half way, TLS against a plain-text broker, and the escaping of the labels of the metrics.

## [0.2.4] - Fit without a baseline and more tests of the start

- **README: the platform statement:** a note says that where the README speaks of the CM5 it means the pilot bench that runs today, and that the target platform of HYDRA-UMC, an NVIDIA Jetson Orin NX 16 GB, is a design that has not been built or tested.
- **The follower can fit a series that has no baseline when it starts, from a training range of its own (`fitOnStart`, off by default).** In the follow configuration, `fitOnStart: true` and a `train` object on a series (`start` and exactly one of `end` or `before`, unix ms, and optionally `maxPoints`) make the follower read that healthy history from DATALAKE at start-up and fit the detector of the series with it, saving the baseline when `--baseline-dir` is set. A series that already has a baseline is not touched, the follower never refits later on its own, and a series that cannot be fitted is logged and counted (`fittedOnStart`, `fitErrors` in `GET /stats`) and stays unfitted. A bad switch or range is refused when the configuration is read. `tests/test_follower.py` gains 19 tests (switch off, fit from the configured range only, no refit, too few windows, DATALAKE down, saved baseline restored by a restart, every bad range).

- **The rest of the start of the service is tested:** `tests/test_main_start_edges.py` checks the options that stop the start with exit 2 (diagnosis and order-tracking settings, a window the FFT does not know, a token that is unreadable or short, an address that is not loopback, an identity key that cannot be read, a training end both inclusive and exclusive, the data lake options that go together), a fit from the data lake that works (reported, baseline saved, restored at the next start), one cut short, one whose baseline cannot be saved, the series restored from a folder, and the follow mode with and without alarms and the fleet view. The server, the follower and the publisher are stand-ins: nothing listens and nothing is sent. Coverage of `main.py` 79 to 98 %.
- **The start of the service is tested:** `tests/test_main_start.py` (31 tests) checks where the tokens of the data lake come from (the file of the configuration, the environment, the `_FILE` twin of a variable), what the detector configuration file may hold (unknown keys, a value that is not an object, a wrong `rul` or `rulMinPoints`, an unknown scoring), every option combination that stops the start with exit 2 before anything listens, a fit from the data lake or a stored baseline that fails (exit 1), and the normal start with a stand-in server: loopback by default, reads protected as soon as there is a token or the identity of the server, and the switches that leave them open on purpose. Line coverage of `main.py` goes from 58 % to 79 %.

- **The identity of the server is tested at its edges:** `tests/test_server_identity_edges.py` (60 tests) checks every reason a token is refused (shape, header, algorithm, signature, expiry, claims), the key files, the choice of key by flag or environment, the decision of `accepts` for each method and role, and the probe and its command line against a small local service. Line coverage of `server_identity.py` goes from 71 % to 98 %.

## [0.2.3] - The verdict of each series can be left for the server, off by default (publishVerdicts): when the verdict of a series changes (the first one counts) the follower publishes a retained anomaly-verdict/1 message at... (and 3 more changes)

- **The verdict of each series can be left for the server, off by default (`publishVerdicts`):** when the verdict of a series changes (the first one counts) the follower publishes a retained `anomaly-verdict/1` message at `<topicPrefix>/verdict/<sourceId>/<kind>/<field>` with `normal`, `suspect` (the score is at `suspectRatio` of the threshold or more, 0.8 by default) or `anomalous`, so HYDRA-UMC-SERVER can keep the latest verdict of every series and tell the voice interface about a change. 4 new tests (275 in all).

- **The build test of the repository compiles only on CI or when allowed:** for the stacks that compile (`rust`, `go`, `android`, `flutter`, `firmware-c`), `tools/build_test.py` prints `BUILD_TEST=SKIPPED` with exit status 2 on a plain PC, never a pass; `ALLOW_LOCAL_BUILD=1` allows it and a CI runner always may. The `python` and `node` stacks are not locked.

- **The identity of HYDRA-UMC-SERVER, off by default (`--identity-key-file FILE`, or `HYDRA_UMC_ANOMALY_DETECTOR_IDENTITY_KEY_FILE`):** the service verifies the signed token (HS256 JWT with `exp`, `username` and `role`) that the server issues at login and accepts it next to its own token. A viewer may read but not change, and a request with no credential is refused even on loopback, `GET /health` and `GET /stats` included: nothing is open. An address that is not loopback no longer needs a token of the service. The key is the signing key of the server, read from a file that only the group of the service may read, at least 32 characters; without the switch nothing changes. `server_identity.py` is the canonical copy of the SDK, and `python -m hydra_umc_anomaly_detector.server_identity probe --port PORT` is the probe of a container, which signs a short-lived token of its own with the same key file.

- **The manifest declares the uniform `GET /health` route:** `service.health_path` is `/health` now. The route stays closed (404) until the service switch opens it, and the health checks of the server and of the family ask `/stats` after a 404 on `/health`.

## [0.2.2] - An exclusive end for the training window: --train-before (and before in DatalakeClient.query, fetchwindows and fetchwindowschecked) reads the half-open window [start, before) that the data lake already understands, so the... (and 2 more changes)

- **An exclusive end for the training window:** `--train-before` (and `before` in `DatalakeClient.query`, `fetch_windows` and `fetch_windows_checked`) reads the half-open window `[start, before)` that the data lake already understands, so the point on the boundary between two shifts or two days is never counted twice; `--train-end` stays inclusive and sending both is refused. 4 new tests on the edge, with a fake data lake that applies `before` like the real one.

- **A uniform `GET /health`, closed by default:** `serve --health-open` (or `HYDRA_UMC_ANOMALY_DETECTOR_HEALTH_OPEN=1`) makes the service answer `GET /health` with `{"status": "ok", "service": ..., "version": ...}`, the same body in every service of the family, so a watchdog reads the health of any of them the same way. Without the switch the route answers `404` like a route that does not exist. A caller that is not on loopback must present the bearer token of the service (a service started without a token never answers one). The body carries no path, configuration or secret; the health path the manifest declares does not change.

- **A diagnosis by the characteristic frequencies of a machine, and order tracking, both off by default (`diagnosis` and `orderTracking` in `--detector-config`):** with the bearings (balls, ball and pitch diameter, contact angle), the belt and the gears of a machine written in the file, `POST /diagnose` takes a window and the shaft speed and names what a peak may mean (BPFO, BPFI, BSF and cage of each bearing, belt, gear mesh, shaft speed) in en, es, de, fr, it, ja, zh or pt, with its harmonics and a confidence; a peak counts for the nearest line only. With a speed per sample and `orderTracking.enabled`, the window is re-sampled by angle first, so a speed that changes keeps the peaks sharp and a baseline made on orders does not call a new speed an anomaly. 17 new tests, all on synthetic signals: nothing was run on a real machine, and the tolerances and ratios have to be tuned with real recordings.

## [0.2.1] - A fleet view with the last score and drift per series and maintenance proposals sent to the dispatcher after sustained drift

- **A fleet view and maintenance proposals, both off by default (`fleet` and `maintenance` in `--follow-config`):** `GET /fleet` shows, for every followed series, the last anomaly score and how far the newest scores have drifted from a healthy reference (the baseline mean of its drift monitor, or the first scores seen). With `maintenance.mode` set to `propose`, a drift that is sustained (a number of evaluations and a time, both in the file) sends one proposal of a maintenance order to HYDRA-UMC-JOB-DISPATCHER, where a person decides; the detector never creates or runs an order and never stops a machine. A configuration with `maintenance` but without `fleet.enabled`, a mode other than `off` or `propose`, or a dispatcher off this machine over plain HTTP is refused at start. 25 new tests.

- **A robust scoring that finds its own threshold (`"scoring": "robust"` in `--detector-config`, off by default):** the original score is still the default and nothing about it changes. The robust one takes the log10 of the magnitudes after dividing the spectrum by the RMS of the window (a louder machine is not an anomaly), compares every bin with the median of the healthy windows and a spread that is the larger of the MAD times 1.4826 and the distance between the 10th and the 90th percentile divided by 2.5631 (so a peak that wanders in and out of a bin because the speed varies is not called "never there"), counts only a bin that is higher than usual (`side: "up"`; a deep null of the noise in a healthy window is not a fault; `"both"` counts either direction), optionally scores `bands` contiguous bands by the root of the mean of their squares, and gets its threshold from the data: every third healthy window (`validationFraction`) is held out, the baseline is made with the rest, the held-out windows are scored and the threshold is their `quantile` (0.99) times `margin` (1.5). Hann and Welch windows work as before. The threshold, the settings and the counts go into the saved `.npz`, so the file says by itself how to use it; a baseline of one scoring is refused by a detector of the other, and the files of the original scoring are the files they always were. `GET /stats` names the scoring only when it is not the original. The `robust` object of the file takes `quantile`, `margin`, `validationFraction`, `bands`, `side`, `normalize`, `minWindows` (20 or more), `energyFloor` and `minScale`.
- **`GET /metrics` in the text format of Prometheus:** the version, the uptime, the responses by class of status (2xx to 5xx) and the health, the aggregate of the checks of the service; only numbers about the service, never a path, an address, a token or a body. Behind the bearer token when the service protects its reads. The code is the canonical `service_metrics.py` of HYDRA-UMC-SDK, copied byte for byte. 4 tests against a real server.

## [0.2.0] - Remaining useful life, off by default

- **Remaining useful life (off by default):** `serve --rul` (or `"rul": true` in `--detector-config`; `--rul-min-points` / `rulMinPoints`, 8 by default and at least 3) turns on `POST /rul`. Given `points` (`t` in seconds, `score`) and a `limit`, it fits the trend of the scores with the Theil-Sen method (the median of the slopes between every two points, so a few wild points do not bend it) and answers `status` (`insufficient_data`, `not_rising`, `limit_reached` or `estimated`), the slope per day, the fitted value now and `daysToLimit` with a range (`daysLow`, `daysHigh`, from the 25th and 75th percentile of the slopes). It keeps nothing and changes nothing; it needs the token when reads are protected, and the route answers 404 while the switch is off.

## [0.1.9] - The tuned values in a file, a baseline of ten healthy windows with the sample spread, the Welch window and the universal README

- **The tuned values of the detector live in a file:** `--detector-config FILE` (JSON with `threshold`, `window`, `minWindows`, `ddof`, `sampleRate`, `legacyBaseline`) sets what the flags set, and a flag given on the command line wins; `--min-windows` and `--ddof` are new flags. An unknown key or an unreadable file stops the start.

- **A baseline needs ten healthy windows and uses the sample spread:** a baseline fitted from two windows with the population standard deviation underestimated how much a healthy motor varies and raised false alarms. A fit now asks for at least 10 windows and divides by n-1 (`ddof=1`); the threshold is unchanged, so a real anomaly is not hidden. `serve --legacy-baseline` (or `AnomalyDetector(legacy_baseline=True)`, or `min_windows=2, ddof=0` in `fit_baseline`) restores the earlier fit. Baselines already saved keep working as they are.

- **`--window welch`:** averages the power of overlapping Hann segments (half the window long, half overlapped), which makes the magnitudes of a healthy signal vary far less from one window to the next than a single periodogram does; the price is half the frequency resolution. A baseline remembers it like the other windows, a detector with another window refuses it, and the default stays `none`. Recalibrate `--threshold` with real healthy recordings before trusting it.
- **README in the universal layout:** the README and its seven translations follow the layout that the four families share (22 sections in a fixed order), with an architecture picture and a repository-structure picture drawn from `docs/architecture.json` and `docs/structure.json`; the CI validator checks both pictures and the file tree. Where the repository has a service or an MQTT transport, the README now says how to start it and which environment variables it reads.

- **The layout of the README is checked in the CI:** the validator runs `tools/universal_readme_check.py` and lists, as a warning, what differs from the universal layout of the README.

## [0.1.8] - Continuous service mode (`--follow-config FILE`) and one detector per series

### Firmware and protocol

- **Continuous service mode (`--follow-config FILE`).** The detector can follow the series named in a JSON file: it reads each one from DATALAKE as it grows, cuts it wherever the sampling is irregular, scores every complete window with the detector of that series, writes the verdict back as a sample of kind `anomaly_score` and, with `mqtt` configured, publishes a retained state message on every change of state and an alarm for every anomalous window (`follower.py`, a minimal MQTT 3.1.1 publisher in `mqtt_publish.py`, no new dependency). `GET /stats` shows how the loop is doing. The DATALAKE client now sends the read and ingest tokens of the roles and can write a sample.

### Programs and windows

- Realistic fixtures (`tests/realistic_signals.py`: wandering speed, changing load, a second harmonic, pink noise) and a measurement of the false alarm rate: with a few hundred training windows a healthy machine never reaches the default threshold, with only 20 windows and a very variable machine 1 to 12 healthy windows in a hundred are flagged (a test records that, and the aim of under 0.1 % is an expected failure until the threshold follows the variation of the machine).
- The README no longer says the interfaces cannot reach the detector over CORS: DASHBOARD-AI reads it through HYDRA-UMC-SERVER, same origin.
- **An optional Hann window** (`--window hann`; the default `none` is the original behaviour): the mean is removed, a periodic Hann window is applied before the FFT and the magnitudes are scaled so a sine of amplitude A peaks near A. A frequency between two bins leaks far less. The numbers differ, so a baseline remembers the window it was made with (older files load as `none`), a detector refuses to restore a baseline made with another window, `GET /stats` reports the window, and the threshold has to be recalibrated with real healthy recordings before Hann is trusted.
- **The training history from DATALAKE is looked at, not only read**: `fetch_windows_checked()` pages the read (DATALAKE answers the oldest points first, up to its limit), removes repeated timestamps, cuts the series wherever two neighbours are not about `1/sample-rate` apart and makes windows inside each uninterrupted run only; it says how many points, pages, repeats, cuts and dropped samples there were, and when it stopped at `--max-train-points`. New `--train-start`, `--train-end` and `--max-train-points`.

### Tests, builds and checks

- A `Dockerfile` like the rest of the family (a non-root user, a volume for the baselines, a health check); inside a container the service needs its bearer token, as it does for any address that is not loopback.
- **One detector per series.** `POST /detectors/{sourceId}/{kind}/{field}/fit`, `.../detect`, `.../drift/init`, `.../drift/observe` and `GET /detectors` give each series its own baseline, model version, drift monitor and lock, because a motor and a spindle do not vibrate alike and one shared baseline called the other anomalous. A series is created by its first successful fit (a failed fit takes no place), at most `--max-series` (default 64) exist, scoring a series that was never fitted is `409` and never a verdict from another baseline, and fitting a series never touches another or the shared one. Writing needs the token, scoring only with `--protect-reads`. `--baseline-dir` saves one baseline per series (named by a digest of the key, so a name never becomes a path) and restores them at start. The original routes are unchanged. `AnomalyDetector.sample_rate` is now a property. 23 new tests (112 in all).
- 14 new tests (87 in all).
- Building no longer changes the version; raising it is the explicit `bump` command (`python tools/hydra_project_tool.py bump`). The build scripts only report the version they built, and CI fails if a build script runs a bump.
- The build and run scripts use the Python of the `.venv` directly instead of an activate script, and create the venv with the `py` launcher when there is one; CI fails if a script activates a venv.
- Added `tools/hydra_project_tool.py`: the same `validate`, `test`, `version`, `status` and `bump` commands in every repository. The checks run with `HYDRA_UMC_CI=1` and fail if the version changes; only `bump` changes it.

### Other changes

- **Reads are protected by default.** Whenever a token is set, `POST /detect` (and the per-series scoring and listing routes) demand the Bearer token as the writing routes do; only `GET /stats` stays open. `--no-protect-reads` or `HYDRA_UMC_ANOMALY_PROTECT_READS=0` leave reads open on purpose, `HYDRA_UMC_ANOMALY_PROTECT_READS=1` refuses to start without a token, and without a token (loopback only) there is nothing to demand.
- **A bearer token for the writing routes**: `--token-file` (or `HYDRA_UMC_ANOMALY_TOKEN`, at least 16 characters) makes `POST /baseline/fit`, `/drift/init` and `/drift/observe` demand it; `/detect` and `GET /stats` stay open. A non-loopback `--addr` is refused without a token.
- The banner follows the animated style of the ecosystem banners, with the name, the kind and the technologies of the project.

## [0.1.7]

- Maturity is functional: nothing here has been verified on real hardware yet.
- The READMEs say, in the eight languages, what is planned and what has only been tested against fakes, emulators or fixtures, and carry a short safety and security status note.

## [0.1.6]

- Build version synchronized with `hydra-umc.project.json` and the repository-native version source.
- The licence is written as GPL-3.0-or-later in every header and in the package metadata.

## [0.1.5] - Bad input gets an answer, a baseline stays tied to its sample rate, a writable state directory

- **HTTP service:** a window with non-numeric elements (`{"windows": [{"a": 1}]}`) or an infinite `windowSize` made the handler raise and the server closed the connection without any reply; both are now a clean 400, and `NaN`/`Infinity` constants in a request body are refused. A refit no longer blocks scoring while its FFTs run (the heavy work happens before taking the lock).
- **Drift monitor:** it is tied to the model it was initialized for; after a refit `/drift/observe` answers 409 until `/drift/init` is called again, instead of comparing new scores with the previous model's reference.
- **Sample rate:** restoring a saved baseline under a different `--sample-rate` is refused with a clear message (it used to compare bins that do not correspond and report a false frequency).
- **Persistence:** a failure to save the fitted baseline at startup is a one-line error instead of a traceback, and the systemd unit gets `StateDirectory=hydra-umc-anomaly-detector` and passes `--baseline-path /var/lib/hydra-umc-anomaly-detector/baseline.npz`, because `ProtectSystem=strict` made the path in the README unwritable.
- **Metrics:** `false_positive_rate` and `specificity` next to precision, which is perfect for a detector that never raises an alarm.
- **Docs:** the threshold docstring now says it was checked only on fixtures with fixed amplitude, phase and bin-exact frequency and must be recalibrated on real recordings; the API reference lists `calibrationWindows`, the 500 on a failed save and the new rules; the changelog no longer claims the version script carries into MAJOR; the README uses the writable baseline path (73 tests).

## [0.1.4] - Durable baseline file, idle connections dropped, Portuguese README

- **Durable baseline file:** `--baseline-path` wrote the fitted baseline in place, so a power cut or a full disk in the middle of the write (a CM5 is power-cycled) left a truncated file that `load_baseline()` refused, and the last good baseline was lost with it. The file is now written next to its target, flushed and fsynced, then renamed over it (and the directory synced where the OS allows), so the previous baseline stays intact until the new one is complete; a failed write removes its temporary file and leaves the old one untouched.
- **Idle connections are dropped:** the HTTP handler had no connection timeout, so a client that opened a connection and sent nothing (or sent a body one byte at a time) held a handler thread forever. A silent client is now dropped after 15 seconds; the limit covers socket I/O only, never the time a request spends computing.
- **Tests:** new tests cover the atomic save (no temporary file left, replacing an existing file, a write that fails midway keeps the previous baseline) and the dropped idle connection, 67 in total.
- **Docs:** the README test count is corrected and a README in Portuguese (`README_por.md`) joins the other translations.

## [0.1.3]

- **Calibration provenance:** a fitted `Baseline` now records how many
  healthy windows and which sample rate it was calibrated from. The
  numbers are persisted with the baseline (files saved before this load
  as "unknown", never guessed), carried on every `Verdict`
  (`calibration_windows`) and returned by `POST /detect` as
  `calibrationWindows`, so an alarm can be explained and reproduced.
- README versioning bullet updated in all seven languages.

## [0.1.2] - Real DATALAKE client, persisted baseline, and a public-doc fix

- **Fixed a stale doc reference:**
  `detector.py` (two sites) and this file pointed a reader at a tracking
  file that doesn't exist anywhere in this repo - a stale/broken
  reference, not a link to a real document. Replaced with the same
  explanation inline: a trained ML model needs real labeled field data
  to train and validate against, which doesn't exist yet, so that stays
  deliberately deferred future work.
- **New `datalake_client.py`** (`DatalakeClient`, `fetch_windows()`) -
  this project's own README describes running "on telemetry
  HYDRA-UMC-TELEMETRY-COLLECTOR already wrote there", but no code
  anywhere in this repo ever actually queried HYDRA-UMC-DATALAKE - today
  that meant pasting raw arrays into `POST /baseline/fit`/`POST /detect`
  by hand. Same shape (and the same transient-network retry already
  landed this session) as HYDRA-UMC-PRODUCTION-REPORTS' own
  `datalake_client.py`. `fetch_windows()` chunks DATALAKE's real,
  timestamp-ordered points into the fixed-length windows
  `fit_baseline()`/`AnomalyDetector.score()` require, dropping a
  trailing partial window rather than crashing or silently comparing
  mismatched bin counts. New `--datalake-url`/`--source-id`/`--kind`/
  `--field`/`--window-size` flags fit a fresh baseline from real DATALAKE
  history at startup.
- **The fitted baseline can now survive a restart** (new
  `save_baseline()`/`load_baseline()` in `baseline.py`,
  `AnomalyDetector.restore()`) - the fitted
  baseline lived only in memory, forcing a re-run of
  `POST /baseline/fit` by hand after every service restart. New
  `--baseline-path` flag persists to a real `.npz` file on every
  successful fit and restores from it on startup (skipped if
  `--datalake-url` already fit a fresh one this run). `restore()`
  deliberately does not bump `model_version` - it's the same real model
  that already existed before the restart, not a new one. Real
  end-to-end tests prove both the CLI round trip and a live server
  persisting on a real `POST /baseline/fit`, not just the underlying
  save/load functions in isolation.
- **`.github/workflows/ci.yml`** - the real `tests/` pytest suite is now
  actually installed and run in CI, matching the fix already landed in
  sibling repos this session. This repo's own baseline workflow only ever
  compile-checked (`py_compile`) `.py` files - it never ran `pytest`, so a
  regression in `tests/` could be merged without CI ever failing. CI-only
  fix, no runtime code changed, no version bump.

## [0.1.1]

- **Fixed a real, intermittent connection reset on oversized requests.**
  Rejecting a request over the 1 MiB
  limit closed the connection without ever reading any of the declared
  body; once that body was larger than the OS socket buffer, the client's
  own in-flight write got cut off and it saw a raw `ConnectionAbortedError`
  instead of the intended clean `400`. Flaky by nature - it depended on how
  much the kernel had already buffered before the handler responded. Fixed
  by draining a bounded amount of the oversized body first, so the client
  always finishes sending before the response goes out.
- Build version synchronized with `hydra-umc.project.json` and the repository-native version source.

**Bounded HTTP input**

- Limits every JSON API request to 1 MiB and rejects negative, malformed or
  oversized `Content-Length` values before reading/parsing a request body.
  This prevents an accidental or hostile client from requesting an unbounded
  read on the detector service.

## [0.1.0]

- **`--addr` now defaults to `127.0.0.1`, not `0.0.0.0`** - this server
  has no authentication on any
  endpoint (`POST /baseline/fit` lets anyone reachable overwrite the
  statistical baseline this whole detector compares real readings
  against), and the old default bound to every interface. The real CM5's
  own systemd unit already passed `--addr 127.0.0.1` explicitly, matching
  every other internal-only API here (Datalake, Job-Dispatcher,
  Telemetry-Collector) - no real deployment's behavior changes, but
  running this tool bare (no systemd unit, a developer testing it
  locally) is now safe by default instead of silently wide open.
  `docs/API.md` updated to match, with an explicit warning on
  `--addr 0.0.0.0`.

## [0.0.9] - Reject non-finite scores and window samples before they poison a verdict

- **`fft.py`'s `compute_spectrum()`** now rejects a window containing NaN
  or Infinity before running the FFT. Python's `json.loads` accepts the
  non-standard `NaN`/`Infinity`/`-Infinity` tokens by default, so a
  client (or a corrupted telemetry replay) could put one straight into
  `POST /detect`'s `"window"` without ever hitting a JSON parse error.
  A single non-finite sample propagates into *every* bin of `rfft`'s
  output, and any comparison against a NaN score is `False` - the
  detector would have silently reported "not anomalous" instead of
  failing.
- **`drift.py`'s `DriftMonitor`** now rejects a non-finite baseline
  score, a non-finite `drift_ratio_threshold`, and a non-finite `score`
  passed to `observe()`. NaN/Infinity compare `False` against everything
  (including `<= 0`), so a poisoned baseline previously sailed straight
  past the "must be positive" guard and left every future
  `recent_mean / baseline_mean` permanently NaN - drift detection
  silently, permanently disabled by one bad sample rather than failing
  loudly on it.
- **`api.py`'s `_handle_drift_observe`** now catches the `DriftMonitorError`
  `observe()` can raise (it never used to raise at all) and returns a
  clean `400`, instead of the exception reaching an uncaught state in the
  request-handling thread.
- Verified with 6 new tests across `test_fft.py`, `test_drift.py` and a
  real end-to-end `test_api.py` round-trip (`json.dumps`/`json.loads`
  both pass the `NaN`/`Infinity` tokens through on this stdlib pairing,
  so the API-level tests exercise the actual wire behavior, not a
  simulation of it) - `pytest` (55 passed) and `tools/ci_validate.py`.

## [0.0.8] - Fixed a real version-mirror drift

- **`src/hydra_umc_anomaly_detector/__init__.py`**'s `__version__` had
  fallen one real build behind `pyproject.toml`/the manifest - a
  packaging tool that reads only `bump_manifest_version.py`'s own
  `native_version.file` (pyproject.toml) without also running this
  repo's separate `bump_version.py` (the one that keeps `__init__.py`
  mirrored) leaves the two drifting apart, exactly what happened here.
  Fixed via the real, intended sequence (`bump_version.py` then
  `bump_manifest_version.py --sync`), not a manual edit.

## [0.0.7] - Real ecosystem live-status opt-in

- **`hydra-umc.project.json`** declares its real `service.port` (8097)
  and `health_path` (`/stats`) - HYDRA-UMC-SERVER's ecosystem status
  endpoint now does a real HTTP GET against it (expecting 2xx) instead
  of only reporting static manifest metadata.

## [0.0.6] - Fixed a real unhandled-exception crash on malformed `/baseline/fit` and `/detect` requests

- **`src/hydra_umc_anomaly_detector/api.py`** - `_handle_fit()`'s and
  `_handle_detect()`'s inner `try`/`except`
  around the actual `detector.fit()`/`detector.score()` calls only caught
  `BaselineError` (plus `NotFittedError` in detect), but both real calls
  route through `fft.compute_spectrum()`, which raises a plain `ValueError`
  - not a `BaselineError` - for a window that is too short (fewer than 2
  samples), not 1-D, or non-numeric. A client `POST` like
  `{"window": [5]}` or `{"window": ["a", "b"]}` crashed the request thread
  with an unhandled exception instead of getting a clean 400. Both inner
  handlers now also catch `ValueError` and return the same clean 400 body
  the outer request-parsing errors already produce.
- 4 new regression tests in `tests/test_api.py` - real malformed HTTP
  bodies (a too-short window, a non-numeric window) sent to both
  `POST /baseline/fit` and `POST /detect`, asserting a clean 400 in every
  case rather than a crash. Full suite: 41 passed, 0 failed.

## [0.0.5] - Model versioning, real precision/recall metrics, simulated drift detection

- **Real model versioning** (`Verdict.model_version`/`threshold`, `AnomalyDetector.model_version`) - every real `fit()` call increments a monotonic version (0 = never fitted), and every `Verdict` now carries both the exact model version and threshold it was scored against - a caller can tell "this verdict came from the baseline fit before the motor was serviced" from "after". `POST /detect` includes both as new, additive response fields.
- **`metrics.py`** (new) - real `precision_recall()`/`PrecisionRecall` (precision/recall/F1 from a real confusion matrix). Turns this project's own prior prose claim ("healthy scored up to ~5.3, faulty scored in the hundreds") into a real, computed number: a new test proves 1.0 precision and 1.0 recall over the exact same synthetic healthy/faulty fixture `test_detector.py` already uses.
- **`drift.py`/`DriftMonitor`** (new) - a real, separate question from "is THIS window anomalous": has the RECENT rolling mean of scores drifted away from the baseline's own known-healthy mean - the kind of slow degradation (a loosening mount, a wearing bearing) that might never spike any single window above the anomaly threshold. New, additive `POST /drift/init`/`POST /drift/observe` endpoints. A real simulated-drift test ramps a fault component up gradually across 40 windows and proves the monitor stays quiet during real healthy priming and the earliest, lightest part of the ramp, then correctly flags the sustained trend once it's genuinely there - and honestly documents a real finding from running the simulation: this detector's own max-z-score design makes a *single* window's own anomaly flag trip earlier than the rolling drift signal for this fault shape, so `DriftMonitor`'s real value here is a robust, sustained-trend confirmation, not a leading indicator.
- 18 new tests (`test_metrics.py`, `test_drift.py` new, plus additions to `test_detector.py`/`test_api.py`) = 37 total. Shared synthetic signal generators were factored out into `tests/signal_fixtures.py` so `test_detector.py`, `test_metrics.py` and `test_drift.py` all test against the exact same real healthy/faulty fixture.
- Real verification beyond the test suite: ran a real `DetectorServer` end-to-end - fit, scored a healthy and a faulty window (confirming `modelVersion`/`threshold` on both), initialized a drift monitor and confirmed it stays quiet on real healthy scores then flags real elevated ones.

## [0.0.4]

- Build version synchronized with `hydra-umc.project.json` and the repository-native version source.

## [0.0.3]

- Build version synchronized with `hydra-umc.project.json` and the repository-native version source.

## [0.0.2] - Real FFT + statistical anomaly detection + HTTP API

- **`src/hydra_umc_anomaly_detector/fft.py`** - real FFT-based spectrum
  computation (`numpy.fft.rfft`), DC bin genuinely dropped. Verified
  against a known synthetic sine wave - the detected peak frequency
  matches the signal's actual frequency, not just "runs without error".
- **`src/hydra_umc_anomaly_detector/baseline.py`** - `fit_baseline()`
  builds a real per-frequency-bin statistical profile (mean/std) from
  known-healthy signal windows, with a `min_std` floor that prevents a
  real division-by-zero when a bin happens to be constant across every
  training window.
- **`src/hydra_umc_anomaly_detector/detector.py`** - `AnomalyDetector`:
  fits a `Baseline`, scores a live window by its worst (max) per-bin
  z-score. Honest naming in the code's own docstring: this is real
  classical signal-processing/statistics, not a trained neural network -
  the README says "AI-driven"; what's actually running today is FFT +
  z-score against a learned baseline. The default threshold (10.0) was
  set from real empirical separation, not guessed - see the module's own
  docstring for the numbers from this project's synthetic
  healthy-vs-faulty test fixtures (an earlier default of 4.0 was found,
  via the tests, to false-positive on genuinely healthy signals because
  a max-over-~250-bins statistic combined with a modest training-set
  size naturally runs higher than a single-bin "4 sigma" intuition
  suggests).
- **`src/hydra_umc_anomaly_detector/api.py`** - plain JSON/HTTP surface
  (stdlib `http.server`): `POST /baseline/fit`, `POST /detect`,
  `GET /stats`. Guards the shared `AnomalyDetector` with a real
  `threading.Lock` (learned from the same cross-thread issue found and
  fixed in HYDRA-UMC-DATALAKE's `TimeSeriesStore` this same session).
- **`src/hydra_umc_anomaly_detector/main.py`** - now wires the detector
  to the API and starts a real HTTP server, instead of only printing
  identity and exiting.
- Added `numpy` as the package's first real runtime dependency, and
  `pytest` as a real dev dependency - `build.sh`/`build.bat` now install
  both and run the real test suite as part of a normal build.
- Verified for real: 19 `pytest` cases across fft/baseline/detector/api,
  including the two that matter most for this project's actual promise -
  a synthetic signal carrying a real extra harmonic (standing in for a
  bearing-defect frequency) is flagged anomalous, a genuinely
  healthy-looking signal is not, with a wide, empirically-measured
  separation margin (healthy scores up to ~5.3, faulty scores in the
  hundreds, at just 10 training windows). Additionally smoke-tested the
  installed CLI entry point end-to-end: real `curl` requests fitting a
  baseline then detecting both a healthy and a faulty signal, correctly
  classified, with the faulty case's `worstBinFreqHz` landing within 1 Hz
  of the actual injected fault frequency.
- What's still not real, on purpose, and deliberately deferred future
  work: a trained ML/deep-learning model (this is classical FFT +
  statistics, a real foundation for one, not one itself), RUL (Remaining
  Useful Life) estimation, and reading real telemetry from
  HYDRA-UMC-DATALAKE (this detector takes signal windows directly via
  its API today, not a live query against stored history).

## [0.0.1] - Initial scaffolding

- **`src/hydra_umc_anomaly_detector/main.py`** - minimal real entry point. No detection logic yet - statistical/ML-based anomaly detection over HYDRA-UMC-DATALAKE's own telemetry lands in a later pass.
- **`pyproject.toml`** - packaging metadata, no runtime dependencies yet.
- **`bump_version.py`** - ecosystem-standard bump script.
- **`build.sh` / `build.bat`**, **`run.sh` / `run.bat`** - venv creation, editable install, compile-check, and entry-point execution.

## Earlier history

### Documentation - Real HTTP API reference

- **`docs/API.md`** (new) - every real endpoint (`POST /baseline/fit`,
  `POST /detect`, `GET /stats`) documented from the actual handler code in
  `api.py`: request/response bodies, status codes, and what the response
  fields (`score`, `anomalous`, `worstBinFreqHz`) actually mean per
  `detector.py`. Verified live against a real running server, not just
  read from source. Documentation-only - no code changed, no version bump.
