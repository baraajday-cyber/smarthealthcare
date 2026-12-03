FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORTAL_DB_PATH=/data/portal.db
WORKDIR /app
COPY services/portal-rest/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY services/portal-rest/main.py ./main.py
RUN mkdir -p /data
EXPOSE 8100
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8100"]
