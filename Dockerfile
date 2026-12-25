FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ARTSCOPE_HOME=/data/artscope
WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY ui ./ui
COPY app_pages ./app_pages
COPY streamlit_app.py ./

RUN python -m pip install --no-cache-dir --upgrade pip && python -m pip install --no-cache-dir '.[ui]' && useradd --create-home --uid 10001 artscope && mkdir -p /data/artscope && chown -R artscope:artscope /app /data/artscope

USER artscope
EXPOSE 8501
VOLUME ["/data/artscope"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3)"
CMD ["streamlit", "run", "streamlit_app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
