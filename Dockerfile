# Optional container for the PUBLIC SHOWCASE (read-only UI over the committed demos).
# Not needed for Streamlit Community Cloud. No secrets are baked in; no model is required.
#   docker build -t forgeai-showcase .
#   docker run --rm -p 8501:8501 forgeai-showcase      -> http://localhost:8501
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FORGEAI_SHOWCASE_MODE=true

WORKDIR /app
COPY showcase/requirements.txt showcase/requirements.txt
RUN pip install -r showcase/requirements.txt

# Only what the showcase reads: code, prompts, committed demos, docs (see .dockerignore)
COPY . .
RUN useradd --create-home forgeai && chown -R forgeai /app
USER forgeai

EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["python", "-m", "streamlit", "run", "showcase/streamlit_app.py", \
     "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
