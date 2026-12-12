# sophiAI in one container: the FastAPI server, both web UIs, SQLite and the Chroma index.
# SQLite and Chroma are libraries that keep their data in files, not servers, so there is no
# database container. Secrets are never in the image: ANTHROPIC_API_KEY and CONSOLE_TOKEN come
# from the environment at runtime (docker compose reads them from .env).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies before the code, so a code change does not reinstall them. torch comes from the
# PyTorch CPU index (the version pinned in requirements.txt): the default Linux wheel brings
# GBs of CUDA libraries that a CPU server never uses.
COPY requirements.txt .
RUN pip install "$(grep '^torch==' requirements.txt)" --index-url https://download.pytorch.org/whl/cpu \
 && pip install -r requirements.txt

# A non-root user that can write only /app/var (database and index, a volume) and its home.
RUN useradd --create-home sophiai && mkdir /app/var && chown sophiai /app/var
USER sophiai

# The embedding model is downloaded now, at build time: the container starts fast and works
# offline. Same model as the default in app/config.py.
ENV HF_HOME=/home/sophiai/.cache/huggingface \
    EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2
RUN python -c "import os; from sentence_transformers import SentenceTransformer as S; S(os.environ['EMBEDDING_MODEL'])"
ENV HF_HUB_OFFLINE=1

# Only what the server needs (no tests, evals, .env or local data), owned by root so the app
# cannot change its own code.
COPY agent agent
COPY app app
COPY rag rag
COPY tools tools
COPY data data
COPY docker docker

ENV SOPHIAI_DB_PATH=/app/var/sophiai.db \
    SOPHIAI_CHROMA_DIR=/app/var/chroma_db
EXPOSE 8000
# start-period: the first start seeds the database and builds the index before the server runs.
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
CMD ["sh", "docker/entrypoint.sh"]
