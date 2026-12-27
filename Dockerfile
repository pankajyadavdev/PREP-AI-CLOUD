FROM python:3.12-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TOKENIZERS_PARALLELISM=false \
    OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PREPAI_STORAGE=firestore
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libstdc++6 \
    && rm -rf /var/lib/apt/lists/* && useradd --create-home --uid 10001 student
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && pip check
COPY .streamlit/config.toml .streamlit/config.toml
COPY assets/style.css assets/style.css
COPY model/ model/
COPY utils/*.py utils/
COPY app.py start.sh LICENSE ./
USER student
RUN python -c "from utils.embeddings import create_embeddings; assert create_embeddings(['example']).shape == (1, 384)"
EXPOSE 8080
CMD ["sh", "start.sh"]
