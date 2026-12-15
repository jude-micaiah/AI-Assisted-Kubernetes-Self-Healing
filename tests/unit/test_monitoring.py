"""Unit tests for monitoring orchestration and recovery cooldown."""

from unittest.mock import patch

import pytest

from self_healing import main as controller


class StubModel:
    def predict(self, frame):
        return [-1]


ANOMALY = {
    "up": 1.0,
    "request_rate": 5.0,
    "error_rate": 0.25,
    "average_latency": 0.5,
}

NORMAL = {
    "up": 1.0,
    "request_rate": 5.0,
    "error_rate": 0.0,
    "average_latency": 0.05,
}


def run_monitor_sequence(observations, times=None):
    """Execute a controlled monitoring sequence without real API calls."""

    events = []
    actions = []

    sequence = iter(observations)
    ticks = iter(times or [1000.0] * 100)

    def fake_observe():
        return next(sequence)

    def fake_sleep(_):
        if len(events) >= len(observations):
            raise StopIteration("Monitoring sequence completed")

    def fake_remediate(execute=False):
        actions.append(execute)
        return "dry_run"

    with patch.object(controller.joblib, "load", return_value=StubModel()), \
         patch.object(controller, "observe", side_effect=fake_observe), \
         patch.object(controller, "remediate", side_effect=fake_remediate), \
         patch.object(controller, "log_event", side_effect=events.append), \
         patch.object(controller.time, "monotonic", side_effect=lambda: next(ticks)), \
         patch.object(controller.time, "sleep", side_effect=fake_sleep):

        with pytest.raises(StopIteration):
            controller.monitor(
                once=False,
                execute=False,
                interval=0
            )

    return events, actions


def test_one_anomaly_does_not_trigger_remediation():
    events, actions = run_monitor_sequence([ANOMALY])

    assert len(events) == 1
    assert actions == []


def test_two_anomalies_do_not_trigger_remediation():
    events, actions = run_monitor_sequence([ANOMALY, ANOMALY])

    assert len(events) == 2
    assert actions == []


def test_three_anomalies_trigger_one_remediation():
    events, actions = run_monitor_sequence(
        [ANOMALY, ANOMALY, ANOMALY]
    )

    assert len(events) == 3
    assert actions == [False]
    assert events[-1]["remediation"] == "dry_run"


def test_normal_observation_resets_counter():
    observations = [
        ANOMALY,
        ANOMALY,
        NORMAL,
        ANOMALY,
        ANOMALY,
    ]

    events, actions = run_monitor_sequence(observations)

    assert len(events) == 5
    assert actions == []


def test_cooldown_prevents_repeated_remediation():
    observations = [ANOMALY] * 6

    events, actions = run_monitor_sequence(
        observations,
        times=[1000.0] * 100
    )

    assert len(events) == 6
    assert actions == [False]


def test_monitoring_error_is_logged():
    events = []

    with patch.object(controller.joblib, "load", return_value=StubModel()), \
         patch.object(
             controller,
             "observe",
             side_effect=RuntimeError("Prometheus unavailable")
         ), patch.object(
             controller,
             "log_event",
             side_effect=events.append
         ):

        with pytest.raises(RuntimeError, match="Prometheus unavailable"):
            controller.monitor(once=True)

    assert len(events) == 1
    assert events[0]["event"] == "monitoring_error"
