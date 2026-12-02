#!/usr/bin/env bash
set -euo pipefail

DATA_DIR="${DATA_DIR:-/app/data}"
SQLITE_DB_PATH="${SQLITE_DB_PATH:-${DATA_DIR}/researchmate.db}"
CHROMA_PERSIST_DIR="${CHROMA_PERSIST_DIR:-${DATA_DIR}/chroma_db}"
mkdir -p "${DATA_DIR}"

# Auto-download prebuilt SQLite + ChromaDB index from Hugging Face Dataset on cold container start
if [ -n "${HF_DATASET_REPO:-}" ] && { [ ! -f "${SQLITE_DB_PATH}" ] || [ ! -d "${CHROMA_PERSIST_DIR}" ]; }; then
  echo "[ResearchMate] Mengunduh data awal dari Hugging Face Dataset: ${HF_DATASET_REPO}..."
  python - <<'PY'
import os, tarfile
from pathlib import Path
from huggingface_hub import hf_hub_download

repo = os.environ["HF_DATASET_REPO"].strip()
token = os.environ.get("HF_TOKEN", "").strip() or None
data_dir = Path(os.environ.get("DATA_DIR", "/app/data"))
data_dir.mkdir(parents=True, exist_ok=True)

required_files = [
    "researchmate.db",
    "topic_centroids.npy",
    "topic_centroid_ids.json",
    "chroma_db.tar.gz",
]
for fname in required_files:
    target = data_dir / fname
    if fname == "chroma_db.tar.gz" and (data_dir / "chroma_db").exists():
        continue
    if target.exists():
        continue
    print(f"[ResearchMate] Mengunduh {fname}...")
    hf_hub_download(
        repo_id=repo,
        repo_type="dataset",
        filename=fname,
        local_dir=str(data_dir),
        token=token,
    )

archive = data_dir / "chroma_db.tar.gz"
if archive.exists() and not (data_dir / "chroma_db").exists():
    print("[ResearchMate] Mengekstrak chroma_db.tar.gz...")
    with tarfile.open(archive, "r:gz") as tf:
        tf.extractall(path=data_dir)
    # Remove archive after extraction to keep container disk lean
    archive.unlink(missing_ok=True)

print("[ResearchMate] Unduh & ekstraksi data selesai.")
PY
fi

PORT="${PORT:-10000}"
echo "[ResearchMate] Menjalankan FastAPI + ChromaDB (Low-Memory Cloud Mode) pada port ${PORT}..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT}"
