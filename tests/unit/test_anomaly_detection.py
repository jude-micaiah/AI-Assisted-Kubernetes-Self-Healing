"""Unit tests for Isolation Forest training and anomaly detection."""

import json

import joblib
import numpy as np
import pandas as pd
import pytest

from self_healing import main as controller


@pytest.fixture
def training_environment(tmp_path, monkeypatch):
    """Protect existing datasets, models, and incident logs."""

    dataset = tmp_path / "metrics.csv"
    model_path = tmp_path / "isolation_forest.joblib"
    log_path = tmp_path / "incidents.jsonl"

    monkeypatch.setattr(controller, "CSV", dataset)
    monkeypatch.setattr(controller, "MODEL", model_path)
    monkeypatch.setattr(controller, "LOG", log_path)

    return dataset, model_path, log_path


def create_dataset(rows=60, varied=True):
    """Generate reproducible synthetic monitoring observations."""

    rng = np.random.default_rng(42)

    if varied:
        request_rate = rng.uniform(2.0, 12.0, rows)
        average_latency = rng.uniform(0.02, 0.15, rows)
    else:
        request_rate = np.full(rows, 5.0)
        average_latency = np.full(rows, 0.05)

    return pd.DataFrame({
        "request_rate": request_rate,
        "average_latency": average_latency,
        "error_rate": np.zeros(rows),
    })


def test_model_trains_with_valid_dataset(training_environment):
    dataset, model_path, log_path = training_environment

    df = create_dataset()
    df.to_csv(dataset, index=False)

    controller.train()

    assert model_path.exists()
    assert log_path.exists()

    model = joblib.load(model_path)

    predictions = model.predict(df[controller.FEATURES])

    assert len(predictions) == 60
    assert set(predictions).issubset({-1, 1})


def test_training_rejects_insufficient_observations(training_environment):
    dataset, model_path, _ = training_environment

    create_dataset(rows=10).to_csv(dataset, index=False)

    with pytest.raises(
        ValueError,
        match="Insufficient varied active observations"
    ):
        controller.train()

    assert not model_path.exists()


def test_training_rejects_constant_features(training_environment):
    dataset, model_path, _ = training_environment

    create_dataset(rows=60, varied=False).to_csv(
        dataset, index=False
    )

    with pytest.raises(
        ValueError,
        match="Insufficient varied active observations"
    ):
        controller.train()

    assert not model_path.exists()


def test_training_removes_invalid_observations(training_environment):
    dataset, model_path, log_path = training_environment

    df = create_dataset(rows=60)

    df.loc[0, "request_rate"] = np.nan
    df.loc[1, "average_latency"] = np.inf
    df.loc[2, "request_rate"] = 0
    df.loc[3, "average_latency"] = -1

    df.to_csv(dataset, index=False)

    controller.train()

    assert model_path.exists()

    events = [
        json.loads(line)
        for line in log_path.read_text().splitlines()
    ]

    assert events[-1]["event"] == "model_trained"
    assert events[-1]["active_rows"] == 56


def test_trained_model_generates_valid_predictions(training_environment):
    dataset, model_path, _ = training_environment

    df = create_dataset(rows=80)
    df.to_csv(dataset, index=False)

    controller.train()

    model = joblib.load(model_path)

    sample = pd.DataFrame([{
        "request_rate": 5.0,
        "average_latency": 0.07,
    }])

    prediction = model.predict(sample)

    assert prediction.shape == (1,)
    assert prediction[0] in (-1, 1)


def test_training_rejects_nonpositive_observations(training_environment):
    dataset, model_path, _ = training_environment

    df = create_dataset(rows=60)
    df["request_rate"] = 0

    df.to_csv(dataset, index=False)

    with pytest.raises(
        ValueError,
        match="Insufficient varied active observations"
    ):
        controller.train()

    assert not model_path.exists()
