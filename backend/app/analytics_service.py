"""Analytics & Research Radar service powering the ResearchMate Dashboard."""

from __future__ import annotations

import json
import random
import time
from typing import Any

from .config import DATA_DIR, get_topic_display_name
from .database import get_db, serialize_paper_row

_DASHBOARD_CACHE: dict[str, Any] = {"ts": 0.0, "data": None}
_DASHBOARD_TTL_SEC = 120.0


def invalidate_dashboard_cache() -> None:
    _DASHBOARD_CACHE["ts"] = 0.0
    _DASHBOARD_CACHE["data"] = None


def _parse_topic_row(row: Any) -> dict[str, Any]:
    d = dict(row)
    return {
        "topic_id": int(d["topic_id"]),
        "display_name": d["display_name"],
        "raw_label": d["raw_label"],
        "doc_count": int(d["doc_count"]),
        "proportion_pct": float(d["proportion_pct"]),
        "keywords": [k.strip() for k in str(d["keywords"]).split(",") if k.strip()],
        "dominant_subfield": d["dominant_subfield"],
        "purity_pct": float(d["purity_pct"]),
        "avg_citations": float(d["avg_citations"]),
        "median_citations": int(d["median_citations"]),
        "rep_title_1": d["rep_title_1"],
        "rep_title_2": d["rep_title_2"],
        "centroid_umap_x": float(d["centroid_umap_x"]),
        "centroid_umap_y": float(d["centroid_umap_y"]),
        "early_count": int(d["early_count"]),
        "recent_count": int(d["recent_count"]),
        "growth_rate_pct": float(d["growth_rate_pct"]),
        "trend_status": d["trend_status"],
        "neighbors": json.loads(d["neighbors_json"] or "[]"),
    }


