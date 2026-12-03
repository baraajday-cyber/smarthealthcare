FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 GATEWAY_PORT=8080
WORKDIR /app
COPY requirements-platform.txt ./requirements-platform.txt
COPY requirements-gateway.txt ./requirements-gateway.txt
RUN pip install --no-cache-dir -r requirements-gateway.txt
COPY api-gateway/main.py ./main.py
COPY api-gateway/static ./static
COPY shared ./shared
EXPOSE 8080
CMD ["python", "main.py"]
