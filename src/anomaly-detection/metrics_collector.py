import requests
from datetime import datetime, timezone

PROMETHEUS_URL = "http://127.0.0.1:9090"


def query_prometheus(query):
    """Retrieve a metric from Prometheus."""

    url = f"{PROMETHEUS_URL}/api/v1/query"

    response = requests.get(
        url,
        params={"query": query},
        timeout=10
    )

    response.raise_for_status()

    data = response.json()

    if data.get("status") != "success":
        raise RuntimeError("Prometheus query failed")

    return data["data"]["result"]


def check_service_health():

    print("\nAI-Assisted Kubernetes Self-Healing System")
    print("------------------------------------------")

    print(
        "Monitoring Time:",
        datetime.now(timezone.utc).isoformat()
    )

    results = query_prometheus(
        'up{job="service-a"}'
    )

    if not results:
        print("No monitoring data available.")
        return

    for result in results:

        service = result["metric"].get(
            "instance",
            "unknown"
        )

        status = float(result["value"][1])

        print("Service:", service)

        if status == 1:
            print("Health Status: HEALTHY")
        else:
            print("Health Status: UNAVAILABLE")


if __name__ == "__main__":
    check_service_health()
