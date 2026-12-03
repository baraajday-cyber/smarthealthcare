FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SOAP_HOST=0.0.0.0 SOAP_PORT=8001 SOAP_DB_PATH=/data/dossier_patient.db
WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN mkdir -p /data
EXPOSE 8001
CMD ["python", "service.py"]
