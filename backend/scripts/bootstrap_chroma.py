"""Bootstrap ChromaDB collection `researchmate_papers` from SQLite papers + precomputed 768-d SBERT embeddings."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import CHROMA_COLLECTION_NAME, CHROMA_PERSIST_DIR, DATA_DIR  # noqa: E402
from app.database import get_db, init_db  # noqa: E402
from app.vector_store import vector_store  # noqa: E402


def main(batch_size: int = 500, force_rebuild: bool = False) -> None:
    t0 = time.time()
    init_db()
    col = vector_store.init_chroma()
    if col is None:
        raise RuntimeError(f"Gagal menginisialisasi ChromaDB: {vector_store._chroma_error}")

    existing = col.count()
    print(f"ChromaDB mode       : {vector_store._chroma_mode}")
    print(f"ChromaDB location   : {CHROMA_PERSIST_DIR}")
    print(f"Collection name     : {CHROMA_COLLECTION_NAME}")
    print(f"Existing doc count  : {existing:,}")

    vectors_path = DATA_DIR / "vectors.npy"
    if not vectors_path.exists():
        raise FileNotFoundError(f"Matriks vektor tidak ditemukan di {vectors_path}")

    vecs = np.load(vectors_path).astype(np.float32)
    norms = np.linalg.norm(vecs, axis=1, keepdims=True)
    vecs = vecs / np.maximum(norms, 1e-12)

    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT vector_idx, openalex_id, sbert_input_text, title, doi,
                   publication_year, cited_by_count, work_type, source_name,
                   publisher_name_verified, language, primary_subfield, topic_id
            FROM papers
            ORDER BY vector_idx ASC
            """
        ).fetchall()

    total_db = len(rows)
    print(f"SQLite papers count : {total_db:,} | vectors.npy rows: {len(vecs):,}")

    if existing >= total_db and not force_rebuild:
        print("ChromaDB sudah sinkron penuh. Gunakan --force untuk rebuild ulang.")
        return

    uploaded = 0
    for start in range(0, total_db, batch_size):
        chunk = rows[start : start + batch_size]
        ids: list[str] = []
        docs: list[str] = []
        metas: list[dict] = []
        embs: list[list[float]] = []

        for r in chunk:
            vidx = int(r["vector_idx"])
            if vidx < 0 or vidx >= len(vecs):
                continue
            oid = str(r["openalex_id"]).strip()
            if not oid:
                continue
            ids.append(oid)
            docs.append(str(r["sbert_input_text"] or r["title"] or "")[:4000])
            metas.append(
                {
                    "topic_id": int(r["topic_id"]),
                    "publication_year": int(r["publication_year"]),
                    "cited_by_count": int(r["cited_by_count"]),
                    "work_type": str(r["work_type"] or "article"),
                    "primary_subfield": str(r["primary_subfield"] or ""),
                    "language": str(r["language"] or "en"),
                    "doi": str(r["doi"] or ""),
                    "source_name": str(r["source_name"] or "")[:200],
                    "publisher_name_verified": str(r["publisher_name_verified"] or "")[:200],
                    "vector_idx": vidx,
                }
            )
            embs.append(vecs[vidx].tolist())

        if ids:
            col.upsert(ids=ids, embeddings=embs, documents=docs, metadatas=metas)
            uploaded += len(ids)

        if uploaded % 5000 == 0 or start + batch_size >= total_db:
            elapsed = time.time() - t0
            print(f"  Progress ChromaDB upsert: {uploaded:,} / {total_db:,} ({elapsed:.1f}s)")

    final_count = col.count()
    print(f"SELESAI! ChromaDB collection '{CHROMA_COLLECTION_NAME}' kini berisi {final_count:,} dokumen dalam {time.time() - t0:.1f} detik.")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Bootstrap ChromaDB from SQLite + vectors.npy")
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    main(batch_size=args.batch_size, force_rebuild=args.force)