def get_dashboard_overview(force_refresh: bool = False) -> dict[str, Any]:
    now = time.time()
    if not force_refresh and _DASHBOARD_CACHE["data"] is not None and (now - _DASHBOARD_CACHE["ts"]) < _DASHBOARD_TTL_SEC:
        return _DASHBOARD_CACHE["data"]

    with get_db() as conn:
        total_papers = int(conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0])
        clustered_papers = int(conn.execute("SELECT COUNT(*) FROM papers WHERE topic_id >= 0").fetchone()[0])
        dynamic_papers = int(
            conn.execute("SELECT COUNT(*) FROM papers WHERE source_origin != 'bootstrap'").fetchone()[0]
        )
        year_row = conn.execute("SELECT MIN(publication_year) AS mn, MAX(publication_year) AS mx FROM papers").fetchone()
        min_year = int(year_row["mn"] or 2021)
        max_year = int(year_row["mx"] or 2026)

        topic_rows = conn.execute("SELECT * FROM topics ORDER BY doc_count DESC").fetchall()
        topics = [_parse_topic_row(r) for r in topic_rows]

        trend_rows = conn.execute(
            "SELECT topic_id, year, frequency, words FROM topic_trends WHERE topic_id >= 0 ORDER BY year ASC"
        ).fetchall()

        subfield_rows = conn.execute(
            """
            SELECT primary_subfield AS name, COUNT(*) AS count, ROUND(AVG(cited_by_count), 1) AS avg_citations
            FROM papers
            GROUP BY primary_subfield
            ORDER BY count DESC
            """
        ).fetchall()

        year_dist_rows = conn.execute(
            """
            SELECT publication_year AS year, COUNT(*) AS count
            FROM papers
            GROUP BY publication_year
            ORDER BY publication_year ASC
            """
        ).fetchall()

        last_sync = conn.execute(
            "SELECT run_id, finished_at, status, accepted_count, quarantined_count FROM sync_runs ORDER BY started_at DESC LIMIT 1"
        ).fetchone()

        # Stratified sample (~1,500 points) for lightweight interactive UMAP scatter backdrop
        sample_rows = conn.execute(
            """
            SELECT openalex_id, title, publication_year, cited_by_count, topic_id, umap_x, umap_y
            FROM papers
            WHERE topic_id >= 0 AND (id % 20 = 0)
            LIMIT 1600
            """
        ).fetchall()

    # Build sparklines map per topic
    sparklines: dict[int, list[dict[str, Any]]] = {}
    for tr in trend_rows:
        sparklines.setdefault(int(tr["topic_id"]), []).append(
            {"year": int(tr["year"]), "frequency": int(tr["frequency"])}
        )

    for t in topics:
        t["sparkline"] = sparklines.get(t["topic_id"], [])

    # Rising stars (fastest growth 2024-2026 vs 2021-2023, minimum 180 docs to stay meaningful)
    rising_stars = sorted(
        [t for t in topics if t["doc_count"] >= 180 and t["growth_rate_pct"] > 0],
        key=lambda x: x["growth_rate_pct"],
        reverse=True,
    )[:8]

    # Cooling / saturating topics
    cooling_topics = sorted(
        [t for t in topics if t["doc_count"] >= 180 and t["growth_rate_pct"] < 0],
        key=lambda x: x["growth_rate_pct"],
    )[:6]

    # High-impact topics (highest average citations)
    high_impact = sorted(topics, key=lambda x: x["avg_citations"], reverse=True)[:6]

    # Multi-year trend chart series for Top 6 largest topics
    top6_topics = topics[:6]
    years_all = sorted({int(tr["year"]) for tr in trend_rows})
    multi_year_chart: list[dict[str, Any]] = []
    for yr in years_all:
        point: dict[str, Any] = {"year": yr}
        for t in top6_topics:
            freq = next((s["frequency"] for s in t["sparkline"] if s["year"] == yr), 0)
            point[f"T{t['topic_id']}"] = freq
        multi_year_chart.append(point)

    multi_year_legend = [
        {
            "key": f"T{t['topic_id']}",
            "topic_id": t["topic_id"],
            "display_name": t["display_name"],
            "growth_rate_pct": t["growth_rate_pct"],
        }
        for t in top6_topics
    ]

    # Load model evaluation summary if available
    eval_path = DATA_DIR / "evaluation_report.json"
    eval_summary: dict[str, Any] = {}
    if eval_path.exists():
        try:
            eval_summary = json.loads(eval_path.read_text(encoding="utf-8"))
        except Exception:
            eval_summary = {}

    umap_bubbles = [
        {
            "topic_id": t["topic_id"],
            "display_name": t["display_name"],
            "x": round(t["centroid_umap_x"], 3),
            "y": round(t["centroid_umap_y"], 3),
            "z": t["doc_count"],
            "growth_rate_pct": t["growth_rate_pct"],
            "trend_status": t["trend_status"],
            "avg_citations": t["avg_citations"],
            "dominant_subfield": t["dominant_subfield"],
            "keywords": t["keywords"][:5],
        }
        for t in topics
    ]

    topic_name_map = {t["topic_id"]: t["display_name"] for t in topics}
    umap_points = [
        {
            "id": r["openalex_id"],
            "title": str(r["title"])[:90],
            "year": int(r["publication_year"]),
            "citations": int(r["cited_by_count"]),
            "topic_id": int(r["topic_id"]),
            "topic_name": topic_name_map.get(int(r["topic_id"]), get_topic_display_name(int(r["topic_id"]))),
            "x": round(float(r["umap_x"]), 3),
            "y": round(float(r["umap_y"]), 3),
        }
        for r in sample_rows
    ]

    result = {
        "kpis": {
            "total_papers": total_papers,
            "clustered_papers": clustered_papers,
            "coverage_pct": round((clustered_papers / max(total_papers, 1)) * 100.0, 2),
            "total_topics": len(topics),
            "year_range": [min_year, max_year],
            "dynamic_synced_papers": dynamic_papers,
            "coherence_cv": eval_summary.get("semantic_evaluation", {}).get("coherence_cv_final", 0.8624),
            "topic_diversity_pct": round(
                float(eval_summary.get("semantic_evaluation", {}).get("topic_diversity_final", 0.9383)) * 100.0, 2
            ),
            "external_purity_pct": round(
                float(
                    eval_summary.get("external_validity_vs_primary_subfield", {}).get("weighted_cluster_purity", 0.7979)
                )
                * 100.0,
                2,
            ),
            "last_sync": dict(last_sync) if last_sync else None,
        },
        "rising_stars": rising_stars,
        "cooling_topics": cooling_topics,
        "high_impact_topics": high_impact,
        "top_topics": topics[:12],
        "all_topics_summary": [
            {
                "topic_id": t["topic_id"],
                "display_name": t["display_name"],
                "doc_count": t["doc_count"],
                "growth_rate_pct": t["growth_rate_pct"],
                "trend_status": t["trend_status"],
                "avg_citations": t["avg_citations"],
                "dominant_subfield": t["dominant_subfield"],
                "keywords": t["keywords"][:6],
            }
            for t in topics
        ],
        "multi_year_chart": multi_year_chart,
        "multi_year_legend": multi_year_legend,
        "subfield_distribution": [dict(r) for r in subfield_rows],
        "year_distribution": [dict(r) for r in year_dist_rows],
        "umap_bubbles": umap_bubbles,
        "umap_points": umap_points,
    }
    _DASHBOARD_CACHE["data"] = result
    _DASHBOARD_CACHE["ts"] = time.time()
    return result


