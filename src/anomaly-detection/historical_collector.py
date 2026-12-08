import requests
import pandas as pd

from datetime import datetime, timedelta, timezone
from pathlib import Path


# Configuration
PROMETHEUS_URL = "http://127.0.0.1:9090"

OUTPUT_FILE = Path(
    "experiments/datasets/service_a_metrics.csv"
)

STEP = "15s"
COLLECTION_MINUTES = 30


# Prometheus monitoring queries
METRICS = {
    "request_rate": (
        'sum(rate(service_a_requests_total{'
        'job="service-a",endpoint="/"}[1m]))'
        ' or vector(0)'
    ),

    "error_rate": (
        'sum(rate(service_a_requests_total{'
        'job="service-a",status=~"5.."}[1m]))'
        ' or vector(0)'
    ),

    "average_latency": (
        'sum(rate(service_a_request_duration_seconds_sum{'
        'job="service-a",endpoint="/"}[1m]))'
        ' / clamp_min('
        'sum(rate(service_a_request_duration_seconds_count{'
        'job="service-a",endpoint="/"}[1m])), 0.000001)'
        ' or vector(0)'
    )
}


def query_range(query, start, end):
    """Retrieve historical metrics from Prometheus."""

    response = requests.get(
        f"{PROMETHEUS_URL}/api/v1/query_range",
        params={
            "query": query,
            "start": start.timestamp(),
            "end": end.timestamp(),
            "step": STEP
        },
        timeout=30
    )

    response.raise_for_status()

    data = response.json()

    if data.get("status") != "success":
        raise RuntimeError(
            f"Prometheus query failed: {data}"
        )

    return data["data"]["result"]


def collect_metrics():
    """Collect, process, and save monitoring data."""

    print("\nAI-Assisted Kubernetes Self-Healing System")
    print("Historical Metrics Collector")
    print("------------------------------------------")

    end = datetime.now(timezone.utc)

    start = end - timedelta(
        minutes=COLLECTION_MINUTES
    )

    dataset = {}

    # Collect metrics from Prometheus
    for metric_name, query in METRICS.items():

        print(f"Collecting {metric_name}...")

        results = query_range(
            query,
            start,
            end
        )

        if not results:
            print(f"No data for {metric_name}")
            continue

        values = results[0]["values"]

        dataset[metric_name] = {
            int(timestamp): float(value)
            for timestamp, value in values
        }

    if not dataset:
        print("No metrics collected.")
        return

    # Create DataFrame
    df = pd.DataFrame.from_dict(dataset)

    df.index.name = "timestamp"

    df = df.sort_index()

    # Replace invalid values
    df = df.replace(
        [float("inf"), float("-inf")],
        float("nan")
    )

    required_columns = [
        "request_rate",
        "error_rate",
        "average_latency"
    ]

    # Ensure all required metrics exist
    missing_columns = [
        column
        for column in required_columns
        if column not in df.columns
    ]

    if missing_columns:
        print(
            "Missing metrics:",
            ", ".join(missing_columns)
        )
        return

    # Remove incomplete observations
    df = df.dropna(
        subset=required_columns
    )

    print("New observations:", len(df))

    # Create dataset directory
    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    # Preserve previously collected data
    if OUTPUT_FILE.exists():

        print("Existing dataset found. Merging data...")

        previous_df = pd.read_csv(
            OUTPUT_FILE,
            index_col="timestamp"
        )

        df = pd.concat(
            [previous_df, df]
        )

        # Remove duplicate timestamps
        df = df[
            ~df.index.duplicated(
                keep="last"
            )
        ]

        df = df.sort_index()

    # Clean merged dataset
    df = df.replace(
        [float("inf"), float("-inf")],
        float("nan")
    )

    df = df.dropna(
        subset=required_columns
    )

    df.index.name = "timestamp"

    # Save dataset
    df.to_csv(OUTPUT_FILE)

    # Display results
    print("\nHistorical metrics collected successfully.")
    print("Total observations:", len(df))
    print("Saved to:", OUTPUT_FILE)

    print("\nLatest observations:")
    print(df.tail())

    print("\nDataset summary:")
    print(df[required_columns].describe())


if __name__ == "__main__":
    collect_metrics()
