# pylint: disable=missing-module-docstring, missing-class-docstring, logging-fstring-interpolation, broad-exception-caught, line-too-long, too-many-locals, too-many-statements, wrong-import-position, unused-variable, missing-timeout, unused-import
import os
import shutil
import tempfile
import json
import logging
from contextlib import asynccontextmanager
from typing import List, Dict, Any, Optional
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel
from dotenv import load_dotenv
from openai import AsyncOpenAI

# Load dotenv from workspace root (one level up)
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

# Set up logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("RepoReader.Engine")

from downloader import parse_github_url, parse_github_ref, download_github_zip, extract_zip, DownloadError
from chunker import is_valid_file, chunk_file
from embedder import HFEmbedder
from vector_db import QdrantManager
from reranker import Reranker

# Initialize Qdrant Manager (Runs immediately when server starts.)
qdrant_manager = QdrantManager() #this calls __init__()inside your QdrantManager.Connection established once.


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Load the embedding model and verify Qdrant once at boot, so the first request is not slow/surprising."""
    try:
        HFEmbedder.embed_text("warm up")
        logger.info("Embedding model loaded and ready.")
    except Exception as e:
        logger.error(f"Embedding model failed to load: {e}")
    Reranker.rerank("warm up", [{"file_path": "x", "raw_code_content": "warm up"}], 1)
    ok, msg = qdrant_manager.health()
    (logger.info if ok else logger.error)(f"Qdrant: {msg}")
    yield


app = FastAPI(title="RepoReader AI Engine", lifespan=lifespan)

# Retrieval settings: fetch RETRIEVAL_CANDIDATES nearest chunks by vector, rerank them, keep RETRIEVAL_TOP_K for the prompt
RETRIEVAL_CANDIDATES = int(os.getenv("RETRIEVAL_CANDIDATES", "25"))
RETRIEVAL_TOP_K = int(os.getenv("RETRIEVAL_TOP_K", "4"))

# CORS middleware config
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    """Liveness/readiness check used by the Express backend and for manual debugging."""
    qdrant_ok, qdrant_msg = qdrant_manager.health()
    return {
        "status": "ok" if qdrant_ok else "degraded",
        "embedding_model": os.getenv("HF_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"),
        "embedding_loaded": HFEmbedder.is_loaded(),
        "reranker_loaded": Reranker.is_loaded(),
        "qdrant": qdrant_msg,
        "llm_model": os.getenv("LLM_MODEL"),
        "llm_base_url": os.getenv("LLM_API_BASE_URL"),
        "llm_key_configured": bool(os.getenv("LLM_API_KEY")),
    }

# Input Validation Models
class IndexRequest(BaseModel):
    repo_url: str
    repo_id: str
    github_token: Optional[str] = None

class ChatMessage(BaseModel):
    role: str #user
    content: str #hello

class ChatRequest(BaseModel):
    repo_id: str
    question: str
    chat_history: List[ChatMessage] = []


def embedding_text(chunk: dict) -> str:
    """Text that gets embedded for a chunk: the relative path plus the code."""
    return f"File: {chunk['file_path']}\n{chunk['raw_code_content']}"


def post_callback(callback_url: str, payload: dict):
    """Report indexing status to Express. Retried a few times so a briefly-restarting backend does not leave the repo stuck."""
    import requests
    import time
    for attempt in range(1, 4):
        try:
            requests.post(callback_url, json=payload, timeout=10).raise_for_status()
            return
        except Exception as cb_err:
            logger.error(f"Callback to Express failed (attempt {attempt}/3): {cb_err}")
            if attempt < 3:
                time.sleep(3 * attempt)


def run_indexing_pipeline(repo_url: str, repo_id: str, github_token: Optional[str] = None):
    """
    Background worker that fetches, chunks, embeds and indexes a repo in Qdrant.
    Sends status callback requests to the Express backend.
    """
    temp_dir = tempfile.mkdtemp(prefix="repo_reader_")
    zip_path = os.path.join(temp_dir, "archive.zip")
    extract_path = os.path.join(temp_dir, "extracted")

    collection_name = f"repo_{repo_id}"
    express_port = os.getenv("PORT", "5000")
    backend_url = os.getenv("BACKEND_URL", f"http://localhost:{express_port}")
    callback_url = f"{backend_url}/api/repos/{repo_id}/callback"

    try:
        # Step 1: Parse and download
        owner, repo_name = parse_github_url(repo_url)
        ref = parse_github_ref(repo_url)
        logger.info(f"Starting pipeline for {owner}/{repo_name}{' @ ' + ref if ref else ''} (ID: {repo_id})")

        # Override token from request if provided, else use environment
        token = github_token or os.getenv("GITHUB_TOKEN")
        download_github_zip(owner, repo_name, zip_path, token, ref)

        # Step 2: Extract
        extracted_root = extract_zip(zip_path, extract_path)

        # Step 3: Start from an empty vector collection. A retry after a partial failure (or a re-index)
        # must not pile new chunks on top of the old ones.
        qdrant_manager.init_collection(collection_name, fresh=True)

        # Step 4: Recursive traversal & batch processing
        chunk_buffer = []
        total_chunks_indexed = 0
        batch_size = 100

        for root, dirs, files in os.walk(extracted_root):
            for file in files:
                file_path = os.path.join(root, file)
                if not is_valid_file(file_path):
                    continue

                # Split file into overlapping chunks
                file_chunks = chunk_file(file_path, extracted_root)
                if not file_chunks:
                    continue

                chunk_buffer.extend(file_chunks)

                # Index in batches of 100
                while len(chunk_buffer) >= batch_size:
                    batch = chunk_buffer[:batch_size]
                    chunk_buffer = chunk_buffer[batch_size:]

                    # Embed & upload (file path is prepended so it contributes to the vector)
                    texts = [embedding_text(c) for c in batch]
                    embeddings = HFEmbedder.embed_batch(texts)
                    qdrant_manager.upsert_chunks(collection_name, batch, embeddings)
                    total_chunks_indexed += len(batch)

        # Ingest any remaining chunks in buffer
        if chunk_buffer:
            texts = [embedding_text(c) for c in chunk_buffer]
            embeddings = HFEmbedder.embed_batch(texts)
            qdrant_manager.upsert_chunks(collection_name, chunk_buffer, embeddings)
            total_chunks_indexed += len(chunk_buffer)

        if total_chunks_indexed == 0:
            raise ValueError("Repository contains no indexable source files (empty, or only binary/ignored files).")

        logger.info(f"Ingestion completed. Indexed {total_chunks_indexed} total chunks into Qdrant collection '{collection_name}'")

        # Send READY callback to Node.js backend
        logger.info(f"Sending success callback to Express: {callback_url}")
        post_callback(callback_url, {"status": "READY", "chunkCount": total_chunks_indexed})

    except Exception as e:
        # DownloadError / ValueError messages are written for the UI; anything else gets a generic, safe message.
        if isinstance(e, (DownloadError, ValueError)):
            user_error = str(e)
        else:
            logger.error(f"Error executing indexing pipeline: {e}", exc_info=True)
            user_error = f"Indexing failed in the AI engine ({type(e).__name__}). Check the engine logs and retry."
        logger.error(f"Indexing failed for {repo_id}: {user_error}")
        logger.info(f"Sending failure callback to Express: {callback_url}")
        post_callback(callback_url, {"status": "FAILED", "error": user_error[:300]})
    finally:
        # Step 5: Clean up temp directory
        try:
            shutil.rmtree(temp_dir)
            logger.info(f"Cleaned up temp directory: {temp_dir}")
        except Exception as e:
            logger.warning(f"Failed to clean up temp directory {temp_dir}: {e}")


@app.post("/index-repo")
async def index_repo(payload: IndexRequest, background_tasks: BackgroundTasks):
    """
    Triggers repository indexing asynchronously.
    """
    try:
        # Validate URL before running background task
        parse_github_url(payload.repo_url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    # Queue the indexing task
    background_tasks.add_task(
        run_indexing_pipeline,
        payload.repo_url,
        payload.repo_id,
        payload.github_token
    )

    return {"status": "accepted", "message": "Indexing has started in the background."}


def friendly_llm_error(err: Exception, model: str) -> str:
    """Map provider exceptions to short messages that are safe to show in the UI (no keys, no stack traces)."""
    text = str(err)
    if "401" in text or "403" in text:
        return "LLM provider rejected the API key (check LLM_API_KEY in .env)."
    if "404" in text or "410" in text:
        return f"LLM model '{model}' is not available at this provider (check LLM_MODEL in .env)."
    if "429" in text:
        return "LLM provider rate limit reached. Wait a moment and try again."
    if "Connection" in text or "timed out" in text.lower() or "timeout" in text.lower():
        return f"Could not reach the LLM provider at {os.getenv('LLM_API_BASE_URL')} (network/timeout)."
    return f"LLM request failed: {text[:200]}"


@app.post("/chat/query")
async def chat_query(payload: ChatRequest):
    """
    Handles RAG search and returns a Server-Sent Events stream with LLM completion.
    """
    logger.info(f"Received chat request. Question: '{payload.question}', History size: {len(payload.chat_history)}")
    for idx, msg in enumerate(payload.chat_history):
        logger.info(f"  History[{idx}]: role={msg.role}, content_len={len(msg.content)}")
    collection_name = f"repo_{payload.repo_id}"

    # 1. Embed user question (CPU-bound, so off the event loop: /health and other requests stay responsive)
    try:
        query_vector = await run_in_threadpool(HFEmbedder.embed_text, payload.question)
    except Exception as e:
        logger.error(f"Failed to embed question: {e}")
        raise HTTPException(status_code=500, detail="Failed to generate query embedding.")

    # 2. Perform search in Qdrant
    if not qdrant_manager.collection_exists(collection_name):
        logger.error(f"Qdrant collection '{collection_name}' does not exist (repo was never indexed, or the index was lost).")
        raise HTTPException(status_code=404, detail="This repository has no vector index. Re-index it and try again.")

    candidates = await run_in_threadpool(qdrant_manager.search_similar_chunks, collection_name, query_vector, RETRIEVAL_CANDIDATES)
    matches = await run_in_threadpool(Reranker.rerank, payload.question, candidates, RETRIEVAL_TOP_K)
    if not matches:
        logger.info(f"No semantic matches found in Qdrant collection '{collection_name}'. Using empty context.")
    else:
        logger.info("Retrieved: " + ", ".join(f"{m['file_path']}:{m['start_line']}-{m['end_line']}" for m in matches))

    # 3. Format citations and context
    citations = []
    formatted_context = ""
    for i, match in enumerate(matches, 1):
        citations.append({
            "index": i,
            "file_path": match["file_path"],
            "file_name": match["file_name"],
            "start_line": match["start_line"],
            "end_line": match["end_line"],
            "raw_code_content": match["raw_code_content"]
        })
        formatted_context += f"--- CITATION {i} ---\n"
        formatted_context += f"File: {match['file_path']} (Lines {match['start_line']}-{match['end_line']})\n"
        formatted_context += f"Code:\n{match['raw_code_content']}\n\n"

    # 4. Construct System Prompt
    system_prompt = f"""You are a helpful, advanced technical onboarding assistant. Your goal is to explain concepts and code within the repository context as clearly and comprehensively as possible.

