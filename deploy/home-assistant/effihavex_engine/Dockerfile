FROM python:3.14.11-slim
WORKDIR /opt/effihavex
COPY ehx_worker/ ./ehx_worker/
COPY custom_components/ ./custom_components/
COPY run.py .
CMD ["python", "-B", "run.py"]
