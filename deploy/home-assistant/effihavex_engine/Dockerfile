FROM python:3.14.11-slim
ARG INSTALL_OPTIMIZER=0
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/effihavex
RUN if [ "$INSTALL_OPTIMIZER" = "1" ]; then pip install --no-cache-dir scipy; fi \
    && mkdir -p /data /config \
    && chown 65532:65532 /data /config
COPY --chown=65532:65532 ehx_worker/ ./ehx_worker/
COPY --chown=65532:65532 custom_components/ ./custom_components/
COPY --chown=65532:65532 run.py .
USER 65532:65532
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -B -c "import os, pathlib, sys, urllib.request; p = pathlib.Path('/config/worker.token'); t = os.environ.get('EHX_WORKER_TOKEN') or (p.read_text().strip() if p.is_file() else ''); req = urllib.request.Request('http://127.0.0.1:8765/v1/health', headers={'Authorization': f'Bearer {t}'} if t else {}); sys.exit(0 if not t or urllib.request.urlopen(req, timeout=3).status == 200 else 1)"
CMD ["python", "-B", "run.py"]
