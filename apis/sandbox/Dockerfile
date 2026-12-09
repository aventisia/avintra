FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# IMPORTANT NOTE: the process needs only the Docker socket, whose group compose.yml adds with group_add (DOCKER_GID).
RUN useradd --system --uid 10100 --no-create-home sandboxapi && mkdir /logs && chown sandboxapi /logs
USER sandboxapi

EXPOSE 4007
CMD ["uvicorn", "app.main_ee:create_app", "--factory", "--host", "0.0.0.0", "--port", "4007", "--no-access-log"]
