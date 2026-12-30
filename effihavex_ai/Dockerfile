FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    EHX_MAX_THREADS=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    NUMEXPR_NUM_THREADS=1

WORKDIR /app

# Only lightweight timezone database — zero heavy ML dependencies.
RUN pip install --no-cache-dir tzdata==2026.6 \
    && useradd --system --uid 10001 --create-home --home-dir /home/effihavex effihavex \
    && mkdir -p /data \
    && chown -R 10001:10001 /app /data

# Build from repository root:
#   docker build -f effihavex_ai/Dockerfile -t effihavex-ai-addon .
# Copies strictly stdlib-only ehx_core and the lightweight Add-on MVP.
# Does NOT copy custom_components HA/probatio adapters, 3D/GLB, block_studio, or advisory-panel.js.
COPY --chown=10001:10001 custom_components/effihavex_ai/ehx_core/ /app/ehx_core/
COPY --chown=10001:10001 effihavex_ai/app/ /app/app/
COPY --chown=10001:10001 effihavex_ai/ui/ /app/ui/
COPY --chown=10001:10001 effihavex_ai/run.py /app/run.py

USER 10001:10001
EXPOSE 8099

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -B -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8099/api/health', timeout=3).status == 200 else 1)"

CMD ["python", "-B", "/app/run.py", "--mode", "supervisor"]
