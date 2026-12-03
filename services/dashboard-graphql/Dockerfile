FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY services/dashboard-graphql/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY services/dashboard-graphql/main.py ./main.py
COPY services/dashboard-graphql/schema.graphql ./schema.graphql
EXPOSE 8200
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8200"]
