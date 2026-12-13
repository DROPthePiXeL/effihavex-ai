FROM python:3.14.11-slim
WORKDIR /opt/effihavex
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY ehx_worker/*.py ./ehx_worker/
COPY custom_components/effihavex_ai/ehx_core/*.py ./custom_components/effihavex_ai/ehx_core/
USER 65532:65532
ENTRYPOINT ["python", "-m", "ehx_worker"]
