FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt /app/
COPY apps /app/apps
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt

CMD ["celery", "-A", "apps.worker.celery_app.celery_app", "worker", "--loglevel=info", "--pool=solo", "--concurrency=1"]
