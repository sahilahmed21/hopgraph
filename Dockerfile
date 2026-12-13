# Demo API image. Data (cache/, data2wiki/, results/, bench/) is mounted by deploy/docker-compose.prod.yml, never baked in.
FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY proveit ./proveit
RUN pip install --no-cache-dir .
ENTRYPOINT ["python", "-m", "proveit"]
