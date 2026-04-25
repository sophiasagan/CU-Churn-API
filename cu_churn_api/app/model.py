import os
import pickle
from functools import lru_cache
from pathlib import Path

import pandas as pd
from openai import OpenAI

MODEL_PATH = Path(__file__).parent.parent / "models" / "churn_model.pkl"
MODEL_VERSION = os.environ.get("MODEL_VERSION", "1.0.0")

FEATURE_ORDER = [
    "tenure_years",
    "product_count",
    "avg_monthly_balance",
    "num_transactions_last_90d",
    "num_missed_payments",
    "has_direct_deposit",
    "age",
    "credit_score",
    "num_support_contacts",
]


@lru_cache(maxsize=1)
def load_model():
    with open(MODEL_PATH, "rb") as f:
        return pickle.load(f)


@lru_cache(maxsize=1)
def load_openai() -> OpenAI:
    return OpenAI(api_key=os.environ["OPENAI_API_KEY"])


def _risk_level(score: float) -> str:
    if score > 0.6:
        return "high"
    if score > 0.35:
        return "medium"
    return "low"


def predict(features: dict) -> dict:
    model = load_model()
    df = pd.DataFrame([features], columns=FEATURE_ORDER)
    score = float(model.predict_proba(df)[0, 1])
    risk = _risk_level(score)

    feature_names = getattr(model, "feature_names_in_", FEATURE_ORDER)
    contributions = {
        str(name): float(imp)
        for name, imp in zip(feature_names, model.feature_importances_)
    }

    narrative = generate_narrative(features, score, risk)
    return {
        "churn_score": round(score, 4),
        "risk_level": risk,
        "narrative": narrative,
        "feature_contributions": contributions,
        "model_version": MODEL_VERSION,
    }


def generate_narrative(features: dict, score: float, risk_level: str) -> str:
    client = load_openai()
    narrative_model = os.environ.get("NARRATIVE_MODEL", "gpt-4o-mini")

    profile = (
        f"- Tenure: {features['tenure_years']} years\n"
        f"- Products held: {features['product_count']}\n"
        f"- Avg monthly balance: ${features['avg_monthly_balance']:,.2f}\n"
        f"- Transactions (last 90d): {features['num_transactions_last_90d']}\n"
        f"- Missed payments: {features['num_missed_payments']}\n"
        f"- Direct deposit: {'Yes' if features['has_direct_deposit'] else 'No'}\n"
        f"- Age: {features['age']}\n"
        f"- Credit score: {features['credit_score']}\n"
        f"- Support contacts: {features['num_support_contacts']}"
    )

    response = client.chat.completions.create(
        model=narrative_model,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a credit union retention analyst. "
                    "Write a concise 2-3 sentence narrative that summarizes "
                    "the member's churn risk drivers and recommends one specific retention action."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Member profile:\n{profile}\n\n"
                    f"Churn score: {score:.2f} | Risk: {risk_level}"
                ),
            },
        ],
        max_tokens=200,
        temperature=0.3,
    )
    return response.choices[0].message.content.strip()
