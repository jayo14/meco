# --- Stage 1: build the dashboard ---
FROM node:20-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- Stage 2: runtime ---
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libpq-dev \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Where the signer's socket volume is mounted; owned by the signer whichever container starts first.
RUN install -d -o 10001 -g 10001 -m 755 /run/signer

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
COPY --from=frontend /frontend/dist /app/frontend/dist

EXPOSE 8000

# Unified daemon: discovery + enrichment + pipeline + paper trading + API/dashboard.
# Migrations run first so a fresh database is ready.
CMD ["sh", "-c", "alembic upgrade head && python -m app.runner"]
