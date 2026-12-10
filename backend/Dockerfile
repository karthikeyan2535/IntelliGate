FROM python:3.12.12-slim-bookworm@sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    EMBEDDING_MODEL_PATH=/opt/models/all-MiniLM-L6-v2 TOKENIZERS_PARALLELISM=false \
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
    HF_HOME=/tmp/huggingface TRANSFORMERS_CACHE=/tmp/huggingface
RUN rm -f /etc/apt/sources.list.d/debian.sources && printf '%s\n' \
    'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian/20261209T000000Z bookworm main' \
    'deb [check-valid-until=no] https://snapshot.debian.org/archive/debian-security/20261209T000000Z bookworm-security main' \
    > /etc/apt/sources.list
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libpq5 \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.lock ./
RUN python -m pip install --only-binary=:all: -r requirements.lock && python -m pip check
COPY download_models.py ./
RUN python download_models.py
RUN chmod -R a+rwX /opt/models
ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
COPY app ./app
COPY models.sha256 ./
RUN sha256sum -c models.sha256 && python -c "from app.analysis.ml_difficulty.predictor import difficulty_predictor; from app.analysis.ml_difficulty.semantic_embedder import semantic_embedder; assert difficulty_predictor._ensure_loaded(); assert semantic_embedder._get_model() is not None; assert semantic_embedder.embed_text('Sum the numbers').shape == (384,)"
COPY migrations_core ./migrations_core
COPY alembic-core.ini ./
COPY start_render.sh ./
RUN chmod 0555 ./start_render.sh
RUN mkdir -p /tmp/huggingface && chmod 0777 /tmp/huggingface
RUN groupadd -g 20000 runner-socket && useradd -u 10001 -g 20000 -M appuser
USER 10001:20000
EXPOSE 8000
CMD ["./start_render.sh"]
