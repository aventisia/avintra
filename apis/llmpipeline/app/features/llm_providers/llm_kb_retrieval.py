# KB (Knowledge Base) retrieval utilities for augmenting LLM requests with relevant context chunks
import re
from collections import OrderedDict
from datetime import datetime, timezone
from time import monotonic

from sqlalchemy import bindparam, text

from app.core.config import settings
from app.core.database import TenantDB, get_db_session_context
from app.core.env_utils import normalize_env_type
from app.core.logger import logger
from app.features.auth.authenticated_user import User
from app.features.llm_providers.kb_context_markers import (
    KB_CONTEXT_CLOSE,
    KB_CONTEXT_OPEN,
)
from app.features.llm_providers.llm_providers_schemas import LLMMessage, LLMRequest
from app.features.litellm.core.provider_registry import normalize_provider
from app.features.vector_stores.vector_stores_factory import get_vector_store
from app.features.vector_stores.vector_stores_schemas import QueryDocRequest
from app.utils.errors import one_line, redact_secrets


class _ContextCache:
    """Small TTL + LRU cache for a retrieved context block."""

    def __init__(self) -> None:
        self._entries: "OrderedDict[tuple, tuple[float, str]]" = OrderedDict()

    def get(self, key: tuple) -> str | None:
        ttl_seconds = settings.KB_CONTEXT_CACHE_TTL_SECONDS
        if ttl_seconds <= 0 or settings.KB_CONTEXT_CACHE_MAX_ENTRIES <= 0:
            return None
        entry = self._entries.get(key)
        if entry is None:
            return None
        expires_at, context = entry
        if expires_at <= monotonic():
            self._entries.pop(key, None)
            return None
        self._entries.move_to_end(key)
        return context

    def put(self, key: tuple, context: str) -> None:
        ttl_seconds = settings.KB_CONTEXT_CACHE_TTL_SECONDS
        max_entries = settings.KB_CONTEXT_CACHE_MAX_ENTRIES
        if ttl_seconds <= 0 or max_entries <= 0:
            return
        self._entries[key] = (monotonic() + ttl_seconds, context)
        self._entries.move_to_end(key)
        while len(self._entries) > max_entries:
            self._entries.popitem(last=False)

    def clear(self) -> None:
        self._entries.clear()


_kb_context_cache = _ContextCache()


_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")


class KnowledgeBaseLookupError(Exception):
    """A selected knowledge base could not be searched."""


def _log_safe(text: object, *, redact: bool = False) -> str:
    value = str(text)
    if redact:
        value = redact_secrets(value)
    return one_line(_CONTROL_CHARS.sub(" ", value)).strip()


def _lookup_failed(
    kb_names: list[str], cause: str, env_type: str
) -> KnowledgeBaseLookupError:
    names = _log_safe(", ".join(kb_names)) or "(none)"
    cause = _log_safe(cause, redact=True)
    logger.warning(
        "[KB-RETRIEVAL] Knowledge base lookup failed kb_names=%s env=%s cause=%s",
        names,
        normalize_env_type(env_type),
        cause,
    )
    return KnowledgeBaseLookupError(f"Knowledge base lookup failed for {names}: {cause}")


def kb_lookup_failed_context() -> str:
    return (
        f"{KB_CONTEXT_OPEN}\n"
        "Knowledge base lookup failed, so the selected knowledge bases could not be "
        "checked. Tell the user you could not check the knowledge base instead of "
        "saying it has no matching information.\n"
        f"{KB_CONTEXT_CLOSE}"
    )


def clear_kb_context_cache() -> None:
    """Drop every cached context block, e.g. between tests or after KB edits."""

    _kb_context_cache.clear()


def _cache_key(query_text: str, llm_request: LLMRequest, user: User) -> tuple:
    # IMPORTANT NOTE: a KB's embedding model and files live behind its name, so a
    # change to either stays stale until the TTL expires.
    return (
        str(user.tenant_id),
        normalize_env_type(user.env_type),
        tuple(sorted(llm_request.kb_names or ())),
        llm_request.top_k or 5,
        llm_request.source_threshold if llm_request.source_threshold is not None else 0.1,
        " ".join(query_text.lower().split()),
    )


