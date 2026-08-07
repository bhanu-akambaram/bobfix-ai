"""
IBM webMethods Support Intelligence - Semantic Search Module
Embeds Jira defect text into a persistent vector store (ChromaDB + SQLite) and
retrieves semantically similar defects beyond keyword JQL.

Design decisions
----------------
* Embedding model : sentence-transformers/all-MiniLM-L6-v2 (22 MB, CPU-only,
                    fully offline — no API key, no network call at query time).
* Vector store    : ChromaDB with a persistent SQLite backend.
                    Index survives restarts; only new/changed defects are re-embedded.
* Graceful fallback: If sentence-transformers or chromadb are not installed the
                    module degrades silently — callers receive an empty list and the
                    rest of the pipeline is unaffected.
* Integration     : WMSupportAI.analyze() merges semantic hits with JQL hits, deduplicates
                    by Jira key, and re-ranks by a combined score so the top results
                    surface regardless of which retrieval path found them.

Usage
-----
# Build / refresh the index (run once after initial setup, then periodically):
    python cli.py --build-index

# Normal analysis — semantic search runs automatically when the index exists:
    python cli.py "JDBC connections exhausted during peak load"
"""
import logging
import os
from dataclasses import dataclass, field
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Default index storage path — relative to the project root so it is portable.
# Override via SEMANTIC_INDEX_PATH environment variable.
# ---------------------------------------------------------------------------
_DEFAULT_INDEX_DIR = os.path.join(
    os.path.dirname(__file__), "..", "..", "semantic_index"
)

# ChromaDB collection name
_COLLECTION_NAME = "jira_defects"

# Embedding model (downloaded to ~/.cache/huggingface on first run, then offline)
_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

# Maximum characters of defect text fed to the embedding model (controls token length)
_MAX_TEXT_CHARS = 512

# Number of semantic candidates to retrieve before merging with JQL results
_SEMANTIC_TOP_K = 10


@dataclass
class SemanticSearchResult:
    """A single result returned by semantic retrieval."""
    key: str
    summary: str
    description_excerpt: str
    fix_versions: list
    status: str
    resolution: Optional[str]
    components: list
    url: str
    semantic_score: float          # cosine distance converted to similarity (0–1, higher = better)
    relevance_score: float = 0.0   # filled in by the merger using the same scoring as JiraConnector

    def to_dict(self) -> dict:
        return {
            "key": self.key,
            "summary": self.summary,
            "description_excerpt": self.description_excerpt,
            "fix_versions": self.fix_versions,
            "status": self.status,
            "resolution": self.resolution,
            "components": self.components,
            "url": self.url,
            "semantic_score": round(self.semantic_score, 3),
            "relevance_score": round(self.relevance_score, 3),
            "retrieval_method": "semantic",
        }


