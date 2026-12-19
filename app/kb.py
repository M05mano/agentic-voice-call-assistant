from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class KBChunk:
    source: str
    text: str


def _tokenize(text: str) -> set[str]:
    stopwords = {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "what",
        "when",
        "where",
        "which",
        "who",
        "how",
        "can",
        "you",
        "your",
        "our",
        "are",
        "is",
        "was",
        "were",
        "from",
        "into",
        "onto",
        "about",
        "just",
        "please",
        "today",
        "now",
        "have",
        "has",
        "had",
        "would",
        "could",
        "should",
    }
    cleaned = "".join(ch.lower() if ch.isalnum() else " " for ch in text)
    return {tok for tok in cleaned.split() if len(tok) > 2 and tok not in stopwords}


class KnowledgeBase:
    def __init__(self, base_dir: str) -> None:
        self.base_path = Path(base_dir)
        self.chunks = self._load_chunks()

    def _load_chunks(self) -> list[KBChunk]:
        if not self.base_path.exists():
            self.base_path.mkdir(parents=True, exist_ok=True)
            return []

        chunks: list[KBChunk] = []
        for file_path in self.base_path.rglob("*"):
            if file_path.suffix.lower() not in {".md", ".txt"}:
                continue
            content = file_path.read_text(encoding="utf-8", errors="ignore")
            for paragraph in content.split("\n\n"):
                paragraph = paragraph.strip()
                if paragraph:
                    chunks.append(KBChunk(source=file_path.name, text=paragraph))
        return chunks

    def retrieve(self, query: str, k: int = 4) -> list[KBChunk]:
        if not self.chunks:
            return []
        q_tokens = _tokenize(query)
        scored: list[tuple[int, KBChunk]] = []
        for chunk in self.chunks:
            overlap = len(q_tokens.intersection(_tokenize(chunk.text)))
            if overlap >= 2:
                scored.append((overlap, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [chunk for _, chunk in scored[:k]]

    @staticmethod
    def format_context(chunks: list[KBChunk]) -> str:
        if not chunks:
            return "(no matching knowledge found)"
        return "\n".join(f"[{chunk.source}] {chunk.text}" for chunk in chunks)
