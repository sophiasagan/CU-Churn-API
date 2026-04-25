import asyncio
import json
import logging
import os
import time
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, status
from pydantic import BaseModel, Field
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.auth import require_api_key
from app.model import MODEL_VERSION, load_model, predict
from app.schemas import ChurnPrediction, MemberFeatures


# ---------------------------------------------------------------------------
# Structured JSON logging
# ---------------------------------------------------------------------------

class _JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict = {"timestamp": self.formatTime(record), "level": record.levelname}
        try:
            payload.update(json.loads(record.getMessage()))
        except (json.JSONDecodeError, TypeError):
            payload["message"] = record.getMessage()
        # Merge custom_dimensions into stdout JSON so both sinks see the same fields
        if cd := getattr(record, "custom_dimensions", None):
            payload.update(cd)
        return json.dumps(payload)


_handler = logging.StreamHandler()
_handler.setFormatter(_JSONFormatter())
logger = logging.getLogger("cu_churn_api")
logger.setLevel(logging.INFO)
logger.addHandler(_handler)
logger.propagate = False


def _setup_azure_logging() -> None:
    conn_str = os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if not conn_str:
        return
    from opencensus.ext.azure.log_exporter import AzureLogHandler
    ai_handler = AzureLogHandler(connection_string=conn_str)
    # AzureLogHandler ships its own formatter; attach without overriding it
    logger.addHandler(ai_handler)
    logger.info("Application Insights logging enabled")


_setup_azure_logging()


def _log_prediction(
    member_id: str, churn_score: float, risk_level: str, latency_ms: float
) -> None:
    logger.info(
        "churn_prediction",
        extra={
            "custom_dimensions": {
                "member_id": member_id,
                "churn_score": churn_score,
                "risk_level": risk_level,
                "latency_ms": latency_ms,
            }
        },
    )


# ---------------------------------------------------------------------------
# Request-level latency middleware (HTTP layer)
# ---------------------------------------------------------------------------

class _LatencyMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        t0 = time.perf_counter()
        response = await call_next(request)
        latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        logger.info(
            json.dumps({
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "latency_ms": latency_ms,
            })
        )
        return response


# ---------------------------------------------------------------------------
# Request schemas (extend MemberFeatures with member_id)
# ---------------------------------------------------------------------------

class PredictRequest(MemberFeatures):
    member_id: str


class BatchPredictRequest(BaseModel):
    members: list[PredictRequest] = Field(..., min_length=1, max_length=100)


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------

app = FastAPI(title="CU Churn API", version=MODEL_VERSION)
app.add_middleware(_LatencyMiddleware)

AuthDep = Annotated[str, Depends(require_api_key)]


@app.get("/health")
async def health():
    try:
        load_model()
        model_status = "ok"
    except Exception:
        model_status = "unavailable"
    return {"status": model_status, "model_version": MODEL_VERSION}


@app.post("/predict", response_model=ChurnPrediction)
async def predict_single(request: PredictRequest, _: AuthDep):
    t0 = time.perf_counter()
    try:
        result = await asyncio.to_thread(
            predict, request.model_dump(exclude={"member_id"})
        )
    except FileNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Model artifact not found",
        )
    _log_prediction(
        member_id=request.member_id,
        churn_score=result["churn_score"],
        risk_level=result["risk_level"],
        latency_ms=round((time.perf_counter() - t0) * 1000, 2),
    )
    return ChurnPrediction(member_id=request.member_id, **result)


@app.post("/predict/batch", response_model=list[ChurnPrediction])
async def predict_batch(request: BatchPredictRequest, _: AuthDep):
    async def _one(req: PredictRequest) -> ChurnPrediction:
        t0 = time.perf_counter()
        try:
            result = await asyncio.to_thread(
                predict, req.model_dump(exclude={"member_id"})
            )
        except FileNotFoundError:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Model artifact not found",
            )
        _log_prediction(
            member_id=req.member_id,
            churn_score=result["churn_score"],
            risk_level=result["risk_level"],
            latency_ms=round((time.perf_counter() - t0) * 1000, 2),
        )
        return ChurnPrediction(member_id=req.member_id, **result)

    return await asyncio.gather(*[_one(m) for m in request.members])