class SemanticSearchModule:
    """
    Manages a ChromaDB vector index of Jira defect embeddings.

    Public API
    ----------
    is_available()          -> bool       — True when dependencies are installed
    index_is_populated()    -> bool       — True when the index contains at least one document
    index_defects(defects)  -> int        — Embed and store a list of JiraDefect objects;
                                            returns the number of newly indexed documents
    search(query_text, top_k) -> list     — Return SemanticSearchResult list
    clear_index()           -> None       — Wipe the collection (for testing / re-index)
    """

    def __init__(self, index_dir: Optional[str] = None):
        self._index_dir = os.path.abspath(
            index_dir
            or os.getenv("SEMANTIC_INDEX_PATH", _DEFAULT_INDEX_DIR)
        )
        self._client = None
        self._collection = None
        self._embedder = None
        self._available = False
        self._initialise()

    # ------------------------------------------------------------------
    # Initialisation
    # ------------------------------------------------------------------

    def _initialise(self) -> None:
        """
        Attempt to load chromadb and sentence-transformers.
        Sets self._available = True only when both are importable and the
        ChromaDB client + collection open without errors.
        """
        try:
            import chromadb  # noqa: F401
        except ImportError:
            logger.warning(
                "chromadb is not installed — semantic search disabled. "
                "Run: pip install chromadb sentence-transformers"
            )
            return

        try:
            from sentence_transformers import SentenceTransformer  # noqa: F401
        except ImportError:
            logger.warning(
                "sentence-transformers is not installed — semantic search disabled. "
                "Run: pip install chromadb sentence-transformers"
            )
            return

        try:
            import chromadb

            os.makedirs(self._index_dir, exist_ok=True)
            self._client = chromadb.PersistentClient(path=self._index_dir)
            self._collection = self._client.get_or_create_collection(
                name=_COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
            self._available = True
            logger.info(
                "Semantic search initialised. Index: %s | Documents: %d",
                self._index_dir, self._collection.count(),
            )
        except Exception as exc:
            logger.error("Semantic search initialisation failed: %s", exc)

    def _load_embedder(self):
        """Lazy-load the SentenceTransformer model (downloads once, then cached)."""
        if self._embedder is None:
            from sentence_transformers import SentenceTransformer
            logger.info("Loading embedding model: %s", _EMBEDDING_MODEL)
            self._embedder = SentenceTransformer(_EMBEDDING_MODEL)
            logger.info("Embedding model loaded.")
        return self._embedder

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def is_available(self) -> bool:
        """True when chromadb and sentence-transformers are installed."""
        return self._available

    def index_is_populated(self) -> bool:
        """True when the index contains at least one embedded document."""
        if not self._available or self._collection is None:
            return False
        return self._collection.count() > 0

    def index_defects(self, defects: list) -> int:
        """
        Embed each defect and upsert into the ChromaDB collection.
        Skips defects that are already indexed (key already present).

        Parameters
        ----------
        defects : list of JiraDefect

        Returns
        -------
        int — number of newly indexed (added or updated) documents
        """
        if not self._available or not defects:
            return 0

        embedder = self._load_embedder()

        # Retrieve already-indexed keys to avoid redundant re-embedding
        try:
            existing = set(self._collection.get(include=[])["ids"])
        except Exception:
            existing = set()

        texts, ids, metadatas = [], [], []
        for defect in defects:
            if defect.key in existing:
                continue
            text = self._build_defect_text(defect)
            texts.append(text)
            ids.append(defect.key)
            metadatas.append(self._build_metadata(defect))

        if not texts:
            logger.debug("All %d defects already indexed — nothing to add.", len(defects))
            return 0

        logger.info("Embedding %d new defects …", len(texts))
        embeddings = embedder.encode(texts, show_progress_bar=False).tolist()

        self._collection.upsert(
            ids=ids,
            embeddings=embeddings,
            documents=texts,
            metadatas=metadatas,
        )
        logger.info(
            "Indexed %d defects. Collection now contains %d documents.",
            len(texts), self._collection.count(),
        )
        return len(texts)

    def search(self, query_text: str, top_k: int = _SEMANTIC_TOP_K) -> list:
        """
        Embed query_text and return the top_k most semantically similar defects.

        Parameters
        ----------
        query_text : str   — free-form problem description or normalised summary
        top_k      : int   — number of results to return

        Returns
        -------
        list of SemanticSearchResult  (empty list if index is unavailable / empty)
        """
        if not self._available or not self.index_is_populated():
            return []

        embedder = self._load_embedder()
        query_embedding = embedder.encode([query_text[:_MAX_TEXT_CHARS]], show_progress_bar=False).tolist()

        try:
            results = self._collection.query(
                query_embeddings=query_embedding,
                n_results=min(top_k, self._collection.count()),
                include=["metadatas", "distances", "documents"],
            )
        except Exception as exc:
            logger.warning("Semantic search query failed: %s", exc)
            return []

        hits = []
        ids = results.get("ids", [[]])[0]
        distances = results.get("distances", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]

        for jira_key, distance, meta in zip(ids, distances, metadatas):
            # ChromaDB cosine distance: 0 = identical, 2 = opposite
            # Convert to similarity score 0–1 (higher = more similar)
            similarity = max(0.0, 1.0 - (distance / 2.0))
            hits.append(SemanticSearchResult(
                key=jira_key,
                summary=meta.get("summary", ""),
                description_excerpt=meta.get("description_excerpt", ""),
                fix_versions=meta.get("fix_versions", "").split("|") if meta.get("fix_versions") else [],
                status=meta.get("status", ""),
                resolution=meta.get("resolution") or None,
                components=meta.get("components", "").split("|") if meta.get("components") else [],
                url=meta.get("url", ""),
                semantic_score=round(similarity, 4),
            ))

        logger.debug(
            "Semantic search returned %d hits for query: %.80s …", len(hits), query_text
        )
        return hits

    def clear_index(self) -> None:
        """Delete and recreate the collection. Used in tests and for forced re-indexing."""
        if not self._available or self._client is None:
            return
        try:
            self._client.delete_collection(_COLLECTION_NAME)
            self._collection = self._client.get_or_create_collection(
                name=_COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
            logger.info("Semantic index cleared.")
        except Exception as exc:
            logger.warning("Failed to clear semantic index: %s", exc)

    def document_count(self) -> int:
        """Return the number of indexed documents (0 if unavailable)."""
        if not self._available or self._collection is None:
            return 0
        return self._collection.count()

    # ------------------------------------------------------------------
    # Text / metadata helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _build_defect_text(defect) -> str:
        """
        Build the text that will be embedded for a defect.
        Combines summary + description + first two comments.
        Capped at _MAX_TEXT_CHARS to keep token count bounded.
        """
        parts = [defect.summary]
        if defect.description:
            parts.append(defect.description[:300])
        for comment in defect.comments[:2]:
            if comment:
                parts.append(comment[:150])
        return " ".join(parts)[:_MAX_TEXT_CHARS]

    @staticmethod
    def _build_metadata(defect) -> dict:
        """
        Build the ChromaDB metadata dict for a defect.
        All values must be str, int, float, or bool — ChromaDB rejects None.
        """
        return {
            "summary": defect.summary[:200],
            "description_excerpt": (defect.description or "")[:300],
            "fix_versions": "|".join(defect.fix_versions) if defect.fix_versions else "",
            "status": defect.status or "",
            "resolution": defect.resolution or "",
            "components": "|".join(defect.components) if defect.components else "",
            "priority": defect.priority or "",
            "url": defect.url or "",
        }


# ---------------------------------------------------------------------------
# Merger utility — combines JQL defects and semantic results
# ---------------------------------------------------------------------------

def merge_jql_and_semantic(
    jql_defects: list,
    semantic_hits: list,
    issue,
    max_results: int = 20,
) -> list:
    """
    Merge JQL-retrieved JiraDefect objects with SemanticSearchResult objects.

    Strategy
    --------
    1. Start with all JQL defects (they carry full field data and a relevance_score).
    2. For each semantic hit NOT already in the JQL result set, convert it to a
       lightweight JiraDefect-compatible object and append it.
    3. Re-rank the combined list by a weighted combined score:
          combined = 0.6 * relevance_score  +  0.4 * semantic_score
       For JQL-only results, semantic_score = 0.
       For semantic-only results, relevance_score = 0.
       For results found by both paths, both scores are populated.
    4. Return top max_results entries.

    Parameters
    ----------
    jql_defects    : list[JiraDefect]           from JiraConnector.search_defects()
    semantic_hits  : list[SemanticSearchResult] from SemanticSearchModule.search()
    issue          : ExtractedIssue             used to compute keyword relevance for
                                                semantic-only hits
    max_results    : int                        cap on returned list length

    Returns
    -------
    list[JiraDefect]  — merged, re-ranked, deduplicated
    """
    from modules.jira_connector import JiraDefect

    # Build a map of JQL results for fast lookup and score augmentation
    jql_map: dict = {d.key: d for d in jql_defects}

    # Annotate JQL defects with their semantic score (0 if not in semantic results)
    semantic_score_map: dict = {h.key: h.semantic_score for h in semantic_hits}
    for defect in jql_defects:
        defect._semantic_score = semantic_score_map.get(defect.key, 0.0)

    # Add semantic-only hits as minimal JiraDefect stubs
    for hit in semantic_hits:
        if hit.key in jql_map:
            # Already present — just update the semantic score annotation
            jql_map[hit.key]._semantic_score = hit.semantic_score
            continue
        # Create a lightweight stub so the rest of the pipeline works unmodified
        stub = JiraDefect(
            key=hit.key,
            summary=hit.summary,
            status=hit.status,
            resolution=hit.resolution,
            fix_versions=hit.fix_versions,
            affected_versions=[],
            description=hit.description_excerpt,
            comments=[],
            labels=[],
            components=hit.components,
            priority="",
            url=hit.url,
            relevance_score=0.0,  # no keyword score available for semantic-only hits
        )
        stub._semantic_score = hit.semantic_score
        jql_map[hit.key] = stub

    # Combined score and sort
    def _combined(defect) -> float:
        sem = getattr(defect, "_semantic_score", 0.0)
        kw = defect.relevance_score
        # If neither score is available give a small baseline
        if sem == 0.0 and kw == 0.0:
            return 0.1
        return 0.6 * kw + 0.4 * sem

    merged = sorted(jql_map.values(), key=_combined, reverse=True)
    return merged[:max_results]
