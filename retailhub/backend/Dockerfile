FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# A development image: the app's packages plus the test and lint tools
COPY requirements.txt requirements-dev.txt ./
# Upgrade pip first: the base image ships an older pip with known advisories
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements-dev.txt
COPY . .
RUN useradd --create-home appuser
USER appuser
EXPOSE 8000
# Apply pending migrations, then start the dev server with auto-reload
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload"]