def get_topic_detail(topic_id: int) -> dict[str, Any] | None:
    with get_db() as conn:
        t_row = conn.execute("SELECT * FROM topics WHERE topic_id = ?", (topic_id,)).fetchone()
        if not t_row:
            return None

        topic = _parse_topic_row(t_row)

        trend_rows = conn.execute(
            "SELECT year, frequency, words FROM topic_trends WHERE topic_id = ? ORDER BY year ASC",
            (topic_id,),
        ).fetchall()

        # Top survey / review starter papers (most helpful for starting new research!)
        survey_rows = conn.execute(
            """
            SELECT * FROM papers
            WHERE topic_id = ? AND (work_type = 'review' OR LOWER(title) LIKE '%survey%' OR LOWER(title) LIKE '%review%')
            ORDER BY cited_by_count DESC, publication_year DESC
            LIMIT 6
            """,
            (topic_id,),
        ).fetchall()

        # Top cited papers overall in this topic
        top_paper_rows = conn.execute(
            """
            SELECT * FROM papers
            WHERE topic_id = ?
            ORDER BY cited_by_count DESC, publication_year DESC
            LIMIT 8
            """,
            (topic_id,),
        ).fetchall()

        # Latest breakthrough papers (2025-2026)
        recent_paper_rows = conn.execute(
            """
            SELECT * FROM papers
            WHERE topic_id = ?
            ORDER BY publication_year DESC, cited_by_count DESC
            LIMIT 6
            """,
            (topic_id,),
        ).fetchall()

    trends = [
        {
            "year": int(r["year"]),
            "frequency": int(r["frequency"]),
            "words": [w.strip() for w in str(r["words"]).split(",") if w.strip()],
        }
        for r in trend_rows
    ]

    neighbor_names = [n["display_name"] for n in topic["neighbors"][:2]]
    interdisciplinary_prompt = (
        f"Apa peluang riset lintas-bidang antara {topic['display_name']} dan {neighbor_names[0]} berdasarkan literatur terkini?"
        if neighbor_names
        else f"Apa celah penelitian (research gap) terbaru pada topik {topic['display_name']}?"
    )

    suggested_prompts = [
        f"Jelaskan metode paling dominan dan tantangan utama pada topik {topic['display_name']}.",
        f"Berikan 3 rekomendasi ide/arah penelitian baru yang masih terbuka di bidang {topic['display_name']}.",
        interdisciplinary_prompt,
    ]

    return {
        "topic": topic,
        "trends": trends,
        "survey_starters": [serialize_paper_row(r) for r in survey_rows],
        "top_papers": [serialize_paper_row(r) for r in top_paper_rows],
        "recent_papers": [serialize_paper_row(r) for r in recent_paper_rows],
        "suggested_prompts": suggested_prompts,
    }


