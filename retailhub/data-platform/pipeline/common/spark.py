"""One local Spark session for every pipeline job (phase B5).

    from pipeline.common.spark import get_spark
    spark = get_spark()

local[*] runs Spark inside this process with one worker thread per CPU core: no cluster. The same
job code runs unchanged on a cluster (EMR, Glue) where only the master and memory settings differ.
"""

import os

from pyspark.sql import SparkSession

APP_NAME = "RetailHub-Pipeline"


def get_spark(app_name: str = APP_NAME, driver_memory: str | None = None) -> SparkSession:
    """The running session, or a new local one. Spark keeps one session per process."""
    builder = (
        SparkSession.builder.master(os.environ.get("SPARK_MASTER", "local[*]"))
        .appName(app_name)
        .config("spark.driver.memory", driver_memory or os.environ.get("SPARK_DRIVER_MEMORY", "2g"))
        .config("spark.sql.session.timeZone", "UTC")  # every timestamp in the lake is UTC
        .config("spark.sql.ansi.enabled", "false")  # a value that does not cast becomes NULL, and is then rejected
        .config("spark.sql.shuffle.partitions", os.environ.get("SPARK_SHUFFLE_PARTITIONS", "8"))  # 200 suits a cluster, not a laptop
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.driver.host", "localhost")
        .config("spark.hadoop.mapreduce.fileoutputcommitter.marksuccessfuljobs", "false")  # no _SUCCESS files
        # Standard Parquet timestamps (microseconds, UTC) instead of Spark's legacy INT96, so DuckDB and
        # Athena read them as timestamps without any setting
        .config("spark.sql.parquet.outputTimestampType", "TIMESTAMP_MICROS")
    )
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel(os.environ.get("SPARK_LOG_LEVEL", "ERROR"))
    return spark
