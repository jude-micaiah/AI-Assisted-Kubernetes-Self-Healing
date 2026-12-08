from fastapi import FastAPI, Request
from fastapi.responses import Response
from prometheus_client import Counter, Histogram, generate_latest
import time

app = FastAPI(
    title="AI-Assisted Kubernetes Self-Healing - Service A"
)

REQUEST_COUNT = Counter(
    "service_a_requests_total",
    "Total HTTP requests received",
    ["method", "endpoint", "status"]
)

REQUEST_LATENCY = Histogram(
    "service_a_request_duration_seconds",
    "HTTP request duration in seconds",
    ["endpoint"]
)


@app.middleware("http")
async def monitor_requests(request: Request, call_next):
    start_time = time.perf_counter()
    endpoint = request.url.path

    try:
        response = await call_next(request)
        status = response.status_code
        return response
    except Exception:
        status = 500
        raise
    finally:
        duration = time.perf_counter() - start_time

        REQUEST_COUNT.labels(
            method=request.method,
            endpoint=endpoint,
            status=str(status)
        ).inc()

        REQUEST_LATENCY.labels(
            endpoint=endpoint
        ).observe(duration)


@app.get("/")
def home():
    return {
        "service": "Service A",
        "status": "running",
        "project": "AI-Assisted Kubernetes Self-Healing"
    }


@app.get("/health")
def health():
    return {
        "service": "Service A",
        "status": "healthy"
    }


@app.get("/metrics")
def metrics():
    return Response(
        content=generate_latest(),
        media_type="text/plain; version=0.0.4"
    )
