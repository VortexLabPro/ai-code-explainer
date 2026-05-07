FROM python:3.11-slim

WORKDIR /app

# Install minimal build deps and pip
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN python -m pip install --upgrade pip setuptools wheel && \
    pip install --no-cache-dir -r requirements.txt

COPY . .

ENV APP_HOST=0.0.0.0
ENV APP_PORT=8000
ENV APP_RELOAD=false
ENV PYTHONUNBUFFERED=1

EXPOSE 8000

CMD ["uvicorn", "ai_code_explainer.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
