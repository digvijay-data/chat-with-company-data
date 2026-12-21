"""Load company documents (Markdown with front matter) and split them into retrievable chunks."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

# fmt: off
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can", "could", "did", "do", "does", "doing",
    "for", "from", "had", "has", "have", "how", "i", "if", "in", "into", "is", "it", "its", "me", "my", "of", "on",
    "or", "our", "over", "please", "shall", "should", "so", "than", "that", "the", "their", "them", "then",
    "there", "these", "they", "this", "to", "too", "up", "us", "was", "we", "were", "what", "when", "where",
    "which", "while", "who", "whom", "why", "will", "with", "would", "you", "your", "yours", "about", "any", "all",
    "also", "much", "many", "get", "tell", "show", "give", "list",
}
# fmt: on
_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def stem(word: str) -> str:
    """A tiny suffix stripper: enough to match approve/approves/approved and policy/policies."""
    if len(word) <= 4 or word.isdigit():
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("es") and word[-3] in "sxz" or word.endswith(("ches", "shes")):
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    for suffix in ("ing", "ed", "e"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            if suffix != "e" and len(word) > 3 and word[-1] == word[-2] and word[-1] not in "lsz":
                word = word[:-1]  # dropped -> drop, planning -> plan
            return word
    return word


def tokenize(text: str) -> list[str]:
    return [stem(w) for w in _WORD.findall(text.lower()) if w not in STOPWORDS]


@dataclass(frozen=True)
class Document:
    doc_id: str
    title: str
    collection: str
    owner: str
    updated: str
    body: str


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    collection: str
    section: str
    text: str

    @property
    def index_text(self) -> str:
        return f"{self.title}. {self.section}. {self.text}"


def load_documents(folder: Path) -> list[Document]:
    docs = []
    for path in sorted(folder.glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        meta, body = {}, raw
        if raw.startswith("---"):
            _, fm, body = raw.split("---", 2)
            meta = yaml.safe_load(fm) or {}
        docs.append(
            Document(
                doc_id=path.stem,
                title=str(meta.get("title", path.stem)),
                collection=str(meta.get("collection", "general")),
                owner=str(meta.get("owner", "")),
                updated=str(meta.get("updated", "")),
                body=body.strip(),
            )
        )
    return docs


def chunk_document(doc: Document, max_words: int = 140) -> list[Chunk]:
    """Split on headings, then pack paragraphs into chunks of about max_words words."""
    chunks: list[Chunk] = []
    section = doc.title
    buf: list[str] = []

    def flush():
        text = "\n".join(buf).strip()
        if text:
            chunks.append(Chunk(f"{doc.doc_id}#{len(chunks)}", doc.doc_id, doc.title, doc.collection, section, text))
        buf.clear()

    for block in re.split(r"\n\s*\n", doc.body):
        block = block.strip()
        if not block:
            continue
        if block.startswith("#"):
            first, _, rest = block.partition("\n")
            flush()
            section = first.lstrip("#").strip()
            block = rest.strip()
            if not block:
                continue
        if sum(len(b.split()) for b in buf) + len(block.split()) > max_words:
            flush()
        buf.append(block)
    flush()
    return chunks


def corpus_fingerprint(chunks: list[Chunk]) -> str:
    h = hashlib.sha256()
    for c in chunks:
        h.update(f"{c.chunk_id}|{c.collection}|{c.text}".encode())
    return h.hexdigest()[:16]
