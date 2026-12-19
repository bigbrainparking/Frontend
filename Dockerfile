FROM python:3.14-slim

ENV DATA_MODE=mock \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home app
COPY app.py map_preview.py ./
COPY .streamlit/config.toml ./.streamlit/config.toml
COPY assets/ ./assets/
COPY components/ ./components/
COPY data/ ./data/
COPY domain/ ./domain/
COPY views/ ./views/
COPY mocks/ ./mocks/

USER app
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=3); raise SystemExit(0 if r.status == 200 else 1)"

CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true", "--browser.gatherUsageStats=false"]
