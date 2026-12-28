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
# Avro for the format comparison (B8): Spark ships without it. The jar goes next to Spark's own,
# so every SparkSession has it; the SHA-1 is Maven Central's.
ARG SPARK_AVRO=https://repo1.maven.org/maven2/org/apache/spark/spark-avro_2.12/3.5.10/spark-avro_2.12-3.5.10.jar
ARG SPARK_AVRO_SHA1=216e9e4ef74ba23c97c006f4807a058aacf89f7d
RUN python -c "import hashlib, sys, urllib.request, pyspark, pathlib; \
data = urllib.request.urlopen(sys.argv[1]).read(); \
assert hashlib.sha1(data).hexdigest() == sys.argv[2], 'spark-avro checksum mismatch'; \
pathlib.Path(pyspark.__file__).parent.joinpath('jars', sys.argv[1].rsplit('/', 1)[1]).write_bytes(data)" "$SPARK_AVRO" "$SPARK_AVRO_SHA1"
RUN useradd --create-home appuser
USER appuser
CMD ["python", "-m", "pipeline.ingestion.file_ingestion", "--help"]
