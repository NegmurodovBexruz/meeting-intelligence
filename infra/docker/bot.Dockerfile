FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt /app/
COPY apps /app/apps
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt

CMD ["python", "-m", "apps.bot.main"]
