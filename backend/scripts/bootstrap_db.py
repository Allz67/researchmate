"""Bootstrap SQLite DB and live Vector Store from bertopic_artifacts."""

from __future__ import annotations

import json
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import (
    ARTIFACTS_DIR,
    DATA_DIR,
    SQLITE_DB_PATH,
    SYNC_BATCH_LIMIT,
    SYNC_CRON_DAY_OF_WEEK,
    SYNC_CRON_HOUR,
    SYNC_CRON_MINUTE,
    SYNC_SCHEDULER_ENABLED,
    get_topic_display_name,
)
from app.database import init_db, utc_now_iso


def run_bootstrap(force: bool = False) -> None:
    t0 = time.time()
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    vectors_out = DATA_DIR / "vectors.npy"
    centroids_out = DATA_DIR / "topic_centroids.npy"
    centroid_ids_out = DATA_DIR / "topic_centroid_ids.json"
    eval_out = DATA_DIR / "evaluation_report.json"

    if SQLITE_DB_PATH.exists() and vectors_out.exists() and centroids_out.exists() and not force:
        conn = sqlite3.connect(str(SQLITE_DB_PATH))
        count = conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
        conn.close()
        if count >= 30000:
            print(f"Database already bootstrapped with {count:,} papers. Use --force to rebuild.")
            return

    if force and SQLITE_DB_PATH.exists():
        SQLITE_DB_PATH.unlink()

    print(f"Bootstrapping ResearchMate DB from: {ARTIFACTS_DIR}")
    init_db(SQLITE_DB_PATH)

    parquet_path = ARTIFACTS_DIR / "researchmate_documents_with_topics.parquet"
    csv_path = ARTIFACTS_DIR / "researchmate_documents_with_topics.csv"
    emb_path = ARTIFACTS_DIR / "sbert_embeddings_mpnet.npy"
    catalog_path = ARTIFACTS_DIR / "researchmate_topic_catalog.csv"
    tot_path = ARTIFACTS_DIR / "researchmate_topics_over_time.csv"
    eval_path = ARTIFACTS_DIR / "researchmate_evaluation_report.json"

    if parquet_path.exists():
        try:
            df = pd.read_parquet(parquet_path)
        except ImportError:
            df = pd.read_csv(csv_path)
    else:
        df = pd.read_csv(csv_path)

    embeddings = np.load(emb_path).astype(np.float32)
    # Ensure exact L2 unit normalization for instant cosine dot-product search
    norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
    embeddings = embeddings / np.maximum(norms, 1e-12)
    assert len(df) == len(embeddings), f"Row mismatch: df={len(df)} vs embeddings={len(embeddings)}"

    np.save(vectors_out, embeddings)
    print(f"Saved live vector matrix: {vectors_out} ({embeddings.shape}, {embeddings.nbytes / 1024**2:.1f} MB)")

    cat_df = pd.read_csv(catalog_path)
    tot_df = pd.read_csv(tot_path)

    if eval_path.exists():
        eval_out.write_text(eval_path.read_text(encoding="utf-8"), encoding="utf-8")

    # Compute normalized 768-d topic centroids and 2D UMAP topic centroids
    topic_ids_sorted = sorted([int(t) for t in cat_df["Topic_ID"].unique() if int(t) >= 0])
    centroid_matrix = np.zeros((len(topic_ids_sorted), embeddings.shape[1]), dtype=np.float32)
    umap_centroids: dict[int, tuple[float, float]] = {}
    raw_label_map: dict[int, str] = {}

    topic_col = df["topic_id"].astype(int).to_numpy()
    umap_x_col = df["umap_x"].astype(float).to_numpy()
    umap_y_col = df["umap_y"].astype(float).to_numpy()

    for idx, tid in enumerate(topic_ids_sorted):
        mask = topic_col == tid
        if mask.any():
            c_vec = embeddings[mask].mean(axis=0)
            c_vec = c_vec / max(float(np.linalg.norm(c_vec)), 1e-12)
            centroid_matrix[idx] = c_vec
            umap_centroids[tid] = (float(np.median(umap_x_col[mask])), float(np.median(umap_y_col[mask])))
            first_label = str(df.loc[mask, "topic_label"].iloc[0])
            raw_label_map[tid] = first_label

    np.save(centroids_out, centroid_matrix)
    centroid_ids_out.write_text(json.dumps(topic_ids_sorted), encoding="utf-8")

    # Compute top-5 interdisciplinary semantic neighbors per topic
    sim_matrix = centroid_matrix @ centroid_matrix.T
    neighbors_map: dict[int, list[dict[str, object]]] = {}
    for idx, tid in enumerate(topic_ids_sorted):
        sims = sim_matrix[idx].copy()
        sims[idx] = -1.0
        top_n_idx = np.argsort(sims)[::-1][:5]
        neighbors_map[tid] = [
            {
                "topic_id": int(topic_ids_sorted[j]),
                "display_name": get_topic_display_name(int(topic_ids_sorted[j])),
                "similarity": round(float(sims[j]), 4),
            }
            for j in top_n_idx
        ]

    # Compute exact growth rates from Topics Over Time (Recent 2024-2026 vs Early 2021-2023)
    tot_by_topic: dict[int, dict[int, int]] = {}
    for _, r in tot_df.iterrows():
        tid = int(r["Topic"])
        yr = int(r["Timestamp"])
        freq = int(r["Frequency"])
        tot_by_topic.setdefault(tid, {})[yr] = freq

    now_iso = utc_now_iso()
    conn = sqlite3.connect(str(SQLITE_DB_PATH))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=OFF;")

    # 1. Insert papers
    paper_records = []
    for vec_idx, r in enumerate(df.itertuples(index=False)):
        paper_records.append(
            (
                vec_idx,
                str(r.openalex_id or ""),
                str(r.sbert_input_text or ""),
                str(r.title or ""),
                str(r.abstract or ""),
                str(r.doi or ""),
                str(r.oa_url or ""),
                str(r.authors or ""),
                int(r.publication_year or 0),
                int(r.cited_by_count or 0),
                str(r.work_type or "article"),
                str(r.source_name or ""),
                str(r.publisher_name_verified or ""),
                str(r.language or "en"),
                str(r.primary_subfield or "Computer Science"),
                int(r.topic_id),
                str(r.topic_label or ""),
                str(r.topic_keywords or ""),
                float(r.umap_x or 0.0),
                float(r.umap_y or 0.0),
                "bootstrap",
                now_iso,
            )
        )

    conn.executemany(
        """
        INSERT INTO papers (
            vector_idx, openalex_id, sbert_input_text, title, abstract, doi, oa_url,
            authors, publication_year, cited_by_count, work_type, source_name,
            publisher_name_verified, language, primary_subfield, topic_id,
            topic_label, topic_keywords, umap_x, umap_y, source_origin, ingested_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        paper_records,
    )
    print(f"Inserted {len(paper_records):,} papers into SQLite + FTS5.")

    # 2. Insert topics
    topic_records = []
    for _, r in cat_df.iterrows():
        tid = int(r["Topic_ID"])
        yr_map = tot_by_topic.get(tid, {})
        early = sum(yr_map.get(y, 0) for y in (2021, 2022, 2023))
        recent = sum(yr_map.get(y, 0) for y in (2024, 2025, 2026))
        growth_pct = ((recent - early) / max(early, 1)) * 100.0
        if growth_pct >= 20.0:
            status = "rising"
        elif growth_pct <= -15.0:
            status = "cooling"
        else:
            status = "stable"

        cx, cy = umap_centroids.get(tid, (0.0, 0.0))
        raw_lbl = raw_label_map.get(tid, f"{tid}_topic")
        topic_records.append(
            (
                tid,
                get_topic_display_name(tid, raw_lbl),
                raw_lbl,
                int(r["Jumlah_Dokumen"]),
                float(r["Proporsi (%)"]),
                str(r["Kata_Kunci_cTFIDF_MMR"] or ""),
                str(r["Subbidang_Dominan"] or ""),
                float(r["Purity_Subbidang (%)"]),
                float(r["Rata_Rata_Sitasi"]),
                int(r["Median_Sitasi"]),
                str(r["Judul_Representatif_1"] or ""),
                str(r["Judul_Representatif_2"] or ""),
                cx,
                cy,
                early,
                recent,
                round(growth_pct, 2),
                status,
                json.dumps(neighbors_map.get(tid, []), ensure_ascii=False),
            )
        )

    conn.executemany(
        """
        INSERT INTO topics (
            topic_id, display_name, raw_label, doc_count, proportion_pct, keywords,
            dominant_subfield, purity_pct, avg_citations, median_citations,
            rep_title_1, rep_title_2, centroid_umap_x, centroid_umap_y,
            early_count, recent_count, growth_rate_pct, trend_status, neighbors_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        topic_records,
    )
    print(f"Inserted {len(topic_records)} topics with centroids, neighbors, and trend radar metrics.")

    # 3. Insert topic_trends
    trend_records = [
        (int(r["Topic"]), int(r["Timestamp"]), int(r["Frequency"]), str(r["Words"] or ""))
        for _, r in tot_df.iterrows()
    ]
    conn.executemany(
        "INSERT OR REPLACE INTO topic_trends(topic_id, year, frequency, words) VALUES (?, ?, ?, ?)",
        trend_records,
    )

    # 4. Initialize default scheduler & sync settings
    default_settings = [
        ("scheduler_enabled", "true" if SYNC_SCHEDULER_ENABLED else "false"),
        ("cron_day_of_week", SYNC_CRON_DAY_OF_WEEK),
        ("cron_hour", str(SYNC_CRON_HOUR)),
        ("cron_minute", str(SYNC_CRON_MINUTE)),
        ("batch_limit", str(SYNC_BATCH_LIMIT)),
        ("last_sync_from_date", "2026-11-01"),
    ]
    conn.executemany(
        "INSERT OR IGNORE INTO app_settings(key, value, updated_at) VALUES (?, ?, ?)",
        [(k, v, now_iso) for k, v in default_settings],
    )

    conn.commit()
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.close()
    print(f"Bootstrap completed cleanly in {time.time() - t0:.2f} seconds!")


if __name__ == "__main__":
    force_flag = "--force" in sys.argv
    run_bootstrap(force=force_flag)
