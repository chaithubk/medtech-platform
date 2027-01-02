# Alarm requirements and tests

Which test shows that each alarm requirement holds, and what no test shows yet.

Educational demo on synthetic data, not for clinical use. It is inspired by IEC 60601-1-8 and not compliant with it. The limits and times are project choices. The rules are described in edge-analytics `docs/alert-debouncing-logic.md`.

Checked on 2026-12-27 against edge-analytics v2.12.0, clinician-ui v3.8.0, telemetry-cloud v3.1.0, telemetry-contract v3.2.0 and device-os 6fa7b51. Update a row when its test is renamed or its requirement changes.

| ID | Requirement | Tests | Covered |
|---|---|---|---|
| ALM-001 | One or two bad samples raise no sepsis alarm | edge `tests/test_patient_window.py`: `test_median_sample_ignores_up_to_two_bad_samples`<br>platform: *One bad sample raises no alarm* | Yes |
| ALM-002 | Slow sepsis raises the risk alarm within 18 samples (3 minutes at one sample every 10 s) | platform: *Slow sepsis raises the risk alarm within 3 minutes* | Yes, see note |
| ALM-003 | Each limit alarm raises and clears exactly at its configured values | edge `tests/test_alarm_engine.py`: `test_rule_raises_and_clears_exactly_at_its_limits`, `test_single_spike_raises_nothing` | Yes |
| ALM-004 | Limit alarms still raise while the risk output is unavailable: no model, no prediction schemas, no inference runtime, or scoring fails | edge `tests/test_main_loop.py`: `test_limit_alarms_work_without_a_model`, `test_scorer_crash_keeps_limit_alarms`, `test_missing_prediction_schemas_keep_limit_alarms`, `test_inference_import_failure_keeps_limit_alarms`, `test_model_load_exception_keeps_limit_alarms` (edge `main`, not yet released) | Yes, see gap 4 |
| ALM-005 | An alarm latches until acknowledged, and an acknowledged one ends when its condition clears | edge `tests/test_alarm_engine.py`: `test_unacknowledged_alarm_latches_until_acknowledged`, `test_acknowledged_alarm_stays_until_the_condition_clears`, `test_condition_returning_reopens_a_latched_alarm_but_not_an_ended_one`, `test_technical_alarm_does_not_latch` | Yes |
| ALM-006 | A patient change never moves an alarm to the new patient | edge `tests/test_alarm_engine.py`: `test_patient_change_never_moves_an_alarm` | Yes |
| ALM-007 | Unacknowledged alarms survive an edge restart | platform: *An alarm survives an edge crash*<br>device-os `device_scenarios.py`: `alarms` | Yes |
| ALM-008 | Stale and rejected vitals each raise a technical alarm | edge `tests/test_alarm_service.py`: `test_vitals_go_stale_and_recover`, `test_three_rejected_messages_in_a_row_raise_an_alarm` | Yes |
| ALM-009 | Expired, repeated and mismatched acknowledgements are rejected with a reason, and malformed ones are ignored | edge `tests/test_alarm_engine.py`: `test_rejected_acknowledgements_change_nothing`<br>edge `tests/test_alarm_service.py`: `test_invalid_acknowledgement_is_ignored` | Yes |
| ALM-010 | Acknowledging without signing in is refused and publishes nothing | ui `tests/test_acknowledge.py`: `test_without_a_session_nothing_is_published`<br>platform: *Only a signed-in nurse can end an alarm*<br>device-os `device_scenarios.py`: `alarms` | Yes |
| ALM-011 | The UI reports monitoring unavailable within 15 s of losing edge, never "no alarms" | ui `tests/test_alarms.py`: `test_silence_for_15_s_makes_monitoring_unavailable_and_keeps_the_alarms`<br>ui `tests/test_page.py`: `test_no_alarms_is_shown_only_while_edge_confirms_it`<br>platform: *Silence from edge is never shown as "no alarms"* | Yes |
| ALM-012 | Labels, order, colour and flash rate follow the display rules, and the page always says it is a demo | ui `tests/test_page.py`: `test_alarm_row_says_everything_in_words`, `test_only_unacknowledged_alarms_flash`, `test_page_always_says_it_is_a_demo`<br>ui `tests/test_alarms.py`: `test_order_is_priority_then_unacknowledged_then_oldest` | Partly, see gap 1 |
| ALM-013 | An unconfirmed acknowledgement never looks acknowledged | ui `tests/test_page.py`: `test_only_edge_can_show_an_alarm_as_acknowledged`, `test_no_confirmation_within_3_s_is_a_failure_and_the_alarm_keeps_flashing` | Yes |
| ALM-014 | An alarm is on screen within 1 s of the sample that raises it | platform: the step *a patient with a low oxygen alarm* | Yes |
| ALM-015 | Every alarm event the cloud receives is stored once and cannot be edited, and a gap in the sequence is reported | cloud `tests/integration/test_storage_schema.py`: `test_alarm_events_are_stored_once_and_listed_in_device_order`, `test_alarm_history_cannot_be_changed`<br>platform: *A database outage loses no alarm* | Partly, see gap 2 |
| ALM-016 | Losing the cloud does not delay or change a bedside alarm | device-os `cloud_flow.py`: `outage` | Partly, see gap 3 |
| ALM-017 | No other service account can write an alarm topic | device-os `scripts/test-broker-acl.sh`<br>platform: *The broker enforces the device's access rules* | Yes |
| ALM-018 | A hung UI is restarted by its watchdog | ui `tests/test_watchdog.py`: `test_a_hung_dashboard_stops_the_ping`<br>device-os `device_scenarios.py`: `ui_hang` | Yes |
| ALM-019 | A stopped heart or stopped breathing raises HIGH alarms on the second sample | platform: *A stopped heart raises HIGH alarms*<br>edge `tests/test_main_loop.py`: `test_a_stopped_heart_raises_high_alarms_and_no_risk_score`<br>contract `tests/test_vitals_limits.py`: `test_a_cardiac_arrest_is_a_valid_message` | Yes |
| ALM-020 | An impossible reading raises a technical alarm and no patient alarm | platform: *A broken sensor is not mistaken for a stopped heart* | Yes |
| ALM-021 | An acknowledged alarm alerts again when the patient gets clearly worse, also after an edge restart, but not for one bad sample | platform: *An acknowledged alarm alerts again when the patient gets worse*<br>edge `tests/test_alarm_engine.py`: `test_acknowledged_alarm_alerts_again_when_clearly_worse`, `test_restart_compares_an_acknowledged_alarm_with_its_limit` | Yes |
| ALM-022 | No sepsis risk is shown for vitals the model was not developed for | platform: *A stopped heart raises HIGH alarms*<br>edge `tests/test_main_loop.py`: `test_a_stopped_heart_raises_high_alarms_and_no_risk_score` | Yes |

