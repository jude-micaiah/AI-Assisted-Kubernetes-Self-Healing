from fastapi import FastAPI
from fastapi.responses import Response
from prometheus_client import Counter, generate_latest

app = FastAPI(
    title="AI-Assisted Kubernetes Self-Healing - Service A"
)

request_counter = Counter(
    "service_a_requests_total",
    "Total requests received by Service A"
)


@app.get("/")
def home():
    request_counter.inc()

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
