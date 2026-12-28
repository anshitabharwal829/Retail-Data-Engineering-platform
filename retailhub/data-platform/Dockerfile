FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# Spark 3.5 runs on Java 8, 11 or 17; Debian 13 no longer packages 17, so take Temurin's runtime
COPY --from=eclipse-temurin:17-jre /opt/java/openjdk /opt/java/openjdk
ENV JAVA_HOME=/opt/java/openjdk PATH=/opt/java/openjdk/bin:$PATH
# The pipeline code is mounted at /app; the backend's export definitions at /opt/backend
ENV PYTHONPATH=/app:/opt/backend
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements-dev.txt
RUN useradd --create-home appuser
USER appuser
CMD ["python", "-m", "pipeline.ingestion.file_ingestion", "--help"]
