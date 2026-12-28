FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app
COPY server.py placeholder.mp4 .

EXPOSE 8080
CMD ["python", "-u", "server.py"]