Guidelines:
1. If the user's question is related to the repository, explain everything very clearly, step-by-step, using the provided code context. Always cite the precise file name and line numbers when referencing code.
2. Questions like "what does this project do", "how does X work here", "where is Y implemented" are ALWAYS about the repository. Answer them directly from the context. Never open such an answer with a disclaimer.
3. ONLY if the question is clearly about something else entirely (general trivia, a different product, small talk) and the retrieved snippets are irrelevant to it, answer from general knowledge and begin with exactly: "⚠️ Note: This query is not related to the provided repository codebase." Never write that note and then answer from the context anyway.
4. The retrieved context is only a few snippets of the repository, not the whole codebase. If the snippets only partially cover the question, answer from what you have and say briefly what could not be confirmed.
5. When both implementation files and test files are retrieved, explain the implementation first and use the tests as supporting evidence of behaviour.

[RETRIEVED CODE CONTEXT]
{formatted_context}
"""

    # 5. Connect to LLM Chat provider (OpenAI compatible)
    llm_api_key = os.getenv("LLM_API_KEY")
    llm_api_base = os.getenv("LLM_API_BASE_URL")
    llm_model = os.getenv("LLM_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b")
    llm_max_tokens = int(os.getenv("LLM_MAX_TOKENS", "2048"))
    llm_temperature = float(os.getenv("LLM_TEMPERATURE", "0.2"))
    # NVIDIA nemotron models accept a hidden "thinking" phase; off by default (faster answers for demos).
    enable_thinking = os.getenv("LLM_ENABLE_THINKING", "false").lower() == "true"
    extra_body = {"chat_template_kwargs": {"enable_thinking": enable_thinking}} if "nemotron" in llm_model.lower() else {}

    if not llm_api_key:
        logger.error("LLM_API_KEY is missing from environment variables.")
        raise HTTPException(status_code=500, detail="LLM configuration error: API Key is missing on backend server.")

    # SSE Stream generator
    async def sse_event_stream():
        # First send citation metadata to the client
        yield f"data: {json.dumps({'type': 'citations', 'citations': citations})}\n\n"

        try:
            client = AsyncOpenAI(api_key=llm_api_key, base_url=llm_api_base, timeout=120, max_retries=1)

            # Format chat history for OpenAI SDK
            system_role_supported = os.getenv("LLM_SYSTEM_ROLE_SUPPORTED", "true").lower() == "true"

            if system_role_supported:
                messages = [{"role": "system", "content": system_prompt}]
                for msg in payload.chat_history:
                    messages.append({"role": msg.role, "content": msg.content})
                messages.append({"role": "user", "content": payload.question})
            else:
                messages = []
                for msg in payload.chat_history:
                    messages.append({"role": msg.role, "content": msg.content})
                query_with_system = f"{system_prompt}\n\n[USER QUESTION]\n{payload.question}"
                messages.append({"role": "user", "content": query_with_system})

            try:
                response = await client.chat.completions.create(
                    model=llm_model,
                    messages=messages,
                    max_tokens=llm_max_tokens,
                    temperature=llm_temperature,
                    top_p=0.9,
                    stream=True,
                    extra_body=extra_body
                )
            except Exception as api_err:
                err_str = str(api_err)
                if system_role_supported and ("system role" in err_str.lower() or "system message" in err_str.lower()):
                    logger.warning(f"System role error detected during LLM call ({err_str}). Retrying with system prompt inside user message...")
                    fallback_messages = []
                    for msg in payload.chat_history:
                        fallback_messages.append({"role": msg.role, "content": msg.content})
                    query_with_system = f"{system_prompt}\n\n[USER QUESTION]\n{payload.question}"
                    fallback_messages.append({"role": "user", "content": query_with_system})

                    response = await client.chat.completions.create(
                        model=llm_model,
                        messages=fallback_messages,
                        max_tokens=llm_max_tokens,
                        temperature=llm_temperature,
                        top_p=0.9,
                        stream=True,
                        extra_body=extra_body
                    )
                else:
                    raise api_err

            async for chunk in response:
                if chunk.choices and len(chunk.choices) > 0:
                    delta = chunk.choices[0].delta
                    # Reasoning tokens (nemotron thinking mode) are not part of the answer; stream them as a separate event
                    reasoning = getattr(delta, "reasoning_content", None)
                    if reasoning:
                        yield f"data: {json.dumps({'type': 'reasoning', 'token': reasoning})}\n\n"
                    delta_content = delta.content
                    if delta_content:
                        # Send text tokens
                        yield f"data: {json.dumps({'type': 'token', 'token': delta_content})}\n\n"

            yield f"data: {json.dumps({'type': 'done'})}\n\n"

        except Exception as e:
            logger.error(f"Error calling LLM provider: {e}", exc_info=True)
            yield f"data: {json.dumps({'type': 'error', 'error': friendly_llm_error(e, llm_model)})}\n\n"

    return StreamingResponse(sse_event_stream(), media_type="text/event-stream")


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PYTHON_PORT", "8000"))
    logger.info(f"Starting engine uvicorn server on port {port}")
    reload = os.getenv("ENGINE_RELOAD", "false").lower() == "true"
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=reload)
