"""ChromaDB Vector Store (PersistentClient / CloudClient) + SBERT encoder + incremental BERTopic centroid assigner."""

from __future__ import annotations

import ctypes
import json
import logging
import math
import os
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

logger = logging.getLogger("researchmate.vector_store")


def _to_chroma_safe_path(p: Path) -> str:
    """Return an ASCII-safe Windows 8.3 short path when the directory contains non-ASCII characters (e.g. OneDrive Japanese folder), so ChromaDB's native HNSW writer saves and reloads .bin files cleanly."""
    p.mkdir(parents=True, exist_ok=True)
    s = str(p.resolve())
    if os.name == "nt" and not s.isascii():
        buf = ctypes.create_unicode_buffer(1024)
        n = ctypes.windll.kernel32.GetShortPathNameW(s, buf, 1024)
        if n > 0 and buf.value.isascii():
            return buf.value
    return s

import numpy as np

from .config import (
    CHROMA_API_KEY,
    CHROMA_CLOUD_HOST,
    CHROMA_COLLECTION_NAME,
    CHROMA_DATABASE,
    CHROMA_PERSIST_DIR,
    CHROMA_TENANT,
    DATA_DIR,
    ENABLE_LOCAL_SBERT,
    GEMINI_API_KEY,
    GEMINI_FAST_MODEL,
    HF_TOKEN,
    LOW_MEMORY_MODE,
    OUTLIER_COSINE_THRESHOLD,
    SBERT_MODEL_NAME,
    get_topic_display_name,
)
from .database import get_db, serialize_paper_row


class ResearchVectorStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._model_lock = threading.Lock()
        self._sbert_model: Any = None
        self._model_error: str | None = None

        self.vectors_path: Path = DATA_DIR / "vectors.npy"
        self.centroids_path: Path = DATA_DIR / "topic_centroids.npy"
        self.centroid_ids_path: Path = DATA_DIR / "topic_centroid_ids.json"

        self.vectors: np.ndarray | None = None
        self.topic_centroids: np.ndarray | None = None
        self.topic_centroid_ids: list[int] = []
        self._topic_name_cache: dict[int, str] = {}

        # ChromaDB client & collection
        self._chroma_client: Any = None
        self._chroma_collection: Any = None
        self._chroma_mode: str = "uninitialized"
        self._chroma_error: str | None = None

        # Lightweight caches & HTTP client reuse (avoids redundant col.count(), TLS handshakes & HF stalls)
        self._chroma_count_cache: int | None = None
        self._chroma_count_ts: float = 0.0
        self._chroma_count_ttl_sec: float = 120.0
        self._year_bounds_cache: tuple[int, int] | None = None
        self._year_bounds_ts: float = 0.0
        self._year_bounds_ttl_sec: float = 300.0
        self._http_session: Any = None
        self._hf_cooldown_until: float = 0.0
        self._query_emb_cache: OrderedDict[str, np.ndarray] = OrderedDict()
        self._query_emb_cache_max: int = 128
        self._query_tr_cache: OrderedDict[str, str] = OrderedDict()
        self._query_tr_cache_max: int = 256
        self._gemini_client: Any = None
        self._gemini_tr_cooldown_until: float = 0.0

    # ------------------------------------------------------------------
    # ChromaDB Lifecycle
    # ------------------------------------------------------------------
    def init_chroma(self) -> Any | None:
        with self._lock:
            if self._chroma_collection is not None:
                return self._chroma_collection
            try:
                import chromadb
                from chromadb.config import Settings

                if CHROMA_API_KEY:
                    kwargs: dict[str, Any] = {
                        "api_key": CHROMA_API_KEY,
                        "database": CHROMA_DATABASE,
                    }
                    if CHROMA_TENANT:
                        kwargs["tenant"] = CHROMA_TENANT
                    if CHROMA_CLOUD_HOST:
                        kwargs["cloud_host"] = CHROMA_CLOUD_HOST
                    self._chroma_client = chromadb.CloudClient(**kwargs)
                    self._chroma_mode = "chromadb_cloud"
                else:
                    safe_path = _to_chroma_safe_path(CHROMA_PERSIST_DIR)
                    self._chroma_client = chromadb.PersistentClient(
                        path=safe_path,
                        settings=Settings(anonymized_telemetry=False),
                    )
                    self._chroma_mode = "chromadb_persistent"

                self._chroma_collection = self._chroma_client.get_or_create_collection(
                    name=CHROMA_COLLECTION_NAME,
                    metadata={"hnsw:space": "cosine"},
                )
                self._chroma_error = None
                self._chroma_count_cache = None
                self._chroma_count_ts = 0.0
                return self._chroma_collection
            except Exception as exc:
                self._chroma_error = str(exc)
                self._chroma_mode = "numpy_fallback"
                self._chroma_collection = None
                self._chroma_count_cache = 0
                self._chroma_count_ts = time.monotonic()
                return None

    def get_chroma_count(self, force_refresh: bool = False) -> int:
        col = self._chroma_collection
        if col is None:
            return 0
        now = time.monotonic()
        if (
            not force_refresh
            and self._chroma_count_cache is not None
            and (now - self._chroma_count_ts) < self._chroma_count_ttl_sec
        ):
            return self._chroma_count_cache
        try:
            count = int(col.count())
            with self._lock:
                self._chroma_count_cache = count
                self._chroma_count_ts = time.monotonic()
            return count
        except Exception:
            return self._chroma_count_cache if self._chroma_count_cache is not None else 0

    def invalidate_metadata_caches(self) -> None:
        with self._lock:
            self._chroma_count_cache = None
            self._chroma_count_ts = 0.0
            self._year_bounds_cache = None
            self._year_bounds_ts = 0.0

    def _get_year_bounds(self) -> tuple[int, int]:
        now = time.monotonic()
        if self._year_bounds_cache is not None and (now - self._year_bounds_ts) < self._year_bounds_ttl_sec:
            return self._year_bounds_cache
        try:
            with get_db() as conn:
                row = conn.execute("SELECT MIN(publication_year), MAX(publication_year) FROM papers").fetchone()
            lo = int(row[0]) if row and row[0] is not None else 2021
            hi = int(row[1]) if row and row[1] is not None else 2026
            with self._lock:
                self._year_bounds_cache = (lo, hi)
                self._year_bounds_ts = time.monotonic()
            return lo, hi
        except Exception:
            return 2021, 2026

    def get_backend_name(self) -> str:
        if self._chroma_collection is not None and self.get_chroma_count() > 0:
            return self._chroma_mode
        return "numpy_exact_cosine"

    def refresh_topic_name_cache(self) -> None:
        try:
            with get_db() as conn:
                rows = conn.execute("SELECT topic_id, display_name FROM topics").fetchall()
            with self._lock:
                self._topic_name_cache = {int(r["topic_id"]): str(r["display_name"]) for r in rows}
        except Exception:
            pass

    def resolve_topic_name(self, topic_id: int, fallback_label: str = "") -> str:
        if topic_id in self._topic_name_cache:
            return self._topic_name_cache[topic_id]
        return get_topic_display_name(topic_id, fallback_label)

    def load_index(self) -> None:
        with self._lock:
            if not LOW_MEMORY_MODE and self.vectors_path.exists():
                self.vectors = np.load(self.vectors_path).astype(np.float32)
            if self.centroids_path.exists() and self.centroid_ids_path.exists():
                self.topic_centroids = np.load(self.centroids_path).astype(np.float32)
                self.topic_centroid_ids = json.loads(self.centroid_ids_path.read_text(encoding="utf-8"))
        self.init_chroma()
        self.refresh_topic_name_cache()

    def is_ready(self) -> bool:
        if self._chroma_collection is not None and self.get_chroma_count() > 0:
            return True
        return self.vectors is not None and len(self.vectors) > 0

    # ------------------------------------------------------------------
    # SBERT Encoder (Local PyTorch OR Zero-RAM Hugging Face Inference API)
    # ------------------------------------------------------------------
    def _get_http_session(self) -> Any:
        if self._http_session is None:
            import requests

            self._http_session = requests.Session()
        return self._http_session

    def _encode_via_hf_api(self, texts: list[str]) -> np.ndarray | None:
        if not HF_TOKEN or not texts:
            return None
        now = time.monotonic()
        if len(texts) == 1:
            key = texts[0].strip().lower()
            with self._lock:
                cached = self._query_emb_cache.get(key)
                if cached is not None:
                    self._query_emb_cache.move_to_end(key)
                    return cached.reshape(1, -1)
        if now < self._hf_cooldown_until:
            return None
        try:
            session = self._get_http_session()
            url = f"https://router.huggingface.co/hf-inference/models/{SBERT_MODEL_NAME}/pipeline/feature-extraction"
            # wait_for_model=False avoids stalling worker threads when HF cold-starts; falls back cleanly to FTS5 centroid
            resp = session.post(
                url,
                headers={"Authorization": f"Bearer {HF_TOKEN}"},
                json={"inputs": texts, "options": {"wait_for_model": False}},
                timeout=5,
            )
            if resp.status_code != 200:
                if resp.status_code in (401, 403, 429, 500, 502, 503, 504):
                    self._hf_cooldown_until = time.monotonic() + (60.0 if resp.status_code in (401, 403, 429) else 25.0)
                return None
            arr = np.asarray(resp.json(), dtype=np.float32)
            if arr.ndim == 1:
                arr = arr.reshape(1, -1)
            elif arr.ndim == 3:
                arr = arr.mean(axis=1)
            if arr.shape[0] != len(texts) or arr.shape[1] != 768:
                return None
            norms = np.linalg.norm(arr, axis=1, keepdims=True)
            out = arr / np.maximum(norms, 1e-12)
            if len(texts) == 1:
                key = texts[0].strip().lower()
                with self._lock:
                    self._query_emb_cache[key] = out[0]
                    self._query_emb_cache.move_to_end(key)
                    while len(self._query_emb_cache) > self._query_emb_cache_max:
                        self._query_emb_cache.popitem(last=False)
            return out
        except Exception:
            self._hf_cooldown_until = time.monotonic() + 30.0
            return None

    def get_encoder(self) -> Any:
        if not ENABLE_LOCAL_SBERT:
            return None
        if self._sbert_model is not None:
            return self._sbert_model
        with self._model_lock:
            if self._sbert_model is not None:
                return self._sbert_model
            try:
                from sentence_transformers import SentenceTransformer

                self._sbert_model = SentenceTransformer(SBERT_MODEL_NAME, device="cpu")
                self._model_error = None
                return self._sbert_model
            except Exception as exc:
                self._model_error = str(exc)
                raise

    def encode(self, texts: list[str]) -> np.ndarray:
        if not ENABLE_LOCAL_SBERT:
            hf_vecs = self._encode_via_hf_api(texts)
            if hf_vecs is not None:
                return hf_vecs
            return self.encode_nonblocking(texts)
        model = self.get_encoder()
        vecs = model.encode(
            texts,
            batch_size=16,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        ).astype(np.float32)
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        return vecs / np.maximum(norms, 1e-12)

    def encode_nonblocking(self, texts: list[str]) -> np.ndarray:
        """Encode using SBERT if ready, HF Inference API in cloud mode, or FTS5-seeded ChromaDB 768-d centroid."""
        if self._sbert_model is not None:
            return self.encode(texts)
        if not ENABLE_LOCAL_SBERT:
            hf_vecs = self._encode_via_hf_api(texts)
            if hf_vecs is not None:
                return hf_vecs
        with self._lock:
            if not LOW_MEMORY_MODE and self.vectors is None and self.vectors_path.exists():
                self.vectors = np.load(self.vectors_path).astype(np.float32)
            mat = self.vectors
        dim = mat.shape[1] if mat is not None else 768
        out = np.zeros((len(texts), dim), dtype=np.float32)
        for i, txt in enumerate(texts):
            fts = self._fts_fallback(txt[:250], "", [], top_k=5, offset=0)
            seed_items = fts.get("items", [])
            vec = self._centroid_from_seed_items(seed_items)
            if vec is not None:
                out[i] = vec
            elif mat is not None and len(mat) > 0:
                v = mat.mean(axis=0)
                out[i] = v / max(float(np.linalg.norm(v)), 1e-12)
        return out

    def _centroid_from_seed_items(self, seed_items: list[dict[str, Any]]) -> np.ndarray | None:
        if not seed_items:
            return None
        # Prefer ChromaDB embeddings when available (works even without vectors.npy on cloud deploy)
        col = self._chroma_collection
        if col is not None and self.get_chroma_count() > 0:
            ids = [str(p["openalex_id"]) for p in seed_items if p.get("openalex_id")]
            if ids:
                try:
                    got = col.get(ids=ids, include=["embeddings"])
                    embs = got.get("embeddings")
                    got_ids = got.get("ids") or []
                    if embs is not None and len(embs) > 0:
                        emb_map = {str(gid): np.asarray(ev, dtype=np.float32) for gid, ev in zip(got_ids, embs)}
                        ordered = [emb_map[i] for i in ids if i in emb_map]
                        if ordered:
                            weights = np.array([1.0 / (k + 1.0) for k in range(len(ordered))], dtype=np.float32).reshape(-1, 1)
                            q_vec = (np.vstack(ordered) * weights).sum(axis=0)
                            return q_vec / max(float(np.linalg.norm(q_vec)), 1e-12)
                except Exception:
                    pass

        with self._lock:
            mat = self.vectors
        if mat is not None and len(mat) > 0:
            seed_idxs = [int(p["vector_idx"]) for p in seed_items if p.get("vector_idx") is not None and int(p["vector_idx"]) < len(mat)]
            if seed_idxs:
                weights = np.array([1.0 / (k + 1.0) for k in range(len(seed_idxs))], dtype=np.float32).reshape(-1, 1)
                q_vec = (mat[seed_idxs] * weights).sum(axis=0)
                return q_vec / max(float(np.linalg.norm(q_vec)), 1e-12)
        return None

    # ------------------------------------------------------------------
    # Topic Centroid Assignment & Live ChromaDB Upsert
    # ------------------------------------------------------------------
    def assign_topic(self, embedding: np.ndarray) -> tuple[int, float, float, float]:
        """Assign a single L2-normalized 768-d paper vector to the closest BERTopic centroid."""
        with self._lock:
            if self.topic_centroids is None or len(self.topic_centroid_ids) == 0:
                return -1, 0.0, 0.0, 0.0

            vec = embedding.astype(np.float32).reshape(-1)
            vec = vec / max(float(np.linalg.norm(vec)), 1e-12)
            sims = self.topic_centroids @ vec
            best_i = int(np.argmax(sims))
            best_sim = float(sims[best_i])
            assigned_topic = int(self.topic_centroid_ids[best_i]) if best_sim >= OUTLIER_COSINE_THRESHOLD else -1

        ux, uy = 0.0, 0.0
        if assigned_topic >= 0:
            with get_db() as conn:
                row = conn.execute(
                    "SELECT centroid_umap_x, centroid_umap_y FROM topics WHERE topic_id = ?",
                    (assigned_topic,),
                ).fetchone()
                if row:
                    ux = float(row["centroid_umap_x"]) + float(vec[0]) * 0.65
                    uy = float(row["centroid_umap_y"]) + float(vec[1]) * 0.65
        return assigned_topic, round(best_sim, 4), round(ux, 4), round(uy, 4)

    def append_vectors(self, new_vecs: np.ndarray) -> list[int]:
        """Thread-safe append of L2-normalized vectors for newly synced papers."""
        if len(new_vecs) == 0:
            return []
        new_vecs = new_vecs.astype(np.float32)
        norms = np.linalg.norm(new_vecs, axis=1, keepdims=True)
        new_vecs = new_vecs / np.maximum(norms, 1e-12)

        with self._lock:
            if LOW_MEMORY_MODE:
                # Avoid loading full 88+ MB vectors.npy into RAM in low-memory cloud mode
                return list(range(len(new_vecs)))
            if self.vectors is None and self.vectors_path.exists():
                self.vectors = np.load(self.vectors_path).astype(np.float32)
            start_idx = 0 if self.vectors is None else len(self.vectors)
            if self.vectors is None:
                self.vectors = new_vecs
            else:
                self.vectors = np.vstack([self.vectors, new_vecs])
            try:
                tmp_path = self.vectors_path.with_suffix(".tmp.npy")
                np.save(tmp_path, self.vectors)
                tmp_path.replace(self.vectors_path)
            except Exception:
                pass
            return list(range(start_idx, start_idx + len(new_vecs)))

    def upsert_papers_to_chroma(
        self,
        records: list[dict[str, Any]],
        embeddings: np.ndarray,
    ) -> int:
        """Live upsert newly synced or updated papers into ChromaDB with all primitive metadata."""
        if not records or len(embeddings) == 0:
            return 0
        col = self.init_chroma()
        if col is None:
            return 0

        vecs = embeddings.astype(np.float32)
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        vecs = vecs / np.maximum(norms, 1e-12)

        ids: list[str] = []
        docs: list[str] = []
        metas: list[dict[str, Any]] = []
        emb_list: list[list[float]] = []

        for rec, vec in zip(records, vecs):
            oid = str(rec.get("openalex_id") or "").strip()
            if not oid:
                continue
            ids.append(oid)
            docs.append(str(rec.get("sbert_input_text") or rec.get("title") or "")[:4000])
            metas.append(
                {
                    "topic_id": int(rec.get("topic_id", -1)),
                    "publication_year": int(rec.get("publication_year", 2021)),
                    "cited_by_count": int(rec.get("cited_by_count", 0)),
                    "work_type": str(rec.get("work_type") or "article"),
                    "primary_subfield": str(rec.get("primary_subfield") or ""),
                    "language": str(rec.get("language") or "en"),
                    "doi": str(rec.get("doi") or ""),
                    "source_name": str(rec.get("source_name") or "")[:200],
                    "publisher_name_verified": str(rec.get("publisher_name_verified") or "")[:200],
                    "vector_idx": int(rec.get("vector_idx", -1)),
                }
            )
            emb_list.append(vec.tolist())

        if not ids:
            return 0
        with self._lock:
            col.upsert(ids=ids, embeddings=emb_list, documents=docs, metadatas=metas)
            self._chroma_count_cache = None
            self._chroma_count_ts = 0.0
            self._year_bounds_cache = None
            self._year_bounds_ts = 0.0
        return len(ids)

    def update_topics_in_chroma(self, openalex_ids: list[str], new_topic_id: int) -> None:
        """Update topic_id metadata in ChromaDB when an emerging topic claims outlier papers."""
        col = self._chroma_collection
        if col is None or not openalex_ids:
            return
        try:
            got = col.get(ids=openalex_ids, include=["metadatas"])
            got_ids = got.get("ids") or []
            got_metas = got.get("metadatas") or []
            if not got_ids:
                return
            updated_metas = []
            for m in got_metas:
                nm = dict(m or {})
                nm["topic_id"] = int(new_topic_id)
                updated_metas.append(nm)
            with self._lock:
                col.update(ids=got_ids, metadatas=updated_metas)
        except Exception:
            pass

    def add_topic_centroid(self, topic_id: int, centroid_vec: np.ndarray) -> None:
        """Dynamically register a newly discovered emerging topic centroid (T60, T61, ...)."""
        vec = centroid_vec.astype(np.float32).reshape(1, -1)
        vec = vec / max(float(np.linalg.norm(vec)), 1e-12)
        with self._lock:
            if self.topic_centroids is None:
                self.topic_centroids = vec
                self.topic_centroid_ids = [int(topic_id)]
            elif int(topic_id) in self.topic_centroid_ids:
                idx = self.topic_centroid_ids.index(int(topic_id))
                self.topic_centroids[idx] = vec[0]
            else:
                self.topic_centroids = np.vstack([self.topic_centroids, vec])
                self.topic_centroid_ids.append(int(topic_id))
            tmp_c = self.centroids_path.with_suffix(".tmp.npy")
            np.save(tmp_c, self.topic_centroids)
            tmp_c.replace(self.centroids_path)
            self.centroid_ids_path.write_text(json.dumps(self.topic_centroid_ids), encoding="utf-8")

    # ------------------------------------------------------------------
    # Related Papers via ChromaDB (or NumPy fallback)
    # ------------------------------------------------------------------
    def find_related_papers(self, openalex_id: str, vector_idx: int | None = None, top_k: int = 5) -> list[dict[str, Any]]:
        """Find top-K semantically nearest papers using ChromaDB cosine HNSW (with NumPy fallback)."""
        col = self._chroma_collection
        if col is not None and self.get_chroma_count() > 0:
            try:
                got = col.get(ids=[openalex_id], include=["embeddings"])
                embs = got.get("embeddings")
                if embs is not None and len(embs) > 0:
                    q_emb = np.asarray(embs[0], dtype=np.float32).tolist()
                    res = col.query(
                        query_embeddings=[q_emb],
                        n_results=top_k + 2,
                        include=["distances"],
                    )
                    res_ids = (res.get("ids") or [[]])[0]
                    res_dists = (res.get("distances") or [[]])[0]
                    cand_pairs = [
                        (str(rid), round(max(0.0, 1.0 - float(dist)), 4))
                        for rid, dist in zip(res_ids, res_dists)
                        if str(rid) != openalex_id
                    ][:top_k]
                    if cand_pairs:
                        o_ids = [p[0] for p in cand_pairs]
                        sim_map = dict(cand_pairs)
                        placeholders = ",".join("?" for _ in o_ids)
                        with get_db() as conn:
                            rel_rows = conn.execute(
                                f"SELECT * FROM papers WHERE openalex_id IN ({placeholders})",
                                o_ids,
                            ).fetchall()
                        by_id = {str(r["openalex_id"]): r for r in rel_rows}
                        related = []
                        for oid in o_ids:
                            if oid in by_id:
                                rp = serialize_paper_row(by_id[oid])
                                rp["topic_display_name"] = self.resolve_topic_name(rp["topic_id"], rp["topic_label"])
                                rp["cosine_sim"] = sim_map[oid]
                                related.append(rp)
                        if related:
                            return related
            except Exception:
                pass

        # Fallback to NumPy matrix if available
        with self._lock:
            mat = self.vectors
        if mat is not None and vector_idx is not None and 0 <= vector_idx < len(mat):
            vec = mat[vector_idx]
            sims = mat @ vec
            sims[vector_idx] = -1.0
            top_idx = sims.argsort()[::-1][:top_k].tolist()
            placeholders = ",".join("?" for _ in top_idx)
            with get_db() as conn:
                rel_rows = conn.execute(f"SELECT * FROM papers WHERE vector_idx IN ({placeholders})", top_idx).fetchall()
            by_v = {int(r["vector_idx"]): r for r in rel_rows}
            related = []
            for vi in top_idx:
                if vi in by_v:
                    rp = serialize_paper_row(by_v[vi])
                    rp["topic_display_name"] = self.resolve_topic_name(rp["topic_id"], rp["topic_label"])
                    rp["cosine_sim"] = round(float(sims[vi]), 4)
                    related.append(rp)
            return related
        return []

    # ------------------------------------------------------------------
    # Hybrid Semantic Search via ChromaDB
    # ------------------------------------------------------------------
    def _build_chroma_where(
        self,
        topic_id: int | None,
        year_min: int | None,
        year_max: int | None,
        subfield: str | None,
        work_type: str | None,
    ) -> dict[str, Any] | None:
        conds: list[dict[str, Any]] = []
        if topic_id is not None:
            conds.append({"topic_id": {"$eq": int(topic_id)}})
        if year_min is not None or year_max is not None:
            corpus_min_y, corpus_max_y = self._get_year_bounds()
            # Skip redundant year bounds that match the entire corpus — avoids 30k-row EAV metadata scan in ChromaDB
            if year_min is not None and int(year_min) > corpus_min_y:
                conds.append({"publication_year": {"$gte": int(year_min)}})
            if year_max is not None and int(year_max) < corpus_max_y:
                conds.append({"publication_year": {"$lte": int(year_max)}})
        if subfield and subfield != "all":
            conds.append({"primary_subfield": {"$eq": subfield}})
        if work_type and work_type != "all":
            conds.append({"work_type": {"$eq": work_type}})
        if not conds:
            return None
        if len(conds) == 1:
            return conds[0]
        return {"$and": conds}

    def _query_chroma_hybrid(
        self,
        q_vec: np.ndarray,
        topic_id: int | None,
        year_min: int | None,
        year_max: int | None,
        subfield: str | None,
        work_type: str | None,
        top_k: int,
        offset: int,
        sort_by: str,
        mode_label: str,
    ) -> dict[str, Any] | None:
        col = self._chroma_collection
        if col is None:
            return None
        total_indexed = self.get_chroma_count()
        if total_indexed <= 0:
            return None

        where_filter = self._build_chroma_where(topic_id, year_min, year_max, subfield, work_type)
        # Retrieve generous candidate pool from ChromaDB HNSW for hybrid citation/recency reranking
        fetch_n = min(total_indexed, max(offset + top_k + 80, 140))

        try:
            t_chroma = time.perf_counter()
            q_kwargs: dict[str, Any] = {
                "query_embeddings": [q_vec.astype(np.float32).tolist()],
                "n_results": fetch_n,
                "include": ["distances", "metadatas"],
            }
            if where_filter is not None:
                q_kwargs["where"] = where_filter
            res = col.query(**q_kwargs)
            chroma_ms = (time.perf_counter() - t_chroma) * 1000.0
        except Exception:
            return None

        res_ids = (res.get("ids") or [[]])[0]
        res_dists = (res.get("distances") or [[]])[0]
        res_metas = (res.get("metadatas") or [[]])[0]
        if not res_ids:
            return {"total": 0, "mode": mode_label, "items": []}

        t_rerank = time.perf_counter()
        cos_scores = np.array([max(0.0, 1.0 - float(d)) for d in res_dists], dtype=np.float32)
        cand_cits = np.array([int((m or {}).get("cited_by_count", 0)) for m in res_metas], dtype=np.float32)
        cand_yrs = np.array([int((m or {}).get("publication_year", 2021)) for m in res_metas], dtype=np.float32)

        log_cits = np.log1p(np.maximum(cand_cits, 0.0))
        cit_norm = log_cits / max(float(log_cits.max()), 1.0)
        recency_norm = np.clip((cand_yrs - 2021.0) / 5.0, 0.0, 1.0)
        hybrid_scores = 0.74 * cos_scores + 0.16 * cit_norm + 0.10 * recency_norm

        if sort_by == "relevance":
            rank_key = cos_scores
        elif sort_by == "citations":
            rank_key = np.where(cos_scores >= 0.35, cand_cits + cos_scores * 10.0, cos_scores - 10.0)
        elif sort_by == "newest":
            rank_key = np.where(cos_scores >= 0.35, cand_yrs * 100.0 + cos_scores * 50.0, cos_scores - 10.0)
        else:
            rank_key = hybrid_scores

        relevant_count = int((cos_scores >= 0.30).sum())
        order = np.argsort(rank_key)[::-1][offset : offset + top_k]
        rerank_ms = (time.perf_counter() - t_rerank) * 1000.0
        if len(order) == 0:
            return {"total": relevant_count, "mode": mode_label, "items": []}

        selected_ids = [str(res_ids[i]) for i in order]
        score_lookup = {
            str(res_ids[i]): (round(float(cos_scores[i]), 4), round(float(hybrid_scores[i]), 4))
            for i in order
        }

        t_sql = time.perf_counter()
        placeholders = ",".join("?" for _ in selected_ids)
        with get_db() as conn:
            rows = conn.execute(
                f"SELECT * FROM papers WHERE openalex_id IN ({placeholders})",
                selected_ids,
            ).fetchall()
        sqlite_ms = (time.perf_counter() - t_sql) * 1000.0
        if chroma_ms >= 500.0 or sqlite_ms >= 300.0:
            logger.warning(
                "slow_chroma_hybrid mode=%s filtered=%s chroma_ms=%.1f rerank_ms=%.2f sqlite_ms=%.1f",
                mode_label,
                where_filter is not None,
                chroma_ms,
                rerank_ms,
                sqlite_ms,
            )

        row_by_id = {str(r["openalex_id"]): r for r in rows}
        items = []
        for oid in selected_ids:
            r = row_by_id.get(oid)
            if not r:
                continue
            p = serialize_paper_row(r)
            cs, hs = score_lookup[oid]
            p["topic_display_name"] = self.resolve_topic_name(p["topic_id"], p["topic_label"])
            p["cosine_sim"] = cs
            p["hybrid_score"] = hs
            items.append(p)

        return {
            "total": max(relevant_count, len(items)),
            "mode": mode_label,
            "items": items,
        }

    @staticmethod
    def _looks_indonesian(text: str) -> bool:
        """Fast heuristic to detect Indonesian or mixed ID-EN search queries without an LLM call."""
        tokens = [t.lower() for t in "".join(ch if ch.isalnum() else " " for ch in text).split() if len(t) >= 2]
        if not tokens:
            return False
        id_markers = {
            "dan", "yang", "untuk", "dari", "pada", "dengan", "atau", "dalam", "bisa", "apa",
            "bagaimana", "tentang", "terhadap", "menggunakan", "berbasis", "melalui", "secara",
            "deteksi", "pendeteksian", "klasifikasi", "prediksi", "analisis", "perbandingan",
            "pengaruh", "peningkatan", "pengembangan", "penerapan", "pemanfaatan", "penggunaan",
            "pengolahan", "pengenalan", "pencarian", "pemetaan", "rekomendasi", "ringkasan",
            "penyakit", "daun", "tanaman", "hama", "padi", "kanker", "otak", "jantung",
            "diagnosa", "kesehatan", "medis", "pasien", "tidur", "stres", "emosi", "wajah",
            "gambar", "citra", "suara", "bahasa", "teks", "berita", "hoaks", "sentimen",
            "komentar", "ujaran", "kebencian", "perundungan", "keamanan", "jaringan", "serangan",
            "penipuan", "keuangan", "perbankan", "kecerdasan", "buatan",
            "pembelajaran", "mesin", "awan", "komputasi", "terdistribusi", "privasi",
            "otomatis", "cerdas", "perangkat", "lunak", "rantai", "pasok", "cuaca", "banjir",
            "pendidikan", "siswa", "mahasiswa", "guru", "sekolah", "kuliah", "terbaru", "riset",
            "penelitian", "metode", "algoritma", "pelanggan", "transaksi", "kendaraan", "lalu",
            "lintas", "laut", "bawah", "sampah", "energi", "daya", "suhu", "udara", "kualitas",
            "optimasi", "jadwal", "penjadwalan", "pengguna", "kepercayaan", "etika",
        }
        if any(t in id_markers for t in tokens):
            if len(tokens) == 1 and tokens[0] in {"riset"}:
                return True
            return True
        # Check common Indonesian derivational affixes (skip short words & common English endings)
        en_endings = ("tion", "sion", "ment", "ness", "able", "ible", "ing", "ed", "al", "ic", "ous", "ive", "ity", "ize", "ise", "ery", "ary")
        for t in tokens:
            if len(t) >= 7 and not t.endswith(en_endings):
                if (t.startswith(("peng", "peny", "pem", "pen", "per")) and t.endswith("an")) or (t.startswith("ke") and t.endswith("an")):
                    return True
                if t.startswith(("meng", "meny", "mem", "men")) and t.endswith(("kan", "i")):
                    return True
        return False

    def _translate_search_query_id_to_en(self, query: str) -> str | None:
        """Translate Indonesian search query to crisp English academic keywords (cached, fast fallback)."""
        q_norm = query.strip()
        if not q_norm or not GEMINI_API_KEY or not self._looks_indonesian(q_norm):
            return None
        key = q_norm.lower()
        with self._lock:
            cached = self._query_tr_cache.get(key)
            if cached is not None:
                self._query_tr_cache.move_to_end(key)
                return cached if cached.lower() != key else None
        if time.monotonic() < self._gemini_tr_cooldown_until:
            return None
        try:
            if self._gemini_client is None:
                from google import genai

                with self._lock:
                    if self._gemini_client is None:
                        self._gemini_client = genai.Client(api_key=GEMINI_API_KEY)
            prompt = (
                "Translate this Indonesian Computer Science search query into a concise English academic "
                "search phrase (2 to 10 keywords) matching paper titles and abstracts. "
                "Preserve technical acronyms (e.g., YOLO, MRI, LLM, DDoS). "
                "Return ONLY the English keywords with no quotes, punctuation, or explanation."
            )
            t0 = time.perf_counter()
            inter = self._gemini_client.interactions.create(
                model=GEMINI_FAST_MODEL,
                system_instruction=prompt,
                input=q_norm,
                generation_config={"max_output_tokens": 40},
                store=False,
            )
            tr = (inter.output_text or "").strip().strip('"').strip("'").splitlines()[0].strip()
            dt_ms = (time.perf_counter() - t0) * 1000.0
            if dt_ms >= 1000.0:
                logger.info("search_query_translate_ms=%.1f len=%d", dt_ms, len(q_norm))
            if len(tr) >= 2:
                with self._lock:
                    self._query_tr_cache[key] = tr
                    self._query_tr_cache.move_to_end(key)
                    while len(self._query_tr_cache) > self._query_tr_cache_max:
                        self._query_tr_cache.popitem(last=False)
                return tr if tr.lower() != key else None
            return None
        except Exception:
            self._gemini_tr_cooldown_until = time.monotonic() + 30.0
            return None

    def search_papers(
        self,
        query: str = "",
        top_k: int = 20,
        offset: int = 0,
        topic_id: int | None = None,
        year_min: int | None = None,
        year_max: int | None = None,
        subfield: str | None = None,
        work_type: str | None = None,
        sort_by: str = "hybrid",
        translate_if_indonesian: bool = False,
    ) -> dict[str, Any]:
        """Hybrid semantic search backed by ChromaDB + SQLite filtered browse."""
        clauses: list[str] = []
        params: list[Any] = []

        if topic_id is not None:
            clauses.append("topic_id = ?")
            params.append(int(topic_id))
        if year_min is not None:
            clauses.append("publication_year >= ?")
            params.append(int(year_min))
        if year_max is not None:
            clauses.append("publication_year <= ?")
            params.append(int(year_max))
        if subfield and subfield != "all":
            clauses.append("primary_subfield = ?")
            params.append(subfield)
        if work_type and work_type != "all":
            clauses.append("work_type = ?")
            params.append(work_type)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        q_clean = (query or "").strip()

        # Browse mode (no query): fast SQLite paginated sort
        if not q_clean:
            order_sql = {
                "citations": "cited_by_count DESC, publication_year DESC",
                "newest": "publication_year DESC, cited_by_count DESC",
                "oldest": "publication_year ASC, cited_by_count DESC",
            }.get(sort_by, "cited_by_count DESC, publication_year DESC")

            with get_db() as conn:
                total = conn.execute(f"SELECT COUNT(*) FROM papers {where_sql}", params).fetchone()[0]
                rows = conn.execute(
                    f"SELECT * FROM papers {where_sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
                    [*params, top_k, offset],
                ).fetchall()

            items = []
            for r in rows:
                p = serialize_paper_row(r)
                p["topic_display_name"] = self.resolve_topic_name(p["topic_id"], p["topic_label"])
                p["cosine_sim"] = None
                p["hybrid_score"] = None
                items.append(p)
            return {"total": int(total), "mode": "browse", "items": items}

        # Optional cross-lingual ID -> EN query translation for Explorer so Indonesian queries match English papers
        translated_query: str | None = None
        q_effective = q_clean
        if translate_if_indonesian:
            translated_query = self._translate_search_query_id_to_en(q_clean)
            if translated_query:
                q_effective = translated_query

        def _attach_meta(res: dict[str, Any]) -> dict[str, Any]:
            if translated_query:
                res["translated_query"] = translated_query
            return res

        # Cloud zero-RAM mode (HF Inference API -> ChromaDB) or non-blocking fallback while local SBERT warms up
        if not ENABLE_LOCAL_SBERT:
            hf_vecs = self._encode_via_hf_api([q_effective])
            if hf_vecs is not None:
                chroma_res = self._query_chroma_hybrid(
                    q_vec=hf_vecs[0],
                    topic_id=topic_id,
                    year_min=year_min,
                    year_max=year_max,
                    subfield=subfield,
                    work_type=work_type,
                    top_k=top_k,
                    offset=offset,
                    sort_by=sort_by,
                    mode_label="chromadb_hf_semantic",
                )
                if chroma_res is not None:
                    return _attach_meta(chroma_res)
            return _attach_meta(
                self._pseudo_semantic_fallback(
                    q_effective, where_sql, params, top_k, offset, sort_by, topic_id, year_min, year_max, subfield, work_type
                )
            )

        if self._sbert_model is None:
            return _attach_meta(
                self._pseudo_semantic_fallback(
                    q_effective, where_sql, params, top_k, offset, sort_by, topic_id, year_min, year_max, subfield, work_type
                )
            )

        try:
            q_vec = self.encode([q_effective])[0]
            # Primary path: ChromaDB HNSW cosine query
            chroma_res = self._query_chroma_hybrid(
                q_vec=q_vec,
                topic_id=topic_id,
                year_min=year_min,
                year_max=year_max,
                subfield=subfield,
                work_type=work_type,
                top_k=top_k,
                offset=offset,
                sort_by=sort_by,
                mode_label="chromadb_semantic",
            )
            if chroma_res is not None:
                return _attach_meta(chroma_res)

            # Fallback path: NumPy exact cosine matrix
            return _attach_meta(
                self._numpy_cosine_search(q_vec, where_sql, params, top_k, offset, sort_by, "semantic")
            )
        except Exception:
            return _attach_meta(
                self._pseudo_semantic_fallback(
                    q_effective, where_sql, params, top_k, offset, sort_by, topic_id, year_min, year_max, subfield, work_type
                )
            )

    def _numpy_cosine_search(
        self,
        q_vec: np.ndarray,
        where_sql: str,
        params: list[Any],
        top_k: int,
        offset: int,
        sort_by: str,
        mode_label: str,
    ) -> dict[str, Any]:
        with self._lock:
            if LOW_MEMORY_MODE:
                # Avoid loading full 88+ MB vectors.npy into RAM in low-memory cloud mode
                return list(range(len(new_vecs)))
            if self.vectors is None and self.vectors_path.exists():
                self.vectors = np.load(self.vectors_path).astype(np.float32)
            mat = self.vectors

        if mat is None or len(mat) == 0:
            return {"total": 0, "mode": mode_label, "items": []}

        with get_db() as conn:
            cand_rows = conn.execute(
                f"SELECT vector_idx, cited_by_count, publication_year FROM papers {where_sql}",
                params,
            ).fetchall()

        if not cand_rows:
            return {"total": 0, "mode": mode_label, "items": []}

        cand_vec_idx = np.array([int(r["vector_idx"]) for r in cand_rows], dtype=np.int64)
        valid_mask = cand_vec_idx < len(mat)
        cand_vec_idx = cand_vec_idx[valid_mask]
        cand_cits = np.array([int(r["cited_by_count"]) for r in cand_rows], dtype=np.float32)[valid_mask]
        cand_yrs = np.array([int(r["publication_year"]) for r in cand_rows], dtype=np.float32)[valid_mask]

        cos_scores = mat[cand_vec_idx] @ q_vec
        log_cits = np.log1p(np.maximum(cand_cits, 0.0))
        cit_norm = log_cits / max(float(log_cits.max()), 1.0)
        recency_norm = np.clip((cand_yrs - 2021.0) / 5.0, 0.0, 1.0)
        hybrid_scores = 0.74 * cos_scores + 0.16 * cit_norm + 0.10 * recency_norm

        if sort_by == "relevance":
            rank_key = cos_scores
        elif sort_by == "citations":
            rank_key = np.where(cos_scores >= 0.35, cand_cits + cos_scores * 10.0, cos_scores - 10.0)
        elif sort_by == "newest":
            rank_key = np.where(cos_scores >= 0.35, cand_yrs * 100.0 + cos_scores * 50.0, cos_scores - 10.0)
        else:
            rank_key = hybrid_scores

        relevant_count = int((cos_scores >= 0.30).sum())
        order = np.argsort(rank_key)[::-1][offset : offset + top_k]
        selected_vec_idxs = [int(cand_vec_idx[i]) for i in order]
        score_lookup = {
            int(cand_vec_idx[i]): (round(float(cos_scores[i]), 4), round(float(hybrid_scores[i]), 4))
            for i in order
        }

        if not selected_vec_idxs:
            return {"total": 0, "mode": mode_label, "items": []}

        placeholders = ",".join("?" for _ in selected_vec_idxs)
        with get_db() as conn:
            rows = conn.execute(
                f"SELECT * FROM papers WHERE vector_idx IN ({placeholders})",
                selected_vec_idxs,
            ).fetchall()

        row_by_vidx = {int(r["vector_idx"]): r for r in rows}
        items = []
        for vidx in selected_vec_idxs:
            r = row_by_vidx.get(vidx)
            if not r:
                continue
            p = serialize_paper_row(r)
            cs, hs = score_lookup[vidx]
            p["topic_display_name"] = self.resolve_topic_name(p["topic_id"], p["topic_label"])
            p["cosine_sim"] = cs
            p["hybrid_score"] = hs
            items.append(p)

        return {"total": max(relevant_count, len(items)), "mode": mode_label, "items": items}

    def _pseudo_semantic_fallback(
        self,
        query: str,
        where_sql: str,
        params: list[Any],
        top_k: int,
        offset: int,
        sort_by: str = "hybrid",
        topic_id: int | None = None,
        year_min: int | None = None,
        year_max: int | None = None,
        subfield: str | None = None,
        work_type: str | None = None,
    ) -> dict[str, Any]:
        """Non-blocking semantic search using FTS5 seed documents projected onto SBERT 768-d vectors in ChromaDB."""
        t_fts = time.perf_counter()
        fts_res = self._fts_fallback(query, where_sql, params, top_k=8, offset=0, include_total=False)
        fts_ms = (time.perf_counter() - t_fts) * 1000.0
        seed_items = fts_res.get("items", [])
        q_vec = self._centroid_from_seed_items(seed_items)
        if q_vec is None:
            return self._fts_fallback(query, where_sql, params, top_k=top_k, offset=offset)

        if fts_ms >= 500.0:
            logger.warning("slow_fts_seed fts_ms=%.1f seeds=%d", fts_ms, len(seed_items))

        chroma_res = self._query_chroma_hybrid(
            q_vec=q_vec,
            topic_id=topic_id,
            year_min=year_min,
            year_max=year_max,
            subfield=subfield,
            work_type=work_type,
            top_k=top_k,
            offset=offset,
            sort_by=sort_by,
            mode_label="chromadb_centroid",
        )
        if chroma_res is not None:
            return chroma_res

        return self._numpy_cosine_search(q_vec, where_sql, params, top_k, offset, sort_by, "sbert_centroid")

    def _fts_fallback(
        self,
        query: str,
        where_sql: str,
        params: list[Any],
        top_k: int,
        offset: int,
        include_total: bool = True,
    ) -> dict[str, Any]:
        fts_skip = {
            "and", "or", "not", "near", "the", "for", "with", "from", "that", "this",
            "using", "based", "are", "was", "were", "has", "have", "can", "how", "what",
            "why", "who", "when", "where", "which", "into", "over", "about", "between",
            "dan", "yang", "untuk", "dari", "pada", "dengan", "atau", "dalam", "bisa",
            "apa", "bagaimana", "tentang", "ke", "di", "in", "of", "to", "on", "at",
            "by", "as", "is", "it", "an", "be",
        }
        raw_tokens = [t.lower() for t in "".join(ch if ch.isalnum() else " " for ch in query).split() if len(t) > 1]
        tokens = [t for t in raw_tokens if t not in fts_skip] or [t for t in raw_tokens if t not in {"and", "or", "not", "near"}]
        if not tokens:
            return {"total": 0, "mode": "fts_fallback", "items": []}
        fts_expr = " OR ".join(f'"{t}"' for t in tokens[:12])
        extra_where = where_sql.replace("WHERE ", "AND ") if where_sql else ""
        with get_db() as conn:
            total = 0
            if include_total:
                total = int(
                    conn.execute(
                        f"""
                        SELECT COUNT(*)
                        FROM papers p
                        JOIN papers_fts f ON p.id = f.rowid
                        WHERE papers_fts MATCH ? {extra_where}
                        """,
                        [fts_expr, *params],
                    ).fetchone()[0]
                )
            rows = conn.execute(
                f"""
                SELECT p.*, bm25(papers_fts) AS fts_rank
                FROM papers p
                JOIN papers_fts f ON p.id = f.rowid
                WHERE papers_fts MATCH ? {extra_where}
                ORDER BY fts_rank ASC, p.cited_by_count DESC
                LIMIT ? OFFSET ?
                """,
                [fts_expr, *params, top_k, offset],
            ).fetchall()

        items = []
        for r in rows:
            p = serialize_paper_row(r)
            p["topic_display_name"] = self.resolve_topic_name(p["topic_id"], p["topic_label"])
            p["cosine_sim"] = round(min(0.85, max(0.35, 1.0 / (1.0 + math.exp(float(r["fts_rank"]) * 0.1)))), 4)
            p["hybrid_score"] = p["cosine_sim"]
            items.append(p)
        return {"total": total if include_total else len(items), "mode": "fts_fallback", "items": items}


vector_store = ResearchVectorStore()
