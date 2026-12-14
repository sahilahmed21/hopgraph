# Demo host image (Render free plan): HydraDB's own release image with the app added, as one container.
FROM ghcr.io/hydra-db/hydradb:0.5.0
USER root
RUN apt-get update && apt-get install -y --no-install-recommends python3 python3-venv python3-pip git curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY proveit ./proveit
RUN python3 -m venv /app/.venv && /app/.venv/bin/pip install --no-cache-dir .
COPY deploy/render-start.sh /app/render-start.sh
RUN sed -i 's/\r$//' /app/render-start.sh && chmod +x /app/render-start.sh
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
EXPOSE 8000
ENTRYPOINT ["/app/render-start.sh"]
CMD ["python", "-m", "proveit.live"]
