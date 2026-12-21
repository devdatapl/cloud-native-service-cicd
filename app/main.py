"""shop-api: a small inventory service used as the workload for the whole portfolio.

The same container image is deployed by the GitOps repository, observed by the
observability stack and secured by the workload-identity repository.
"""

import logging
import os
import time

from fastapi import FastAPI, HTTPException, Request, Response, status
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

from .logging_config import configure_logging
from .store import ItemStore
from .telemetry import setup_telemetry

SERVICE_NAME = os.getenv("SERVICE_NAME", "shop-api")
APP_VERSION = os.getenv("APP_VERSION", "dev")
GIT_SHA = os.getenv("GIT_SHA", "unknown")
_QUIET_ROUTES = {"/healthz", "/readyz", "/metrics"}

configure_logging(os.getenv("LOG_LEVEL", "INFO"))
log = logging.getLogger("shop_api")

REQUESTS = Counter(
    "http_server_requests_total",
    "HTTP requests by method, route template and status code",
    ["method", "route", "status"],
)
LATENCY = Histogram(
    "http_server_request_duration_seconds",
    "HTTP request latency by method and route template",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

store = ItemStore()
app = FastAPI(title="shop-api", version=APP_VERSION)
setup_telemetry(app, SERVICE_NAME, APP_VERSION)


class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    quantity: int = Field(ge=0)
    price_cents: int = Field(ge=0)


class ItemOut(ItemIn):
    id: str


@app.middleware("http")
async def observe_requests(request: Request, call_next):
    start = time.perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        return response
    finally:
        duration = time.perf_counter() - start
        # Label by route template ("/items/{item_id}"), never by raw path:
        # raw paths with IDs would create one time series per item.
        route = request.scope.get("route")
        route_path = getattr(route, "path", "unmatched")
        if route_path != "/metrics":
            REQUESTS.labels(request.method, route_path, str(status_code)).inc()
            LATENCY.labels(request.method, route_path).observe(duration)
        if route_path not in _QUIET_ROUTES:
            log.info(
                "request",
                extra={
                    "method": request.method,
                    "route": route_path,
                    "status": status_code,
                    "duration_ms": round(duration * 1000, 1),
                },
            )


@app.get("/healthz", include_in_schema=False)
def healthz() -> dict[str, str]:
    """Liveness: the process is running. Never checks dependencies."""
    return {"status": "ok"}


@app.get("/readyz", include_in_schema=False)
def readyz(response: Response) -> dict[str, str]:
    """Readiness: the instance can serve traffic."""
    if not store.ping():
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "not ready"}
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/version")
def version() -> dict[str, str]:
    return {"service": SERVICE_NAME, "version": APP_VERSION, "git_sha": GIT_SHA}


@app.get("/api/v1/items", response_model=list[ItemOut])
def list_items() -> list[ItemOut]:
    return [ItemOut(**vars(i)) for i in store.list()]


@app.post("/api/v1/items", response_model=ItemOut, status_code=status.HTTP_201_CREATED)
def create_item(payload: ItemIn) -> ItemOut:
    item = store.create(payload.name, payload.quantity, payload.price_cents)
    return ItemOut(**vars(item))


@app.get("/api/v1/items/{item_id}", response_model=ItemOut)
def get_item(item_id: str) -> ItemOut:
    item = store.get(item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="item not found")
    return ItemOut(**vars(item))


@app.delete("/api/v1/items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(item_id: str) -> Response:
    if not store.delete(item_id):
        raise HTTPException(status_code=404, detail="item not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/api/v1/reports/inventory-value")
def inventory_value() -> dict[str, int]:
    """Aggregation endpoint. SIMULATED_LATENCY_MS lets the observability repo
    reproduce a latency regression on demand (see its runbook)."""
    delay_ms = int(os.getenv("SIMULATED_LATENCY_MS", "0"))
    if delay_ms > 0:
        time.sleep(delay_ms / 1000)
    items = store.list()
    return {
        "items": len(items),
        "total_value_cents": sum(i.quantity * i.price_cents for i in items),
    }
