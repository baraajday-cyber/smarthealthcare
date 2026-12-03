FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 GRPC_PORT=50051
WORKDIR /app
COPY services/telemetry-grpc/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY services/telemetry-grpc/server.py ./server.py
COPY shared ./shared
EXPOSE 50051
CMD ["python", "server.py"]