def get_filter_options() -> dict[str, Any]:
    with get_db() as conn:
        topics = conn.execute(
            "SELECT topic_id, display_name, doc_count, trend_status FROM topics ORDER BY doc_count DESC"
        ).fetchall()
        subfields = conn.execute(
            "SELECT primary_subfield AS name, COUNT(*) AS count FROM papers GROUP BY primary_subfield ORDER BY count DESC"
        ).fetchall()
        work_types = conn.execute(
            "SELECT work_type AS name, COUNT(*) AS count FROM papers GROUP BY work_type ORDER BY count DESC"
        ).fetchall()
        years = conn.execute(
            "SELECT DISTINCT publication_year FROM papers ORDER BY publication_year ASC"
        ).fetchall()

    return {
        "topics": [dict(r) for r in topics],
        "subfields": [dict(r) for r in subfields],
        "work_types": [dict(r) for r in work_types],
        "years": [int(r["publication_year"]) for r in years],
    }


def get_chat_suggestions(client_id: str = "", topic_id: int | None = None) -> list[dict[str, Any]]:
    """Build 4 dynamic starter prompts from live DB topics, trends, and optional browser history."""
    with get_db() as conn:
        t_rows = conn.execute("SELECT * FROM topics ORDER BY doc_count DESC").fetchall()
        recent_titles: list[str] = []
        cid = (client_id or "").strip()[:80]
        if cid:
            s_rows = conn.execute(
                "SELECT title FROM chat_sessions WHERE client_id = ? ORDER BY updated_at DESC LIMIT 5",
                (cid,),
            ).fetchall()
            recent_titles = [str(r["title"] or "").lower() for r in s_rows if r["title"]]

    topics = [_parse_topic_row(r) for r in t_rows]
    if not topics:
        return []

    topic_map = {t["topic_id"]: t for t in topics}

    def _kw_phrase(t: dict[str, Any]) -> str:
        kws = [k for k in t.get("keywords", []) if len(k) >= 3][:2]
        return f" (seperti {', '.join(kws)})" if kws else ""

    def _growth_phrase(t: dict[str, Any]) -> str:
        g = float(t.get("growth_rate_pct", 0.0))
        return f" ({g:+.0f}%)" if g > 0 else ""

    # 1. If user filtered a specific topic, tailor all 4 cards to that topic
    if topic_id is not None and topic_id in topic_map:
        t = topic_map[topic_id]
        nb_name = t["neighbors"][0]["display_name"] if t.get("neighbors") else ""
        compare_prompt = (
            f"Bandingkan pendekatan riset antara {t['display_name']} dan {nb_name}, termasuk keunggulan, keterbatasan, serta peluang kolaborasi lintas-bidang."
            if nb_name
            else f"Bandingkan beberapa metode utama dalam topik {t['display_name']}{_kw_phrase(t)} dari sisi kinerja, keunggulan, dan keterbatasannya."
        )
        return [
            {
                "mode": "qa",
                "label": "Tanya Literatur",
                "topic_id": t["topic_id"],
                "prompt": f"Apa metode terbaru yang paling efektif pada topik {t['display_name']}{_kw_phrase(t)} berdasarkan literatur terkini?",
            },
            {
                "mode": "idea",
                "label": "Ide & Celah Riset",
                "topic_id": t["topic_id"],
                "prompt": f"Saya tertarik meneliti {t['display_name']}. Apa celah penelitian yang masih terbuka dan 3 ide judul penelitian yang kuat?",
            },
            {
                "mode": "idea",
                "label": "Arah & Peluang",
                "topic_id": t["topic_id"],
                "prompt": f"Bagaimana perkembangan tren penelitian pada {t['display_name']}{_growth_phrase(t)} dan tantangan apa yang masih belum terpecahkan?",
            },
            {
                "mode": "compare",
                "label": "Bandingkan Metode",
                "topic_id": t["topic_id"],
                "prompt": compare_prompt,
            },
        ]

    # 2. General dynamic mode: pick from live rising, popular, high-impact & neighbor pools
    used_ids: set[int] = set()

    def _pick(pool: list[dict[str, Any]]) -> dict[str, Any]:
        candidates = [t for t in pool if t["topic_id"] not in used_ids]
        if not candidates:
            candidates = [t for t in topics if t["topic_id"] not in used_ids] or topics
        chosen = random.choice(candidates)
        used_ids.add(chosen["topic_id"])
        return chosen

    # Rising / Emerging pool (include any auto-discovered emerging topics >= 60 + top rising topics)
    emerging = [t for t in topics if t["topic_id"] >= 60]
    rising_pool = emerging + sorted(
        [t for t in topics if t["doc_count"] >= 120 and (t["trend_status"] == "rising" or t["growth_rate_pct"] > 0)],
        key=lambda x: x["growth_rate_pct"],
        reverse=True,
    )[:12]
    if not rising_pool:
        rising_pool = topics[:12]

    popular_pool = topics[:15]
    high_impact_pool = sorted(
        [t for t in topics if t["doc_count"] >= 120],
        key=lambda x: x["avg_citations"],
        reverse=True,
    )[:15] or topics[:15]
    neighbor_pool = [t for t in topics[:25] if t.get("neighbors")]

    # Optional light personalization from this browser's own recent chat titles
    personalized_topic: dict[str, Any] | None = None
    if recent_titles:
        joined_hist = " ".join(recent_titles)
        scored: list[tuple[int, dict[str, Any]]] = []
        for t in topics:
            tokens = [w.lower() for w in t["display_name"].replace("/", " ").replace("&", " ").split() if len(w) >= 4]
            tokens += [k.lower() for k in t.get("keywords", [])[:4] if len(k) >= 4]
            hits = sum(1 for tok in set(tokens) if tok in joined_hist)
            if hits > 0:
                scored.append((hits, t))
        if scored:
            scored.sort(key=lambda x: x[0], reverse=True)
            personalized_topic = random.choice([item[1] for item in scored[:3]])

    t_rising = _pick(rising_pool)
    t_qa = _pick(popular_pool)

    if personalized_topic and personalized_topic["topic_id"] not in used_ids:
        t_idea = personalized_topic
        used_ids.add(t_idea["topic_id"])
        idea_label = "Lanjutan Minatmu"
    else:
        t_idea = _pick(high_impact_pool)
        idea_label = "Ide & Celah Riset"

    t_cmp = _pick(neighbor_pool or popular_pool)
    nb_candidates = [
        n for n in t_cmp.get("neighbors", []) if n.get("display_name") and n["display_name"] != t_cmp["display_name"]
    ]
    if nb_candidates:
        nb = random.choice(nb_candidates[:2])
        cmp_prompt = (
            f"Bandingkan pendekatan riset pada {t_cmp['display_name']} dengan {nb['display_name']}, "
            f"termasuk kelebihan, keterbatasan, dan potensi gabungannya."
        )
    else:
        cmp_prompt = (
            f"Bandingkan metode-metode utama dalam {t_cmp['display_name']}{_kw_phrase(t_cmp)} "
            f"dari sisi efektivitas dan keterbatasannya."
        )

    rising_badge = "Topik Baru Berkembang" if t_rising["topic_id"] >= 60 else "Topik Sedang Tren"

    return [
        {
            "mode": "qa",
            "label": "Tanya Literatur",
            "topic_id": t_qa["topic_id"],
            "prompt": f"Apa metode terbaru yang paling efektif untuk riset {t_qa['display_name']}{_kw_phrase(t_qa)} berdasarkan jurnal terkini?",
        },
        {
            "mode": "idea",
            "label": idea_label,
            "topic_id": t_idea["topic_id"],
            "prompt": f"Saya tertarik meneliti {t_idea['display_name']}. Apa celah penelitian yang masih terbuka dan 3 ide judul penelitian yang kuat?",
        },
        {
            "mode": "idea",
            "label": rising_badge,
            "topic_id": t_rising["topic_id"],
            "prompt": f"Topik {t_rising['display_name']} sedang tumbuh pesat{_growth_phrase(t_rising)}. Bagaimana perkembangannya dan peluang riset terbarunya?",
        },
        {
            "mode": "compare",
            "label": "Bandingkan Metode",
            "topic_id": t_cmp["topic_id"],
            "prompt": cmp_prompt,
        },
    ]
