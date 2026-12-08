import time
import requests
import random

SERVICE_URL = "http://127.0.0.1:8000/"

# Traffic scenarios: requests per second, duration in seconds
SCENARIOS = [
    (1, 120),
    (2, 120),
    (3, 120),
    (2, 120),
    (1, 120),
]


def generate_traffic():

    print("Starting normal traffic generation...")

    session = requests.Session()

    total_requests = 0
    failed_requests = 0

    for rate, duration in SCENARIOS:

        print(
            f"\nGenerating {rate} requests/second "
            f"for {duration} seconds"
        )

        end_time = time.monotonic() + duration

        while time.monotonic() < end_time:

            interval_start = time.monotonic()

            for _ in range(rate):

                try:
                    response = session.get(
                        SERVICE_URL,
                        timeout=5
                    )

                    response.raise_for_status()

                    total_requests += 1

                except requests.RequestException as error:

                    failed_requests += 1

                    print("Request failed:", error)

            # Small variation in traffic timing
            elapsed = time.monotonic() - interval_start

            delay = max(
                0,
                1 - elapsed + random.uniform(-0.1, 0.1)
            )

            time.sleep(delay)

    print("\nTraffic generation completed.")
    print("Successful requests:", total_requests)
    print("Failed requests:", failed_requests)


if __name__ == "__main__":
    generate_traffic()
