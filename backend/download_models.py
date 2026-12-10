"""Build-time download; no runtime network fallback for model weights."""
from sentence_transformers import SentenceTransformer

SentenceTransformer(
    "sentence-transformers/all-MiniLM-L6-v2",
    revision="c9745ed1d9f207416be6d2e6f8de32d1f16199bf",
).save("/opt/models/all-MiniLM-L6-v2")