Where the tests are:

- **platform**: scenarios in plain language in `tests/scenarios/features/whole_system.feature`, run by `tests/scenarios/run.sh` in the `E2E tests` job. These are the system-level tests.
- **device-os**: `tests/e2e/`, run on the booted image by the `QEMU smoke` and `Device to cloud` jobs.
- **edge, ui, cloud**: in their own repositories, run by their `CI Status` check.

## Hazards

| ID | Hazard | Cause | Control | What remains |
|---|---|---|---|---|
| HAZ-001 | A cardiac arrest raises no HIGH alarm. Staff saw `VITALS_STALE` (MEDIUM), then `VITALS_REJECTED` (LOW) | Up to contract v3.1.0 the limits described a living patient, so a heart rate of 0 made every service reject the message | ALM-019. Contract v3.2.0 accepts 0 as a measurement | The alarm needs 2 samples, so it comes up to 20 s after the heart stops at one sample every 10 s |
| HAZ-002 | A patient gets worse behind an acknowledged alarm and nobody is alerted. SpO2 acknowledged at 89% could fall to 31% in silence | Acknowledging had no limit | ALM-021. Each rule in edge `src/alarms/rules.json` has a `worse_by` distance, and a fall to 0 always counts | A slow fall smaller than `worse_by`, such as 89% to 85%, stays quiet. There is no reminder after a time |
| HAZ-003 | A faulty sensor looks like an arrest, or an arrest like a faulty sensor | One number carries both | ALM-020. 0 means that a working sensor finds nothing, an impossible value is rejected, and a disconnected sensor sends nothing | A source that wrongly sends 0 for a loose sensor causes a false HIGH alarm. This is chosen over a missed arrest |
| HAZ-004 | A sepsis score in the normal range reassures staff during an arrest | The model never saw such a patient | ALM-022. Edge withdraws the score and reports `degraded` | The score goes on the third sample, because edge scores the median of 5 |

A message cannot say that one sensor is disconnected while the others work. The whole sample is withheld, and staff see only `VITALS_STALE`. Fixing that needs a breaking contract change.

## Note on ALM-002

The first design expected the alarm by the 4th to 6th sample. Model v4 did that, but it also rated 38% of real patient hours as HIGH. Model v5 rates 13% as HIGH and climbs more slowly: after 10 healthy minutes, slow sepsis raises the alarm on the 17th sample. The limit alarms do not wait for the model. In the same test case, heart rate, oxygen and temperature raise theirs on the 2nd sample.

## Gaps

1. **ALM-012:** colours and flash rates are set in `clinician_ui/static/style.css` and no test reads them.
2. **ALM-015:** the cloud keeps the sequence numbers but does not report a gap. Someone has to look for it.
3. **ALM-016:** the test stops the cloud broker and checks that readings keep reaching the bedside. It raises no alarm during the outage. Alarms do not pass through the cloud, so none is expected to be affected.
4. **ALM-004:** the tests run in edge's unit tests. No platform or device scenario stops inference alone on a running stack, and a native crash or hang in LiteRT still stops the alarms (edge `docs/adr/ADR-004-alarms-independent-of-risk-path.md`).

There is no alarm sound. It is left out until there is target hardware to design it for.
