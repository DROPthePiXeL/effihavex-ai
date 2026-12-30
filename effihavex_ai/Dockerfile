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
# Runs as default root user per HAOS add-on convention so /data/options.json (0600 root:root) is readable.
RUN pip install --no-cache-dir tzdata==2026.6 \
    && mkdir -p /data

# Self-contained HAOS Add-on build context (effihavex_ai/ directory only):
#   python -B tools/sync_addon_core.py
#   docker build -t effihavex-ai-addon effihavex_ai
COPY vendor/ehx_core/ /app/ehx_core/
COPY app/ /app/app/
COPY ui/ /app/ui/
COPY run.py /app/run.py

EXPOSE 8099

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -B -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8099/api/health', timeout=3).status == 200 else 1)"

CMD ["python", "-B", "/app/run.py", "--mode", "supervisor"]
