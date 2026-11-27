# MetricLens production image (works on Hugging Face Spaces, Render, Railway, any Docker host)
FROM python:3.12-slim

# Hugging Face Spaces runs containers as uid 1000
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH PYTHONUNBUFFERED=1
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt

COPY --chown=user . .
RUN mkdir -p data

ENV PORT=7860 METRICLENS_DB=/home/user/app/data/metriclens.db
EXPOSE 7860
# one worker (SQLite + in-process analysis), threads for concurrency, long timeout for big CSV uploads
CMD gunicorn wsgi:app --workers 1 --threads 4 --timeout 600 --bind 0.0.0.0:${PORT}
