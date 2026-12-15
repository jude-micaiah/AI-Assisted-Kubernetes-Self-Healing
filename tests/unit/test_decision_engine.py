"""Unit tests for the AI-assisted recovery decision engine."""

from unittest.mock import Mock

import pytest

from self_healing.main import decide


@pytest.fixture
def normal_metrics():
    return {
        "up": 1.0,
        "request_rate": 5.0,
        "error_rate": 0.0,
        "average_latency": 0.05,
    }


def create_model(prediction):
    model = Mock()
    model.predict.return_value = [prediction]
    return model


def test_unavailable_service_does_not_trigger_recovery(normal_metrics):
    metrics = normal_metrics.copy()
    metrics["up"] = 0.0

    model = create_model(-1)

    status, candidate = decide(metrics, model)

    assert status == "alert_target_down"
    assert candidate is False
    model.predict.assert_not_called()


def test_idle_service_does_not_trigger_recovery(normal_metrics):
    metrics = normal_metrics.copy()
    metrics["request_rate"] = 0.0

    model = create_model(-1)

    status, candidate = decide(metrics, model)

    assert status == "idle"
    assert candidate is False
    model.predict.assert_not_called()


def test_normal_observation(normal_metrics):
    model = create_model(1)

    status, candidate = decide(normal_metrics, model)

    assert status == "normal"
    assert candidate is False
    model.predict.assert_called_once()


def test_anomaly_without_server_errors(normal_metrics):
    model = create_model(-1)

    status, candidate = decide(normal_metrics, model)

    assert status == "anomaly_no_server_errors"
    assert candidate is False


def test_anomaly_with_server_errors(normal_metrics):
    metrics = normal_metrics.copy()
    metrics["error_rate"] = 0.25

    model = create_model(-1)

    status, candidate = decide(metrics, model)

    assert status == "anomaly_with_server_errors"
    assert candidate is True


def test_server_errors_without_ai_anomaly(normal_metrics):
    metrics = normal_metrics.copy()
    metrics["error_rate"] = 0.25

    model = create_model(1)

    status, candidate = decide(metrics, model)

    assert status == "normal"
    assert candidate is False
