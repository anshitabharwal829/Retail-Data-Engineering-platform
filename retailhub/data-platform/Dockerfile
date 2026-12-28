FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# The pipeline code is mounted at /app; the backend's export definitions at /opt/backend
ENV PYTHONPATH=/app:/opt/backend
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements-dev.txt
RUN useradd --create-home appuser
USER appuser
CMD ["python", "-m", "pipeline.ingestion.file_ingestion", "--help"]
