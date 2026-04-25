# Monitoring Queries — CU Churn API

All queries run against the Application Insights workspace linked to the
`cu-churn-api` Container App. Prediction events arrive as `traces` with
`message == "churn_prediction"` and the four custom dimensions below:

| Dimension | Type | Description |
|---|---|---|
| `member_id` | string | Member identifier from the request |
| `churn_score` | float | Raw probability output from the model (0–1) |
| `risk_level` | string | `low` / `medium` / `high` |
| `latency_ms` | float | Inference + narrative generation time (ms) |

---

## 1. Average daily latency (timechart)

Tracks p50 and p95 inference latency per day. Useful for catching
narrative generation slowdowns or model loading regressions.

```kusto
traces
| where message == "churn_prediction"
| extend latency_ms = todouble(customDimensions["latency_ms"])
| summarize
    avg_latency_ms = avg(latency_ms),
    p50_latency_ms = percentile(latency_ms, 50),
    p95_latency_ms = percentile(latency_ms, 95)
    by bin(timestamp, 1d)
| render timechart
```

---

## 2. Error rate by status code

Shows the share of non-2xx responses over time. Spike in 401s indicates
API key rotation issues; spike in 503s means the model artifact is
unavailable.

```kusto
requests
| where timestamp > ago(7d)
| summarize
    total     = count(),
    errors    = countif(toint(resultCode) >= 400)
    by bin(timestamp, 1h), resultCode
| extend error_rate_pct = round(100.0 * errors / total, 2)
| project timestamp, resultCode, error_rate_pct
| render timechart
```

---

## 3. Score drift — avg churn score by day

Detects model staleness. A rising baseline score without a corresponding
rise in actual churn indicates distribution shift in the member features;
a falling score may indicate data pipeline issues sending default values.

```kusto
traces
| where message == "churn_prediction"
| extend churn_score = todouble(customDimensions["churn_score"])
| summarize
    avg_score = round(avg(churn_score), 4),
    p50_score = round(percentile(churn_score, 50), 4),
    pct_high_risk = round(100.0 * countif(customDimensions["risk_level"] == "high") / count(), 2)
    by bin(timestamp, 1d)
| render timechart
```