# Helper: Extract query text from LLMRequest input
def _extract_query_from_input(llm_request: LLMRequest) -> str:
    if isinstance(llm_request.input, str):
        return llm_request.input.strip()
    # List of LLMMessage — extract the last user message content
    for msg in reversed(llm_request.input):
        role = msg.role if hasattr(msg, "role") else msg.get("role", "")
        if role == "user":
            content = msg.content if hasattr(msg, "content") else msg.get("content", "")
            return (content or "").strip()
    return ""


# Helper: Inject KB context string into LLMRequest input
def inject_kb_context(llm_request: LLMRequest, context_str: str) -> None:
    if not context_str:
        return
    if isinstance(llm_request.input, str):
        llm_request.input = f"{context_str}\n\n{llm_request.input}"
    else:
        # Prepend a user message with the KB context before existing messages
        context_message = LLMMessage(role="user", content=context_str)
        llm_request.input = [context_message] + list(llm_request.input)


# Helper: Resolve a single credential reference for a KB config by NAME only.
# Returns None if no credential name is present.
def _resolve_kb_credential(kb_config: dict, name_key: str, fallback: str | None = None) -> str | None:
    credential_name = kb_config.get(name_key)
    if credential_name:
        return credential_name
    return fallback


def _providers_match(first: str | None, second: str | None) -> bool:
    if not first or not second:
        return False
    return normalize_provider(str(first)) == normalize_provider(str(second))


def _resolve_kb_embedding_credential(kb_config: dict, llm_request: LLMRequest) -> str | None:
    # IMPORTANT NOTE: a KB without its own embedding credential may reuse the
    # request credential only when both providers match; otherwise a Gemini LLM
    # key would be sent to OpenAI embeddings or trip its missing base URL.
    credential_name = kb_config.get("embedding_credential_name")
    if credential_name:
        return credential_name
    if _providers_match(llm_request.provider, kb_config.get("embedding_provider")):
        return llm_request.credential_name
    return None


def _kb_recency_key(row) -> tuple[int, datetime]:
    """Sortable (file_count, created_on) key that tolerates bad timestamps.

    A NULL ``CreatedOn`` (legacy/unfinished rows) would crash tuple ordering,
    and naive-vs-aware values would not compare either; coerce both sides to
    aware UTC so a dated row always wins and a missing one sorts oldest (#256).
    """
    created = row["created_on"]
    if created is None:
        created = datetime.min.replace(tzinfo=timezone.utc)
    elif created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    return (int(row["file_count"] or 0), created)


