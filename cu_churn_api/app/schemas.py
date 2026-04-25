from typing import Literal
from pydantic import BaseModel, Field


class MemberFeatures(BaseModel):
    tenure_years: float = Field(..., ge=0, le=50)
    product_count: int = Field(..., ge=1, le=10)
    avg_monthly_balance: float = Field(..., ge=0)
    num_transactions_last_90d: int = Field(..., ge=0)
    num_missed_payments: int = Field(..., ge=0, le=100)
    has_direct_deposit: bool
    age: int = Field(..., ge=18, le=100)
    credit_score: int = Field(..., ge=300, le=850)
    num_support_contacts: int = Field(..., ge=0, le=50)


class ChurnPrediction(BaseModel):
    member_id: str
    churn_score: float = Field(..., ge=0, le=1)
    risk_level: Literal["low", "medium", "high"]
    narrative: str
    feature_contributions: dict[str, float]
    model_version: str
