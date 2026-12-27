"""Shared value types."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Section:
    version: str  # "v1.38"
    page_path: str  # relative to content/en/docs, e.g. "concepts/workloads/pods/_index.md"
    page_title: str
    heading_path: tuple[str, ...]  # ("Pods", "Using Pods")
    anchor: str  # "" for the page intro
    part: int  # 0.. when a long section is split into windows
    text: str  # what is embedded and searched: "Title > H2 > H3\n\nbody"
    url: str  # versioned public URL incl. #anchor

    @property
    def ref(self) -> tuple[str, str]:
        return (self.page_path, self.anchor)


@dataclass(frozen=True)
class Hit:
    section: Section
    score: float
    source: str  # "keyword" | "vector" | "hybrid" | "rerank"


def hit_json(h: Hit) -> dict:
    s = h.section
    return {
        "url": s.url,
        "page_path": s.page_path,
        "page_title": s.page_title,
        "heading_path": list(s.heading_path),
        "anchor": s.anchor,
        "part": s.part,
        "text": s.text,
        "score": round(h.score, 6),
        "source": h.source,
    }
