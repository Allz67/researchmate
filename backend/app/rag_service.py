"""Gemini Interactions API RAG Chatbot Engine for ResearchMate."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import uuid
from typing import Any, Iterator

from google import genai

from .config import GEMINI_API_KEY, GEMINI_CHAT_MODEL, GEMINI_FAST_MODEL, get_topic_display_name
from .database import get_db, save_chat_turn, serialize_paper_row
from .vector_store import vector_store

logger = logging.getLogger("researchmate.rag")
_GEMINI_CLIENT: genai.Client | None = None
_GEMINI_CLIENT_LOCK = threading.Lock()


def _make_gemini_client() -> genai.Client:
    global _GEMINI_CLIENT
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY belum dikonfigurasi di file .env.")
    if _GEMINI_CLIENT is None:
        with _GEMINI_CLIENT_LOCK:
            if _GEMINI_CLIENT is None:
                _GEMINI_CLIENT = genai.Client(api_key=GEMINI_API_KEY)
    return _GEMINI_CLIENT


def _rewrite_query_for_retrieval(client: genai.Client, user_query: str, topic_hint: str = "") -> str:
    """Rewrite Indonesian/conversational query into a sharp English academic search query."""
    try:
        prompt = (
            "Convert the user's research question into a concise, information-rich English scientific search query "
            "(max 18 words) optimized for semantic search over Computer Science paper titles and abstracts. "
            "Return ONLY the English search query with no quotes, bullets, or explanations."
        )
        if topic_hint:
            prompt += f"\nOptional topic context: {topic_hint}"

        interaction = client.interactions.create(
            model=GEMINI_FAST_MODEL,
            system_instruction=prompt,
            input=user_query,
            generation_config={"max_output_tokens": 60},
            store=False,
        )
        rewritten = (interaction.output_text or "").strip().strip('"').strip("'")
        return rewritten if len(rewritten) >= 4 else user_query
    except Exception:
        return user_query


def _fetch_pinned_papers(pinned_ids: list[str]) -> list[dict[str, Any]]:
    if not pinned_ids:
        return []
    placeholders = ",".join("?" for _ in pinned_ids)
    with get_db() as conn:
        rows = conn.execute(
            f"SELECT * FROM papers WHERE openalex_id IN ({placeholders})",
            pinned_ids,
        ).fetchall()
    out = []
    for r in rows:
        p = serialize_paper_row(r)
        p["topic_display_name"] = vector_store.resolve_topic_name(p["topic_id"], p["topic_label"])
        p["cosine_sim"] = 1.0
        p["hybrid_score"] = 1.0
        p["is_pinned"] = True
        out.append(p)
    return out


def _build_system_instruction(mode: str, topic_context: str = "") -> str:
    base_rules = (
        "Anda adalah Rema, teman dan asisten riset ilmiah Ilmu Komputer dari platform ResearchMate. "
        "ATURAN KETAT ANTI-HALUSINASI:\n"
        "1. Jawab HANYA berdasarkan dokumen literatur [1] sampai [N] yang diberikan dalam konteks.\n"
        "2. Setiap pernyataan fakta, metode, angka, atau temuan WAJIB menyertakan sitasi inline seperti [1] atau [1][3].\n"
        "3. JANGAN PERNAH mengarang judul paper, penulis, DOI, atau temuan yang tidak ada pada konteks.\n"
        "4. Jika konteks paper belum cukup menjawab sebagian pertanyaan, sampaikan secara jujur bagian mana yang belum tercakup dalam korpus.\n"
        "5. Gunakan bahasa yang sama dengan bahasa pertanyaan pengguna (umumnya Bahasa Indonesia yang akademis namun jelas dan terstruktur)."
    )

    if mode == "idea":
        mode_guide = (
            "\n\nMODE AKTIF: RESEARCH IDEA & GAP ADVISOR.\n"
            "Susun jawaban terstruktur dengan 4 bagian Markdown:\n"
            "### 1. Lanskap Metode Dominan Saat Ini\n"
            "Rangkum pendekatan/algoritma utama yang banyak dipakai pada literatur terkait beserta sitasinya [x].\n"
            "### 2. Celah & Tantangan Penelitian (Research Gaps)\n"
            "Ekstrak keterbatasan, trade-off, atau tantangan terbuka yang tersirat/eksplisit dalam abstrak paper [x].\n"
            "### 3. Tiga Rekomendasi Arah Penelitian Baru\n"
            "Berikan 3 kandidat topik/judul riset yang konkret, realistis, dan berdasar langsung pada kombinasi literatur [x].\n"
            "### 4. Bacaan Awal yang Disarankan\n"
            "Sorot 2-3 paper paling fundamental dari daftar konteks untuk mulai dibaca."
        )
    elif mode == "compare":
        mode_guide = (
            "\n\nMODE AKTIF: PAPER COMPARISON MATRIX.\n"
            "Buat tabel perbandingan Markdown yang membandingkan seluruh paper dalam konteks dengan kolom: "
            "`Ref`, `Tahun`, `Fokus Masalah`, `Metode Utama`, `Temuan / Kontribusi`, dan `Sitasi`. "
            "Setelah tabel, berikan bagian **Sintesis Perbedaan & Kesamaan Utama** yang tajam beserta sitasi inline [x]."
        )
    else:
        mode_guide = (
            "\n\nMODE AKTIF: LITERATURE Q&A.\n"
            "Berikan sintesis jawaban ilmiah yang langsung menjawab inti pertanyaan pengguna, terstruktur dengan subjudul/poin yang mudah dipindai, "
            "dan pastikan setiap poin penting ditopang sitasi inline [x] yang merujuk pada paper konteks."
        )

    if topic_context:
        mode_guide += f"\n\nKONTEKS TREN BERTOPIC AKTIF:\n{topic_context}"

    return base_rules + mode_guide


def _format_paper_context(papers: list[dict[str, Any]]) -> str:
    blocks = []
    for idx, p in enumerate(papers, start=1):
        doi_str = f"https://doi.org/{p['doi']}" if p.get("doi") and not str(p["doi"]).startswith("http") else p.get("doi", "")
        blocks.append(
            f"[{idx}] JUDUL: {p['title']}\n"
            f"PENULIS: {p['authors'][:180]}\n"
            f"TAHUN: {p['publication_year']} | TIPE: {p['work_type']} | SITASI: {p['cited_by_count']} | "
            f"TOPIK: T{p['topic_id']} ({p.get('topic_display_name', '')})\n"
            f"SUMBER: {p['source_name']} ({p['publisher_name_verified']})\n"
            f"DOI: {doi_str}\n"
            f"ABSTRAK: {p['abstract'][:1500]}"
        )
    return "\n\n---\n\n".join(blocks)


def _get_topic_trend_context(topic_id: int | None) -> str:
    if topic_id is None or topic_id < 0:
        return ""
    with get_db() as conn:
        row = conn.execute(
            "SELECT display_name, doc_count, growth_rate_pct, trend_status, avg_citations, keywords, neighbors_json FROM topics WHERE topic_id = ?",
            (topic_id,),
        ).fetchone()
    if not row:
        return ""
    neighbors = [n["display_name"] for n in json.loads(row["neighbors_json"] or "[]")[:3]]
    return (
        f"Topik T{topic_id}: {row['display_name']} | Volume: {row['doc_count']} paper | "
        f"Pertumbuhan periode terbaru vs periode awal: {row['growth_rate_pct']:+.1f}% ({row['trend_status']}) | "
        f"Rata-rata sitasi: {row['avg_citations']} | Kata kunci c-TF-IDF: {row['keywords']} | "
        f"Topik tetangga terdekat: {', '.join(neighbors)}"
    )


def _validate_and_sanitize_citations(answer: str, max_index: int) -> tuple[str, dict[str, Any]]:
    """Verify inline citation indices [n] against retrieved top-m range (1..max_index) to prevent phantom citations."""
    # Ignore markdown hyperlinks [label](url) when scanning numeric citations
    cleaned_scan = re.sub(r"\[[^\]]+\]\([^)]+\)", "", answer)
    found: list[int] = []
    for match in re.finditer(r"\[(\d+(?:\s*,\s*\d+)*)\]", cleaned_scan):
        for part in match.group(1).split(","):
            part = part.strip()
            if part.isdigit():
                found.append(int(part))

    unique_cited = sorted(set(found))
    valid_cited = [n for n in unique_cited if 1 <= n <= max_index]
    invalid_cited = [n for n in unique_cited if n < 1 or n > max_index]

    sanitized = answer
    if invalid_cited:
        def _filter_group(m: re.Match[str]) -> str:
            parts = [p.strip() for p in m.group(1).split(",") if p.strip().isdigit()]
            kept = [p for p in parts if 1 <= int(p) <= max_index]
            return f"[{', '.join(kept)}]" if kept else ""

        # Strip out-of-range numeric citation markers while preserving valid indices and markdown links
        sanitized = re.sub(r"\[(\d+(?:\s*,\s*\d+)*)\](?!\()", _filter_group, answer)
        sanitized = re.sub(r"[ \t]{2,}", " ", sanitized)
        sanitized = re.sub(r" +([.,;:])", r"\1", sanitized).strip()

    validity_rate = round(len(valid_cited) / len(unique_cited), 4) if unique_cited else 1.0
    audit = {
        "cited_indices": unique_cited,
        "valid_cited_indices": valid_cited,
        "invalid_cited_indices": invalid_cited,
        "phantom_citation_count": len(invalid_cited),
        "citation_validity_rate": validity_rate,
    }
    return sanitized, audit


def stream_rag_chat(
    message: str,
    mode: str = "qa",
    session_id: str | None = None,
    client_id: str = "",
    topic_id: int | None = None,
    year_min: int | None = None,
    year_max: int | None = None,
    work_type: str | None = None,
    pinned_paper_ids: list[str] | None = None,
    top_k: int = 7,
) -> Iterator[str]:
    """Yield Server-Sent Events (SSE) payloads for live streaming RAG responses."""
    cid = (client_id or "").strip()[:80]
    sid = session_id or str(uuid.uuid4())
    # Prevent reusing a session owned by a different browser/client
    if session_id:
        with get_db() as conn:
            row = conn.execute(
                "SELECT client_id FROM chat_sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        if row and (row["client_id"] or "") != cid:
            sid = str(uuid.uuid4())
    pinned_ids = pinned_paper_ids or []
    topic_ctx = _get_topic_trend_context(topic_id)
    topic_hint = vector_store.resolve_topic_name(topic_id) if (topic_id is not None and topic_id >= 0) else ""

    def sse(event_type: str, data: dict[str, Any]) -> str:
        return f"event: {event_type}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    try:
        client = _make_gemini_client()
    except Exception as exc:
        yield sse("error", {"message": str(exc)})
        return

    # 1. Cross-lingual query rewriting (Indonesian -> crisp English scientific query)
    t_rag_start = time.perf_counter()
    rewritten_query = _rewrite_query_for_retrieval(client, message, topic_hint=topic_hint)
    rewrite_ms = (time.perf_counter() - t_rag_start) * 1000.0
    yield sse("meta", {"session_id": sid, "rewritten_query": rewritten_query, "mode": mode})

    # 2. Retrieve papers (pinned papers first + hybrid semantic retrieval)
    t_ret = time.perf_counter()
    pinned_papers = _fetch_pinned_papers(pinned_ids)
    seen_ids = {p["openalex_id"] for p in pinned_papers}

    need_more = max(0, top_k - len(pinned_papers))
    retrieved: list[dict[str, Any]] = list(pinned_papers)
    if need_more > 0:
        search_res = vector_store.search_papers(
            query=rewritten_query,
            top_k=need_more + len(seen_ids) + 3,
            topic_id=topic_id,
            year_min=year_min,
            year_max=year_max,
            work_type=work_type,
            sort_by="hybrid",
        )
        for p in search_res["items"]:
            if p["openalex_id"] not in seen_ids:
                p["is_pinned"] = False
                retrieved.append(p)
                seen_ids.add(p["openalex_id"])
            if len(retrieved) >= top_k:
                break
    retrieve_ms = (time.perf_counter() - t_ret) * 1000.0

    citations_payload = [
        {
            "index": idx,
            "openalex_id": p["openalex_id"],
            "title": p["title"],
            "authors": p["authors"],
            "publication_year": p["publication_year"],
            "cited_by_count": p["cited_by_count"],
            "work_type": p["work_type"],
            "source_name": p["source_name"],
            "doi": p["doi"],
            "oa_url": p["oa_url"],
            "topic_id": p["topic_id"],
            "topic_display_name": p.get(
                "topic_display_name",
                vector_store.resolve_topic_name(p["topic_id"], p.get("topic_label", "")),
            ),
            "cosine_sim": p.get("cosine_sim"),
            "hybrid_score": p.get("hybrid_score"),
            "is_pinned": bool(p.get("is_pinned", False)),
            "abstract_snippet": (p["abstract"][:320] + "...") if len(p["abstract"]) > 320 else p["abstract"],
        }
        for idx, p in enumerate(retrieved, start=1)
    ]

    # Push retrieved papers immediately so the UI Evidence Panel renders right away
    yield sse("citations", {"citations": citations_payload})

    if not retrieved:
        empty_msg = (
            "Maaf, tidak ditemukan publikasi yang cocok dengan filter dan kueri saat ini pada korpus ResearchMate. "
            "Coba longgarkan filter topik/tahun atau ubah kata kunci pencarian."
        )
        yield sse("delta", {"text": empty_msg})
        save_chat_turn(sid, mode, message, rewritten_query, empty_msg, [], client_id=cid)
        yield sse("done", {"session_id": sid, "model": GEMINI_CHAT_MODEL})
        return

    # 3. Construct strictly grounded prompt & stream via Gemini Interactions API
    system_instruction = _build_system_instruction(mode, topic_context=topic_ctx)
    context_block = _format_paper_context(retrieved)
    full_input = (
        f"PERTANYAAN PENGGUNA:\n{message}\n\n"
        f"LITERATUR TERVERIFIKASI DARI KORPUS RESEARCHMATE ({len(retrieved)} PUBLIKASI):\n\n"
        f"{context_block}\n\n"
        f"Susun jawaban sesuai instruksi sistem dengan sitasi inline [1] sampai [{len(retrieved)}]."
    )

    answer_parts: list[str] = []
    used_model = GEMINI_CHAT_MODEL
    interaction_id: str | None = None
    first_token_ms: float | None = None

    # Adaptive output token budget: compare mode generates wide Markdown tables and needs more headroom
    max_tokens = 3600 if mode == "compare" else 2600

    # Deduplicated fallback model chain so momentary 503/429 never stalls the user
    fallback_models = list(dict.fromkeys([GEMINI_CHAT_MODEL, "gemini-3.1-flash-lite", "gemini-4-hydrogen"]))
    for idx_m, candidate_model in enumerate(fallback_models):
        try:
            used_model = candidate_model
            stream = client.interactions.create(
                model=candidate_model,
                system_instruction=system_instruction,
                input=full_input,
                generation_config={"max_output_tokens": max_tokens},
                stream=True,
                store=False,
            )
            for event in stream:
                ev_type = getattr(event, "event_type", "")
                if ev_type == "interaction.created":
                    inter = getattr(event, "interaction", None)
                    if inter is not None:
                        interaction_id = getattr(inter, "id", None)
                elif ev_type == "step.delta":
                    delta = getattr(event, "delta", None)
                    if delta is not None and getattr(delta, "type", "") == "text":
                        chunk = getattr(delta, "text", "") or ""
                        if chunk:
                            if first_token_ms is None:
                                first_token_ms = (time.perf_counter() - t_rag_start) * 1000.0
                            answer_parts.append(chunk)
                            yield sse("delta", {"text": chunk})
            break
        except Exception as exc:
            err_str = str(exc)
            if answer_parts:
                yield sse("error", {"message": f"Stream terputus: {err_str}"})
                return
            if idx_m == len(fallback_models) - 1:
                friendly = (
                    "Kuota API Gemini sementara penuh (429/503) atau terjadi kendala koneksi API. "
                    f"Detail teknis: {err_str[:220]}"
                )
                yield sse("error", {"message": friendly})
                return

    raw_answer = "".join(answer_parts).strip()
    final_answer, citation_audit = _validate_and_sanitize_citations(raw_answer, len(citations_payload))
    save_chat_turn(sid, mode, message, rewritten_query, final_answer, citations_payload, interaction_id, client_id=cid)
    total_ms = (time.perf_counter() - t_rag_start) * 1000.0
    logger.info(
        "rag_turn mode=%s model=%s rewrite_ms=%.1f retrieve_ms=%.1f ttft_ms=%.1f total_ms=%.1f citations=%d",
        mode,
        used_model,
        rewrite_ms,
        retrieve_ms,
        first_token_ms or -1.0,
        total_ms,
        len(citations_payload),
    )
    yield sse(
        "done",
        {
            "session_id": sid,
            "model": used_model,
            "interaction_id": interaction_id,
            "citation_audit": citation_audit,
        },
    )
