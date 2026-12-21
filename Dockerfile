FROM python:3.11-slim AS builder
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.11-slim AS final
WORKDIR /app
COPY --from=builder /install /usr/local
COPY etl/   ./etl/
COPY main.py .
ENV PYTHONUNBUFFERED=1
CMD ["python", "main.py"]