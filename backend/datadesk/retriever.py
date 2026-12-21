"""Permission-aware hybrid retrieval over company documents, stored in Qdrant.

Each chunk is stored with two vectors:
- dense: LSA embedding (TF-IDF + truncated SVD), fitted locally, so no external embedding API is needed
- sparse: BM25 term weights (hashed vocabulary), so exact terms like "GSTR-3B" or "Rs 4,500" still match

Qdrant fuses both result lists with Reciprocal Rank Fusion. The role's document collections are
passed as a payload filter to BOTH prefetch queries, so restricted chunks never leave the vector
database for a user who may not read them. Nothing is filtered after the fact.
"""

from __future__ import annotations

import math
import zlib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import joblib
import numpy as np
from qdrant_client import QdrantClient, models
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

from datadesk.documents import Chunk, chunk_document, corpus_fingerprint, load_documents, tokenize

K1, B = 1.4, 0.75


@dataclass
class Passage:
    chunk_id: str
    doc_id: str
    title: str
    section: str
    collection: str
    text: str
    score: float
    lexical: float  # share of the question's terms found in the passage (0-1)


def _term_id(term: str) -> int:
    return zlib.crc32(term.encode()) & 0x7FFFFFFF


class LsaEmbedder:
    def __init__(self, dims: int = 96):
        self.dims = dims
        self.vectorizer = TfidfVectorizer(
            tokenizer=tokenize, lowercase=False, token_pattern=None, ngram_range=(1, 2), sublinear_tf=True, min_df=1
        )
        self.svd: TruncatedSVD | None = None

    def fit(self, texts: list[str]) -> LsaEmbedder:
        x = self.vectorizer.fit_transform(texts)
        n = max(2, min(self.dims, x.shape[0] - 1, x.shape[1] - 1))
        self.svd = TruncatedSVD(n_components=n, random_state=7).fit(x)
        self.dims = n
        return self

    def embed(self, texts: list[str]) -> np.ndarray:
        assert self.svd is not None, "embedder is not fitted"
        return normalize(self.svd.transform(self.vectorizer.transform(texts)))


class Bm25Encoder:
    def __init__(self):
        self.idf: dict[str, float] = {}
        self.avgdl = 1.0

    def fit(self, texts: list[str]) -> Bm25Encoder:
        toks = [tokenize(t) for t in texts]
        n = len(toks)
        df = Counter(term for t in toks for term in set(t))
        self.idf = {term: math.log(1 + (n - d + 0.5) / (d + 0.5)) for term, d in df.items()}
        self.avgdl = sum(len(t) for t in toks) / max(n, 1)
        return self

    def encode_doc(self, text: str) -> models.SparseVector:
        toks = tokenize(text)
        tf = Counter(toks)
        dl = len(toks)
        weights: dict[int, float] = {}
        for term, f in tf.items():
            w = self.idf.get(term, 0.0) * f * (K1 + 1) / (f + K1 * (1 - B + B * dl / self.avgdl))
            weights[_term_id(term)] = weights.get(_term_id(term), 0.0) + w
        return models.SparseVector(indices=list(weights), values=[float(v) for v in weights.values()])

    @staticmethod
    def encode_query(text: str) -> models.SparseVector:
        ids = sorted({_term_id(t) for t in tokenize(text)})
        return models.SparseVector(indices=ids, values=[1.0] * len(ids))


