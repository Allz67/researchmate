"""Auto-Emerging Topic Discovery from Outlier Pool (-1) & Automatic Topic Trend Recalculation."""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

import numpy as np
from google import genai
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

from .analytics_service import invalidate_dashboard_cache
from .config import GEMINI_API_KEY, GEMINI_FAST_MODEL
from .database import get_db
from .vector_store import vector_store

ACADEMIC_STOPWORDS = set(ENGLISH_STOP_WORDS) | {
    "paper", "papers", "study", "studies", "propose", "proposed", "proposes", "method",
    "methods", "approach", "approaches", "result", "results", "using", "used", "use",
    "based", "research", "model", "models", "data", "dataset", "datasets", "show", "shows",
    "however", "also", "et", "al", "analysis", "performance", "system", "systems", "problem",
    "new", "novel", "different", "various", "existing", "work", "present", "presents",
    "evaluate", "evaluation", "experiment", "experiments", "achieve", "improve", "improved",
    "compare", "comparison", "significant", "effective", "efficient", "provide", "high",
    "large", "small", "number", "time", "order", "task", "tasks", "application", "applications",
    "technique", "techniques", "framework", "algorithm", "algorithms", "information", "process",
    "review", "survey", "literature", "challenge", "challenges", "future", "recent", "state",
}


def _extract_cluster_keywords(texts: list[str], top_n: int = 8) -> list[str]:
    try:
        vec = TfidfVectorizer(
            stop_words=list(ACADEMIC_STOPWORDS),
            ngram_range=(1, 2),
            min_df=2,
            max_df=0.90,
            max_features=3000,
            token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z0-9\-]{2,}\b",
        )
        mat = vec.fit_transform(texts)
        scores = np.asarray(mat.mean(axis=0)).ravel()
        terms = vec.get_feature_names_out()
        order = np.argsort(scores)[::-1]
        picked: list[str] = []
        for idx in order:
            term = str(terms[idx]).strip()
            # Avoid near-duplicate substrings already selected
            if any(term in prev or prev in term for prev in picked[:4]):
                continue
            picked.append(term)
            if len(picked) >= top_n:
                break
        return picked
    except Exception:
        return ["emerging", "computer science"]


def _generate_topic_name_with_gemini(keywords: list[str], rep_titles: list[str]) -> str:
    fallback = " & ".join(w.title() for w in keywords[:2]) if keywords else "Emerging CS Topic"
    if not GEMINI_API_KEY:
        return fallback
    try:
        client = genai.Client(api_key=GEMINI_API_KEY)
        prompt = (
            "Generate a concise, publication-grade Computer Science research topic title (3 to 6 words, Title Case, English) "
            "summarizing the cluster's keywords and representative paper titles. "
            "Return ONLY the topic title, with no quotes, numbering, or explanation."
        )
        user_content = (
            f"Keywords: {', '.join(keywords)}\n"
            f"Representative Titles:\n" + "\n".join(f"- {t}" for t in rep_titles[:5])
        )
        inter = client.interactions.create(
            model=GEMINI_FAST_MODEL,
            system_instruction=prompt,
            input=user_content,
            generation_config={"max_output_tokens": 30},
            store=False,
        )
        name = re.sub(r"[\"'`#\n\r]+", "", (inter.output_text or "")).strip()
        return name if 4 <= len(name) <= 72 else fallback
    except Exception:
        return fallback


