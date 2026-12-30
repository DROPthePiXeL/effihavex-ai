FROM python:3.14.11-slim
ARG INSTALL_OPTIMIZER=0
WORKDIR /opt/effihavex
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN if [ "$INSTALL_OPTIMIZER" = "1" ]; then pip install --no-cache-dir scipy; fi
COPY --chown=65532:65532 ehx_worker/*.py ./ehx_worker/
COPY --chown=65532:65532 custom_components/effihavex_ai/ehx_core/*.py ./custom_components/effihavex_ai/ehx_core/
USER 65532:65532
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -B -c "import os, pathlib, sys, urllib.request; p = os.environ.get('EHX_WORKER_TOKEN_FILE', ''); t = os.environ.get('EHX_WORKER_TOKEN') or (pathlib.Path(p).read_text().strip() if p and pathlib.Path(p).is_file() else ''); req = urllib.request.Request('http://127.0.0.1:8765/v1/health', headers={'Authorization': f'Bearer {t}'} if t else {}); sys.exit(0 if not t or urllib.request.urlopen(req, timeout=3).status == 200 else 1)"
ENTRYPOINT ["python", "-m", "ehx_worker"]
