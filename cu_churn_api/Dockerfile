FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Layer cached independently — only invalidated when requirements change
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy artifact and source after deps so code changes don't bust the pip layer
COPY models/ models/
COPY app/ app/

RUN useradd --no-create-home --shell /bin/false appuser
USER appuser

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