async def _resolve_kb_embedding_configs(
    kb_names: list[str],
    tenant_id: str,
    env_type: str = "dev",
) -> list[dict]:
    """
    Resolve per-KB retrieval configuration for selected knowledge bases.

    All selected KBs must exist, be active, and belong to the tenant in the
    request's deployment environment (``dev`` for draft/unpublished flows,
    ``prod`` for published flows). Within one environment, duplicate rows for
    the same name (e.g. an emptied duplicate) resolve to the row that owns the
    most files so retrieval keeps working.
    """
    normalized_kb_names = [kb_name.strip() for kb_name in kb_names if (kb_name or "").strip()]
    if not normalized_kb_names:
        raise ValueError("kb_names cannot be empty.")

    unique_kb_names = list(dict.fromkeys(normalized_kb_names))  # Preserve order and ensure uniqueness
    normalized_env = normalize_env_type(env_type)

    async with get_db_session_context(settings.POSTGRESQL_WORKSPACE_DB_NAME) as session:
        query_sql = text(
            """
            SELECT
                kb."Name"::text AS kb_name,
                kb."EmbeddingProvider" AS embedding_provider,
                kb."EmbeddingModel" AS embedding_model,
                kb."EmbeddingCredentialId"::text AS embedding_credential_id,
                embed_cred."Name"::text AS embedding_credential_name,
                kb."StoreCredentialId"::text AS store_credential_id,
                store_cred."Name"::text AS store_credential_name,
                kb."VectorStore" AS vector_store,
                kb."CreatedOn" AS created_on,
                (
                    SELECT COUNT(*)
                    FROM "ai_KnowledgeBaseFiles" AS files
                    WHERE files."KnowledgeBaseId" = kb."Id"
                      AND files."IsDisabled" = false
                ) AS file_count
            FROM "ai_KnowledgeBases" AS kb
            LEFT JOIN "vault_Credentials" AS embed_cred
              ON embed_cred."Id" = kb."EmbeddingCredentialId"
             AND embed_cred."TenantId" = kb."TenantId"
             AND embed_cred."IsDisabled" = false
             AND (
                 lower(embed_cred."Scope"::text) = 'tenant'
                 OR lower(embed_cred."EnvType"::text) = :env_type
             )
            LEFT JOIN "vault_Credentials" AS store_cred
              ON store_cred."Id" = kb."StoreCredentialId"
             AND store_cred."TenantId" = kb."TenantId"
             AND store_cred."IsDisabled" = false
             AND (
                 lower(store_cred."Scope"::text) = 'tenant'
                 OR lower(store_cred."EnvType"::text) = :env_type
             )
            WHERE kb."TenantId" = :tenant_id
              AND kb."IsDisabled" = false
              AND lower(kb."EnvType"::text) = :env_type
              AND kb."Name"::text IN :kb_names
            """
        ).bindparams(bindparam("kb_names", expanding=True))

        result = await session.execute(
            query_sql,
            {
                "tenant_id": str(tenant_id),
                "env_type": normalized_env,
                "kb_names": unique_kb_names,
            },
        )
        rows = result.mappings().all()

    # Retrieval filters the vector store by KB name, so same-environment
    # duplicates are collapsed deterministically: prefer the row with the most
    # files, then the newest one, instead of failing the whole lookup.
    best_by_name: dict[str, dict] = {}
    for row in rows:
        row_name = str(row["kb_name"])
        current = best_by_name.get(row_name)
        if current is None or _kb_recency_key(row) > _kb_recency_key(current):
            best_by_name[row_name] = row

    if len(rows) != len(best_by_name):
        logger.warning(
            "[KB-RETRIEVAL] Duplicate knowledge base names in env=%s resolved by file count. kb_names=%s",
            normalized_env,
            sorted(best_by_name),
        )

    missing_kb_names = [
        kb_name for kb_name in unique_kb_names if kb_name not in best_by_name
    ]
    if missing_kb_names:
        raise _lookup_failed(
            missing_kb_names,
            "missing, disabled, or not accessible for this tenant",
            normalized_env,
        )

    ordered_configs: list[dict] = []
    for kb_name in unique_kb_names:
        row = best_by_name[kb_name]
        ordered_configs.append(
            {
                "kb_name": kb_name,
                "embedding_provider": str(row["embedding_provider"]),
                "embedding_model": str(row["embedding_model"]),
                "embedding_credential_id": row["embedding_credential_id"],
                "embedding_credential_name": row["embedding_credential_name"],
                "store_credential_id": row["store_credential_id"],
                "store_credential_name": row["store_credential_name"],
                "vector_store": str(row["vector_store"]),
            }
        )

    return ordered_configs