def discover_emerging_topics(
    min_cluster_size: int = 25,
    min_internal_cosine: float = 0.62,
    max_existing_centroid_sim: float = 0.72,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """
    Inspect the outlier incubator pool (topic_id = -1) for dense, genuinely novel emerging CS topics.
    When a cohesive cluster of >= min_cluster_size papers forms, automatically mints T60, T61, ...
    without scrambling existing T0..T59 IDs or requiring manual hardcoding.
    """
    if not vector_store.is_ready():
        vector_store.load_index()
    if vector_store.vectors is None or len(vector_store.vectors) == 0:
        return []

    with get_db() as conn:
        outlier_rows = conn.execute(
            """
            SELECT id, vector_idx, title, sbert_input_text, publication_year, cited_by_count, primary_subfield
            FROM papers
            WHERE topic_id = -1
            ORDER BY id ASC
            """
        ).fetchall()
        existing_topic_rows = conn.execute(
            "SELECT topic_id, display_name, centroid_umap_x, centroid_umap_y FROM topics"
        ).fetchall()

    if len(outlier_rows) < min_cluster_size:
        return []

    mat = vector_store.vectors
    valid_rows = [r for r in outlier_rows if int(r["vector_idx"]) < len(mat)]
    if len(valid_rows) < min_cluster_size:
        return []

    out_vidxs = np.array([int(r["vector_idx"]) for r in valid_rows], dtype=np.int64)
    out_vecs = mat[out_vidxs]

    # Agglomerative average-linkage cosine clustering over the outlier pool (<1s on CPU)
    clustering = AgglomerativeClustering(
        n_clusters=None,
        metric="cosine",
        linkage="average",
        distance_threshold=1.0 - min_internal_cosine,
    )
    labels = clustering.fit_predict(out_vecs)
    counts = Counter(labels)

    existing_centroids = vector_store.topic_centroids
    existing_ids = list(vector_store.topic_centroid_ids)
    next_tid = (max(existing_ids) + 1) if existing_ids else 0
    umap_lookup = {
        int(r["topic_id"]): (float(r["centroid_umap_x"]), float(r["centroid_umap_y"]), str(r["display_name"]))
        for r in existing_topic_rows
    }

    born_topics: list[dict[str, Any]] = []

    for lbl, cnt in counts.most_common():
        if cnt < min_cluster_size:
            continue

        member_pos = np.where(labels == lbl)[0]
        member_vecs = out_vecs[member_pos]
        centroid = member_vecs.mean(axis=0)
        centroid = centroid / max(float(np.linalg.norm(centroid)), 1e-12)

        # 1. Verify strong internal cohesion
        internal_sims = member_vecs @ centroid
        mean_cohesion = float(internal_sims.mean())
        if mean_cohesion < min_internal_cosine:
            continue

        # 2. Verify novelty vs. all existing topic centroids (prevent duplicates)
        if existing_centroids is not None and len(existing_centroids) > 0:
            sims_to_existing = existing_centroids @ centroid
            max_sim_existing = float(sims_to_existing.max())
            if max_sim_existing >= max_existing_centroid_sim:
                continue
        else:
            sims_to_existing = np.array([], dtype=np.float32)

        member_rows = [valid_rows[i] for i in member_pos]
        texts = [str(r["sbert_input_text"]) for r in member_rows]
        keywords = _extract_cluster_keywords(texts, top_n=8)

        # Top-5 most representative paper titles closest to cluster centroid
        rep_order = np.argsort(internal_sims)[::-1]
        rep_titles = [str(member_rows[i]["title"]) for i in rep_order[:5]]

        display_name = _generate_topic_name_with_gemini(keywords, rep_titles)
        slug_words = "_".join(keywords[:4]) if keywords else "emerging_topic"
        raw_label = f"{next_tid}_{slug_words}"
        kw_str = ", ".join(keywords)

        subfields = Counter(str(r["primary_subfield"]) for r in member_rows)
        dom_subfield, dom_cnt = subfields.most_common(1)[0]
        purity_pct = round((dom_cnt / len(member_rows)) * 100.0, 2)

        cits = [int(r["cited_by_count"] or 0) for r in member_rows]
        avg_cit = round(float(np.mean(cits)), 1)
        med_cit = int(np.median(cits))

        # Compute top-5 semantic neighbors + 2D UMAP position from nearest existing topics
        neighbors: list[dict[str, Any]] = []
        cx, cy = 0.0, 0.0
        if len(sims_to_existing) > 0:
            top_nb = np.argsort(sims_to_existing)[::-1][:5]
            wx_sum, wy_sum, w_tot = 0.0, 0.0, 0.0
            for j in top_nb:
                nb_tid = int(existing_ids[j])
                nb_sim = round(float(sims_to_existing[j]), 4)
                nb_ux, nb_uy, nb_name = umap_lookup.get(nb_tid, (0.0, 0.0, f"Topic {nb_tid}"))
                neighbors.append({"topic_id": nb_tid, "display_name": nb_name, "similarity": nb_sim})
                if len(neighbors) <= 3:
                    w = max(nb_sim, 0.1)
                    wx_sum += nb_ux * w
                    wy_sum += nb_uy * w
                    w_tot += w
            if w_tot > 0:
                cx = round(wx_sum / w_tot + 0.5, 4)
                cy = round(wy_sum / w_tot + 0.5, 4)

        topic_summary = {
            "topic_id": next_tid,
            "display_name": display_name,
            "raw_label": raw_label,
            "doc_count": len(member_rows),
            "mean_cohesion": round(mean_cohesion, 4),
            "keywords": keywords,
            "dominant_subfield": dom_subfield,
            "purity_pct": purity_pct,
            "rep_title_1": rep_titles[0] if rep_titles else "",
        }
        born_topics.append(topic_summary)

        if not dry_run:
            # Register centroid in live vector store
            vector_store.add_topic_centroid(next_tid, centroid)
            existing_centroids = vector_store.topic_centroids
            existing_ids = list(vector_store.topic_centroid_ids)

            with get_db() as conn:
                conn.execute(
                    """
                    INSERT INTO topics (
                        topic_id, display_name, raw_label, doc_count, proportion_pct, keywords,
                        dominant_subfield, purity_pct, avg_citations, median_citations,
                        rep_title_1, rep_title_2, centroid_umap_x, centroid_umap_y,
                        early_count, recent_count, growth_rate_pct, trend_status, neighbors_json
                    ) VALUES (?, ?, ?, ?, 0.0, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0.0, 'rising', ?)
                    """,
                    (
                        next_tid,
                        display_name,
                        raw_label,
                        len(member_rows),
                        kw_str,
                        dom_subfield,
                        purity_pct,
                        avg_cit,
                        med_cit,
                        rep_titles[0][:95] if len(rep_titles) > 0 else "",
                        rep_titles[1][:95] if len(rep_titles) > 1 else "",
                        cx,
                        cy,
                        json.dumps(neighbors, ensure_ascii=False),
                    ),
                )

                paper_db_ids = [int(r["id"]) for r in member_rows]
                paper_oa_ids = [str(r["openalex_id"]) for r in member_rows if r["openalex_id"]]
                placeholders = ",".join("?" for _ in paper_db_ids)
                conn.execute(
                    f"""
                    UPDATE papers
                    SET topic_id = ?, topic_label = ?, topic_keywords = ?
                    WHERE id IN ({placeholders})
                    """,
                    [next_tid, raw_label, kw_str, *paper_db_ids],
                )
                conn.commit()

            vector_store.update_topics_in_chroma(paper_oa_ids, next_tid)
            umap_lookup[next_tid] = (cx, cy, display_name)

        next_tid += 1

    if born_topics and not dry_run:
        vector_store.refresh_topic_name_cache()
        recalculate_all_topic_metrics()

    return born_topics


def recalculate_all_topic_metrics() -> dict[str, int]:
    """
    Recompute exact doc_count, proportion_pct, avg_citations, early/recent counts,
    growth_rate_pct, trend_status, and yearly topic_trends for all topics directly from SQLite `papers`.
    """
    with get_db() as conn:
        total_papers = max(int(conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]), 1)
        topic_ids = [int(r[0]) for r in conn.execute("SELECT topic_id FROM topics ORDER BY topic_id ASC").fetchall()]

        # Aggregate counts & citations per topic
        agg_rows = conn.execute(
            """
            SELECT
                topic_id,
                COUNT(*) AS cnt,
                ROUND(AVG(cited_by_count), 1) AS avg_cit,
                SUM(CASE WHEN publication_year BETWEEN 2021 AND 2023 THEN 1 ELSE 0 END) AS early_cnt,
                SUM(CASE WHEN publication_year >= 2024 THEN 1 ELSE 0 END) AS recent_cnt
            FROM papers
            WHERE topic_id >= 0
            GROUP BY topic_id
            """
        ).fetchall()
        agg_map = {int(r["topic_id"]): dict(r) for r in agg_rows}

        # Aggregate yearly frequencies
        yr_rows = conn.execute(
            """
            SELECT topic_id, publication_year AS year, COUNT(*) AS freq
            FROM papers
            WHERE topic_id >= 0
            GROUP BY topic_id, publication_year
            """
        ).fetchall()

        kw_rows = conn.execute("SELECT topic_id, keywords FROM topics").fetchall()
        kw_map = {int(r["topic_id"]): str(r["keywords"] or "") for r in kw_rows}

        updated = 0
        for tid in topic_ids:
            stats = agg_map.get(tid)
            if not stats:
                continue
            cnt = int(stats["cnt"])
            prop = round((cnt / total_papers) * 100.0, 2)
            avg_cit = float(stats["avg_cit"] or 0.0)
            early = int(stats["early_cnt"] or 0)
            recent = int(stats["recent_cnt"] or 0)
            growth_pct = round(((recent - early) / max(early, 1)) * 100.0, 2)
            if growth_pct >= 20.0:
                status = "rising"
            elif growth_pct <= -15.0:
                status = "cooling"
            else:
                status = "stable"

            conn.execute(
                """
                UPDATE topics
                SET doc_count = ?, proportion_pct = ?, avg_citations = ?,
                    early_count = ?, recent_count = ?, growth_rate_pct = ?, trend_status = ?
                WHERE topic_id = ?
                """,
                (cnt, prop, avg_cit, early, recent, growth_pct, status, tid),
            )
            updated += 1

        for yr in yr_rows:
            tid = int(yr["topic_id"])
            conn.execute(
                """
                INSERT INTO topic_trends(topic_id, year, frequency, words)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(topic_id, year) DO UPDATE SET frequency = excluded.frequency
                """,
                (tid, int(yr["year"]), int(yr["freq"]), kw_map.get(tid, "")[:120]),
            )

        conn.commit()

    invalidate_dashboard_cache()
    return {"topics_recalculated": updated, "total_papers": total_papers}
