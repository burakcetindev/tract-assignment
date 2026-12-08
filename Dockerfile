FROM python:3.13-slim AS app
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/ src/
ENTRYPOINT ["python", "-m", "src.main"]

FROM app AS test
RUN pip install --no-cache-dir coverage==7.12.0
COPY tests/ tests/