# Main: Query pgvector knowledge base and return retrieved chunks as a context block
async def search_knowledge(query: str, llm_request: LLMRequest, user: User) -> str:
    """
    Retrieve the top-k relevant chunks for ``query`` scoped to the request's
    ``kb_names`` and return them as a formatted context block.

    Defaults: vector_store=pgvector, embedding_provider=openai,
    embedding_model=text-embedding-3-small. Raises ``KnowledgeBaseLookupError``
    when a selected knowledge base cannot be searched. Returns an empty string
    only when retrieval succeeded and matched no chunks.
    """
    query_text = (query or "").strip()
    if not query_text:
        logger.warning("[KB-RETRIEVAL] Empty query — skipping KB retrieval.")
        return ""

    cache_key = _cache_key(query_text, llm_request, user)
    cached_context = _kb_context_cache.get(cache_key)
    if cached_context is not None:
        logger.debug("[KB-RETRIEVAL] Cache hit for a repeated query.")
        return cached_context

    kb_names = llm_request.kb_names or []
    try:
        kb_configs = await _resolve_kb_embedding_configs(
            kb_names=kb_names,
            tenant_id=str(user.tenant_id),
            env_type=user.env_type,
        )

        all_chunks = []

        async with get_db_session_context(settings.POSTGRESQL_WORKSPACE_DB_NAME) as session:
            session.info["tenant_id"] = user.tenant_id
            db = TenantDB(session=session, tenant_id=user.tenant_id)

            # Iterate through each KB configuration
            for kb_config in kb_configs:
                kb_name = kb_config["kb_name"]
                store_type = kb_config.get("vector_store")

                # Guard: fail if vector store not defined
                if not store_type:
                    raise _lookup_failed(
                        [kb_name], "vector store is not configured", user.env_type
                    )

                try:
                    # Dynamically initialize the appropriate vector store backend
                    vector_store = get_vector_store(store_type, db)
                except Exception as e:
                    raise _lookup_failed(
                        [kb_name],
                        f"vector store initialization failed: {str(e) or type(e).__name__}",
                        user.env_type,
                    ) from None

                store_credential = _resolve_kb_credential(
                    kb_config, "store_credential_name", llm_request.credential_name
                )
                embedding_credential = _resolve_kb_embedding_credential(
                    kb_config, llm_request
                )

                # Build query request for this KB
                query_doc_request = QueryDocRequest(
                    vector_store=store_type,
                    embedding_provider=kb_config["embedding_provider"],
                    embedding_model=kb_config["embedding_model"],
                    query=query_text,
                    kb_names=[kb_name],
                    top_k=llm_request.top_k or 5,
                    score_threshold=(
                        llm_request.source_threshold
                        if llm_request.source_threshold is not None
                        else 0.1
                    ),
                    credential_name=store_credential,
                    embedding_credential_name=embedding_credential,
                    ref_type=llm_request.ref_type,
                    ref_id=llm_request.ref_id,
                    ref_name=llm_request.ref_name,
                    action=llm_request.action,
                )

                # Execute semantic search against vector store
                try:
                    result = await vector_store.query_document(query_doc_request, user)
                except Exception as e:
                    raise _lookup_failed(
                        [kb_name], str(e) or type(e).__name__, user.env_type
                    ) from None

                if result.error:
                    raise _lookup_failed([kb_name], result.error, user.env_type)

                # Aggregate retrieved chunks
                all_chunks.extend(result.chunks)
        # Guard: no results from any KB
        if not all_chunks:
            logger.debug("[KB-RETRIEVAL] No chunks retrieved from knowledge base.")
            return ""

         # Rank chunks globally by similarity score (descending)
        all_chunks.sort(key=lambda chunk: chunk.similarity_score, reverse=True)

        # Format retrieved chunks as a context block for the caller
        chunks_text = "\n\n".join(chunk.content for chunk in all_chunks)
        logger.debug(f"[KB-RETRIEVAL] Retrieved {len(all_chunks)} chunk(s) from knowledge base.")
        context_str = f"{KB_CONTEXT_OPEN}\n{chunks_text}\n{KB_CONTEXT_CLOSE}"
        _kb_context_cache.put(cache_key, context_str)
        return context_str

    except KnowledgeBaseLookupError:
        raise
    except Exception as exc:
        raise _lookup_failed(
            kb_names, str(exc) or type(exc).__name__, user.env_type
        ) from None


# Main: Query the knowledge base and return its context block for LLMRequest
async def retrieve_kb_context(llm_request: LLMRequest, user: User) -> str:
    """
    Queries the knowledge base using the LLM request's input as the query and
    returns the retrieved chunks as a formatted context block. Raises
    ``KnowledgeBaseLookupError`` when a selected knowledge base cannot be
    searched, and returns an empty string only when nothing matched.
    """
    query_text = _extract_query_from_input(llm_request)
    if not query_text:
        logger.warning("[KB-RETRIEVAL] Could not extract query text from LLM input — skipping KB retrieval.")
        return ""

    return await search_knowledge(query_text, llm_request, user)


# Main: Query the knowledge base and inject retrieved chunks into LLMRequest
async def retrieve_and_inject_kb_context(
    llm_request: LLMRequest, user: User, *, notify_failure: bool = True
) -> None:
    """
    Retrieves the context block for the LLM request's input and injects it into
    ``llm_request.input`` in-place. A lookup failure never blocks the LLM call:
    it injects a model-only failure note, or nothing when ``notify_failure`` is off.
    """
    try:
        context_str = await retrieve_kb_context(llm_request, user)
    except KnowledgeBaseLookupError:
        context_str = kb_lookup_failed_context() if notify_failure else ""
    if context_str:
        inject_kb_context(llm_request, context_str)
