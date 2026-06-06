"""Streamlit frontend for the LLMOps RAG pipeline.

This UI is fully decoupled from the AI logic: it talks to the FastAPI backend
purely over HTTP (``requests``). It provides:

* a file uploader wired to ``POST /upload``,
* a chat interface wired to ``POST /query``,
* a sidebar showing live backend / Phoenix connection status and a direct link
  to the Arize Phoenix tracing dashboard.

Run with:
    streamlit run frontend/app.py
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import requests
import streamlit as st

# The backend URL is configurable via env so the frontend stays portable.
BACKEND_URL: str = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")
PHOENIX_UI_URL: str = os.getenv("PHOENIX_UI_URL", "http://localhost:6006")
# Query is fast; uploads embed an entire document (many API calls + backoff),
# so it gets a much longer timeout. Both are overridable via env vars.
REQUEST_TIMEOUT: float = float(os.getenv("QUERY_TIMEOUT", "180"))
UPLOAD_TIMEOUT: float = float(os.getenv("UPLOAD_TIMEOUT", "1800"))


# ---------------------------------------------------------------------------
# Backend client helpers (thin, all error-handled)
# ---------------------------------------------------------------------------
def check_backend() -> Tuple[bool, Dict[str, Any]]:
    """Return (is_up, health_payload). Never raises."""
    try:
        resp = requests.get(f"{BACKEND_URL}/health", timeout=10)
        resp.raise_for_status()
        return True, resp.json()
    except Exception as exc:  # noqa: BLE001
        return False, {"error": str(exc)}


def check_phoenix() -> bool:
    """Best-effort liveness check for the Phoenix UI. Never raises."""
    try:
        requests.get(PHOENIX_UI_URL, timeout=5)
        return True
    except Exception:  # noqa: BLE001
        return False


def list_documents() -> List[Dict[str, Any]]:
    """Fetch all documents indexed across sessions via /documents. Never raises."""
    try:
        resp = requests.get(f"{BACKEND_URL}/documents", timeout=10)
        resp.raise_for_status()
        return resp.json().get("documents", []) or []
    except Exception:  # noqa: BLE001
        return []


def delete_document(file_name: str) -> Tuple[bool, str]:
    """Delete an indexed document via DELETE /documents/{file_name}."""
    try:
        resp = requests.delete(
            f"{BACKEND_URL}/documents/{quote(file_name, safe='')}",
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        return True, (
            f"Deleted **{data.get('file_name')}** "
            f"(-{data.get('chunks_removed', 0)} chunks)."
        )
    except requests.HTTPError as exc:
        return False, f"Delete failed: {_extract_detail(exc.response)}"
    except Exception as exc:  # noqa: BLE001
        return False, f"Delete failed: {exc}"


def _post_upload(
    name: str,
    content: bytes,
    content_type: Optional[str],
    force: bool = False,
) -> Tuple[bool, str, Dict[str, Any]]:
    """POST a document to /upload. Returns (ok, message, raw_response_data)."""
    try:
        files = {"file": (name, content, content_type or "application/octet-stream")}
        resp = requests.post(
            f"{BACKEND_URL}/upload",
            files=files,
            data={"force": str(force).lower()},
            timeout=UPLOAD_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        status = data.get("status", "indexed")
        duplicate_of = data.get("duplicate_of") or []

        if status == "unchanged":
            msg = (
                f"**{name}** is already indexed and unchanged — "
                "skipped re-embedding."
            )
        elif status == "reindexed":
            msg = (
                f"Updated **{name}** "
                f"(replaced {data.get('chunks_removed', 0)} old chunks with "
                f"{data.get('chunks_added')}, {data.get('total_chunks')} total)."
            )
        elif status == "duplicate":
            msg = f"**{name}** has duplicate content — awaiting confirmation."
        else:
            msg = (
                f"Indexed **{name}** "
                f"(+{data.get('chunks_added')} chunks, "
                f"{data.get('total_chunks')} total)."
            )

        if status != "duplicate" and duplicate_of:
            msg += (
                "\n\n⚠️ Same content is already indexed as: "
                + ", ".join(f"`{d}`" for d in duplicate_of)
                + "."
            )
        return True, msg, data
    except requests.HTTPError as exc:
        return False, f"Upload failed: {_extract_detail(exc.response)}", {}
    except Exception as exc:  # noqa: BLE001
        return False, f"Upload failed: {exc}", {}


def upload_document(
    file: Any, force: bool = False
) -> Tuple[bool, str, Dict[str, Any]]:
    """Send a Streamlit uploaded file to the backend /upload endpoint."""
    return _post_upload(
        file.name, file.getvalue(), getattr(file, "type", None), force
    )


def ask_question(question: str) -> Tuple[str, List[str]]:
    """Send a question to the backend /query endpoint. Returns (answer, contexts)."""
    try:
        resp = requests.post(
            f"{BACKEND_URL}/query",
            json={"question": question},
            timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("answer", ""), data.get("contexts", []) or []
    except requests.HTTPError as exc:
        return f"Error: {_extract_detail(exc.response)}", []
    except Exception as exc:  # noqa: BLE001
        return f"Error contacting backend: {exc}", []


def _extract_detail(response: Optional[requests.Response]) -> str:
    if response is None:
        return "unknown error"
    try:
        return str(response.json().get("detail", response.text))
    except Exception:  # noqa: BLE001
        return response.text or f"HTTP {response.status_code}"


# ---------------------------------------------------------------------------
# Page configuration + state
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="LLMOps RAG Pipeline",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded",
)

if "messages" not in st.session_state:
    st.session_state.messages = []  # list[dict(role, content, contexts)]


# ---------------------------------------------------------------------------
# Sidebar: connection status + Phoenix link
# ---------------------------------------------------------------------------
with st.sidebar:
    st.title("🧠 LLMOps RAG")
    st.caption("FastAPI · LlamaIndex · ChromaDB · Gemini · Phoenix")

    st.subheader("Connection Status")
    backend_up, health = check_backend()
    if backend_up:
        st.success("Backend API: online")
        index_info = health.get("index", {})
        st.metric("Indexed chunks", index_info.get("indexed_chunks", 0))

        files = index_info.get("ingested_files", [])
        if files:
            st.caption("Indexed files this session:")
            for fname in files:
                st.markdown(f"- `{fname}`")

        show_all = st.toggle(
            "Show all indexed files (all sessions)",
            value=False,
            help="Lists every document persisted in Chroma across all sessions.",
        )
        if show_all:
            documents = list_documents()
            if documents:
                st.caption(f"All indexed documents ({len(documents)} total):")
                for doc in documents:
                    fname = doc.get("file_name", "unknown")
                    info_col, del_col = st.columns([5, 1])
                    with info_col:
                        st.markdown(f"`{fname}` ({doc.get('chunks', 0)} chunks)")
                    with del_col:
                        if st.button(
                            "🗑️",
                            key=f"del_{fname}",
                            help=f"Delete {fname}",
                            use_container_width=True,
                        ):
                            with st.spinner(f"Deleting {fname}..."):
                                ok, msg = delete_document(fname)
                            (st.success if ok else st.error)(msg)
                            if ok:
                                st.rerun()
            else:
                st.caption("No documents indexed yet.")

        st.caption(f"LLM: `{index_info.get('llm_model', 'n/a')}`")
        st.caption(f"Embeddings: `{index_info.get('embedding_model', 'n/a')}`")
    else:
        st.error("Backend API: offline")
        st.caption(f"Could not reach `{BACKEND_URL}`.")
        st.code(str(health.get("error", "")), language="text")

    phoenix_up = check_phoenix()
    if phoenix_up:
        st.success("Phoenix tracing: online")
    else:
        st.warning("Phoenix tracing: not reachable")
    st.markdown(
        f"🔭 [Open Arize Phoenix Dashboard]({PHOENIX_UI_URL})",
        unsafe_allow_html=False,
    )

    st.divider()
    st.subheader("📄 Upload a document")
    uploaded = st.file_uploader(
        "PDF, TXT, or Markdown",
        type=["pdf", "txt", "md"],
        accept_multiple_files=False,
        disabled=not backend_up,
    )
    if uploaded is not None:
        if st.button("Index document", use_container_width=True, disabled=not backend_up):
            with st.spinner(f"Indexing {uploaded.name}..."):
                ok, msg, data = upload_document(uploaded)
            if ok and data.get("status") == "duplicate":
                # Hold for the user's decision instead of indexing a redundant copy.
                st.session_state.pending_dup = {
                    "name": uploaded.name,
                    "bytes": uploaded.getvalue(),
                    "type": getattr(uploaded, "type", None),
                    "duplicate_of": data.get("duplicate_of", []),
                }
                st.rerun()
            else:
                (st.success if ok else st.error)(msg)
                if ok:
                    st.rerun()

    # Duplicate-content confirmation prompt (same bytes as an existing document).
    pending = st.session_state.get("pending_dup")
    if pending:
        dups = ", ".join(f"`{d}`" for d in pending.get("duplicate_of", []))
        st.warning(
            f"**{pending['name']}** has the same content as already-indexed "
            f"{dups}. Index this duplicate anyway?"
        )
        yes_col, no_col = st.columns(2)
        with yes_col:
            if st.button("Index anyway", use_container_width=True, key="dup_confirm"):
                with st.spinner(f"Indexing {pending['name']}..."):
                    ok, msg, _ = _post_upload(
                        pending["name"],
                        pending["bytes"],
                        pending.get("type"),
                        force=True,
                    )
                st.session_state.pop("pending_dup", None)
                (st.success if ok else st.error)(msg)
                st.rerun()
        with no_col:
            if st.button("Cancel", use_container_width=True, key="dup_cancel"):
                st.session_state.pop("pending_dup", None)
                st.info("Cancelled — duplicate was not indexed.")
                st.rerun()

    st.divider()
    if st.button("🗑️ Clear chat", use_container_width=True):
        st.session_state.messages = []
        st.rerun()


# ---------------------------------------------------------------------------
# Main panel: chat interface
# ---------------------------------------------------------------------------
st.title("Retrieval-Augmented Chat")
st.caption(
    "Ask questions about your uploaded documents. Answers are grounded in "
    "retrieved context and fully traced in Arize Phoenix."
)

# Replay history.
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        contexts = message.get("contexts") or []
        if contexts:
            with st.expander(f"View {len(contexts)} retrieved context(s)"):
                for i, ctx in enumerate(contexts, start=1):
                    st.markdown(f"**Context {i}**")
                    st.text(ctx[:1500] + ("..." if len(ctx) > 1500 else ""))

# Chat input.
prompt = st.chat_input(
    "Ask a question about your documents..." if backend_up else "Backend offline...",
    disabled=not backend_up,
)
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            answer, contexts = ask_question(prompt)
        st.markdown(answer)
        if contexts:
            with st.expander(f"View {len(contexts)} retrieved context(s)"):
                for i, ctx in enumerate(contexts, start=1):
                    st.markdown(f"**Context {i}**")
                    st.text(ctx[:1500] + ("..." if len(ctx) > 1500 else ""))

    st.session_state.messages.append(
        {"role": "assistant", "content": answer, "contexts": contexts}
    )