class DocumentIndex:
    def __init__(self, docs_dir: Path, qdrant_target: str, collection: str, state_dir: Path):
        self.docs_dir = docs_dir
        self.collection = collection
        self.state_file = state_dir / "embedder.joblib"
        state_dir.mkdir(parents=True, exist_ok=True)
        self.remote = qdrant_target.startswith(("http://", "https://"))
        if qdrant_target == ":memory:":
            self.client = QdrantClient(location=":memory:")
        elif qdrant_target.startswith(("http://", "https://")):
            self.client = QdrantClient(url=qdrant_target, timeout=10)
        else:
            self.client = QdrantClient(path=qdrant_target)
        self.documents = load_documents(docs_dir)
        self.chunks: list[Chunk] = [c for d in self.documents for c in chunk_document(d)]
        self.fingerprint = corpus_fingerprint(self.chunks)
        self.embedder: LsaEmbedder
        self.bm25: Bm25Encoder
        self._ensure_index()

    # ---------------------------------------------------------------- indexing
    def _index_is_current(self) -> bool:
        if not self.state_file.exists() or not self.client.collection_exists(self.collection):
            return False
        state = joblib.load(self.state_file)
        if state.get("fingerprint") != self.fingerprint:
            return False
        count = self.client.count(self.collection, exact=True).count
        if count != len(self.chunks):
            return False
        self.embedder, self.bm25 = state["embedder"], state["bm25"]
        return True

    def _ensure_index(self) -> None:
        if self._index_is_current():
            return
        texts = [c.index_text for c in self.chunks]
        self.embedder = LsaEmbedder().fit(texts)
        self.bm25 = Bm25Encoder().fit(texts)
        if self.client.collection_exists(self.collection):
            self.client.delete_collection(self.collection)
        self.client.create_collection(
            self.collection,
            vectors_config={"dense": models.VectorParams(size=self.embedder.dims, distance=models.Distance.COSINE)},
            sparse_vectors_config={"sparse": models.SparseVectorParams()},
        )
        if self.remote:
            self.client.create_payload_index(self.collection, "collection", models.PayloadSchemaType.KEYWORD)
        dense = self.embedder.embed(texts)
        points = [
            models.PointStruct(
                id=i,
                vector={"dense": dense[i].tolist(), "sparse": self.bm25.encode_doc(texts[i])},
                payload={
                    "chunk_id": c.chunk_id,
                    "doc_id": c.doc_id,
                    "title": c.title,
                    "section": c.section,
                    "collection": c.collection,
                    "text": c.text,
                },
            )
            for i, c in enumerate(self.chunks)
        ]
        self.client.upsert(self.collection, points=points, wait=True)
        joblib.dump({"fingerprint": self.fingerprint, "embedder": self.embedder, "bm25": self.bm25}, self.state_file)

    def reindex(self) -> int:
        if self.state_file.exists():
            self.state_file.unlink()
        self.documents = load_documents(self.docs_dir)
        self.chunks = [c for d in self.documents for c in chunk_document(d)]
        self.fingerprint = corpus_fingerprint(self.chunks)
        self._ensure_index()
        return len(self.chunks)

    # ---------------------------------------------------------------- search
    def search(self, question: str, collections: list[str], k: int = 5) -> list[Passage]:
        if not collections:
            return []
        acl = models.Filter(must=[models.FieldCondition(key="collection", match=models.MatchAny(any=collections))])
        dense = self.embedder.embed([question])[0].tolist()
        sparse = self.bm25.encode_query(question)
        prefetch = [models.Prefetch(query=dense, using="dense", filter=acl, limit=20)]
        if sparse.indices:
            prefetch.append(models.Prefetch(query=sparse, using="sparse", filter=acl, limit=20))
        res = self.client.query_points(
            self.collection,
            prefetch=prefetch,
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            query_filter=acl,
            limit=k,
            with_payload=True,
        )
        q_terms = set(tokenize(question))
        out = []
        for p in res.points:
            pl = p.payload or {}
            terms = set(tokenize(f"{pl.get('title', '')} {pl.get('section', '')} {pl.get('text', '')}"))
            lexical = len(q_terms & terms) / max(len(q_terms), 1)
            out.append(
                Passage(
                    pl["chunk_id"],
                    pl["doc_id"],
                    pl["title"],
                    pl["section"],
                    pl["collection"],
                    pl["text"],
                    float(p.score),
                    round(lexical, 3),
                )
            )
        return out

    def collections(self) -> list[str]:
        return sorted({d.collection for d in self.documents})
