"""Split a Kubernetes docs page into heading sections.

Steps: drop front matter and HTML comments, render Hugo shortcodes to plain text for the
page's version, find H2/H3 headings with markdown-it (so `#` lines in code fences are not
headings), give each heading a Hugo "blackfriday" anchor, and window long sections.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import yaml
from markdown_it import MarkdownIt

from gatekube.types import Section

_MD = MarkdownIt("commonmark")
SPLIT_LEVELS = ("h2", "h3")

HEADING_SHORTCODES = {
    "prerequisites": "Before you begin",
    "whatsnext": "What's next",
    "objectives": "Objectives",
    "cleanup": "Cleaning up",
    "seealso": "See also",
    "synopsis": "Synopsis",
    "options": "Options",
}


@dataclass(frozen=True)
class VersionContext:
    version: str  # "v1.38"
    feature_gates: dict[str, list[dict]] = field(default_factory=dict)

    @property
    def minor(self) -> int:
        return int(self.version.lstrip("v").split(".")[1])

    @property
    def major(self) -> str:
        return self.version.lstrip("v").split(".")[0]


# ---------- shortcodes ----------

_SC = r"\{\{[<%]\s*"
_SC_END = r"\s*[%>]\}\}"
_ARG = re.compile(r'(\w+)\s*=\s*"([^"]*)"')
_POS = re.compile(r'"([^"]*)"|(\S+)')


def _args(raw: str) -> tuple[list[str], dict[str, str]]:
    named = dict(_ARG.findall(raw))
    rest = _ARG.sub("", raw)
    pos = [a or b for a, b in _POS.findall(rest)]
    return pos, named


def _ver(minor: int, major: str, sep: str = ".") -> str:
    return f"{major}{sep}{minor}"


def _skew(pos: list[str], ctx: VersionContext) -> str:
    # The site's "latest" is v1.38 for every branch we index (checked in hugo.toml).
    latest_minor = 38
    kind = pos[0] if pos else ""
    sep = pos[2] if len(pos) > 2 else "."
    if kind == "currentVersion":
        return _ver(ctx.minor, ctx.major)
    if kind == "currentVersionAddMinor":
        return _ver(ctx.minor + int(pos[1]), ctx.major, sep)
    if kind == "currentPatchVersion":
        # Exact patch comes from release data we do not fetch; say so instead of guessing.
        return f"{_ver(ctx.minor, ctx.major)}.x"
    if kind == "latestVersion":
        return _ver(latest_minor, ctx.major)
    if kind == "latestVersionAddMinor":
        return _ver(latest_minor + int(pos[1]), ctx.major, sep)
    if kind == "nextMinorVersion":
        return _ver(latest_minor + 1, ctx.major)
    if kind == "prevMinorVersion":
        return _ver(latest_minor - 1, ctx.major)
    if kind == "oldestMinorVersion":
        return _ver(latest_minor - 2, ctx.major)
    return ""


def _minor_of(v: str) -> int:
    return int(str(v).lstrip("v").split(".")[1])


def _feature_state(named: dict[str, str], ctx: VersionContext) -> str:
    gate = named.get("feature_gate_name")
    if not gate:
        ver = named.get("for_k8s_version", ctx.version)
        return f"FEATURE STATE: Kubernetes v{ver.lstrip('v')} [{named.get('state', '')}]"
    stages = ctx.feature_gates.get(gate, [])
    current = None
    for st in stages:
        if _minor_of(st.get("fromVersion", "1.0")) <= ctx.minor:
            current = st
    if current is None:
        return f"FEATURE STATE: feature gate {gate}"
    default = "enabled" if current.get("defaultValue") else "disabled"
    return (
        f"FEATURE STATE: Kubernetes v{str(current['fromVersion']).lstrip('v')} "
        f"[{current['stage']}] (feature gate {gate}, {default} by default)"
    )


_ADMONITIONS = {"note": "Note:", "caution": "Caution:", "warning": "Warning:", "alert": "Note:"}
_DROP_BLOCKS = ("comment", "mermaid", "figure")
_DROP_TAGS = {
    "include",
    "version-check",
    "toc",
    "thirdparty-content",
    "code_sample",
    "api-reference",
    "codenew",
    "table",
    "highlight",
    "tabs",
    "details",
    "glossary_definition",
    "figure",
}


def render_shortcodes(text: str, ctx: VersionContext) -> str:
    for name in _DROP_BLOCKS:
        text = re.sub(
            _SC + name + r"\b[^}]*" + _SC_END + r".*?" + _SC + "/" + name + _SC_END,
            "",
            text,
            flags=re.S,
        )

    def repl(m: re.Match) -> str:
        closing, name, raw = m.group(1), m.group(2), m.group(3) or ""
        if closing:
            return ""
        pos, named = _args(raw)
        if name == "glossary_tooltip":
            return named.get("text", "")
        if name in _ADMONITIONS:
            return _ADMONITIONS[name] + " "
        if name == "heading":
            return HEADING_SHORTCODES.get(pos[0] if pos else "", pos[0] if pos else "")
        if name == "skew":
            return _skew(pos, ctx)
        if name == "param":
            return ctx.version if (pos and pos[0] == "version") else ""
        if name == "feature-state":
            return _feature_state(named, ctx)
        if name == "tab":
            return named.get("name", "") + ":\n"
        if name == "code_sample":
            return f"(example file: {named.get('file', '')})"
        if name == "glossary_definition":
            return named.get("prepend", "")
        return ""

    text = re.sub(r"\{\{[<%]\s*(/?)\s*([\w-]+)(.*?)\s*[%>]\}\}", repl, text, flags=re.S)
    # Admonition marker followed by newline: join with its text ("Note: Be careful.")
    text = re.sub(r"(Note:|Caution:|Warning:) *\n+", r"\1 ", text)
    return text


# ---------- markdown helpers ----------


def anchorize(text: str) -> str:
    """Hugo autoHeadingIDType = "blackfriday" (SanitizedAnchorName)."""
    out: list[str] = []
    pending_dash = False
    for ch in text.strip():
        if ch.isalnum():
            if pending_dash and out:
                out.append("-")
            pending_dash = False
            out.append(ch.lower())
        else:
            pending_dash = True
    return "".join(out)


_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_EXPLICIT_ID = re.compile(r"\s*\{#([\w-]+)\}\s*$")


def _plain_inline(md: str) -> str:
    md = _LINK.sub(r"\1", md)
    md = re.sub(r"`([^`]*)`", r"\1", md)
    md = re.sub(r"(\*\*|__|\*|_)(\S(?:.*?\S)?)\1", r"\2", md)
    return re.sub(r"\s+", " ", md).strip()


def _split_front_matter(text: str) -> tuple[dict, str]:
    if text.startswith("---"):
        parts = text.split("\n---", 1)
        if len(parts) == 2:
            try:
                meta = yaml.safe_load(parts[0][3:]) or {}
            except yaml.YAMLError:
                meta = {}
            body = parts[1].split("\n", 1)[1] if "\n" in parts[1] else ""
            return (meta if isinstance(meta, dict) else {}), body
    return {}, text


def _clean_body(lines: list[str]) -> str:
    out, in_fence = [], False
    for line in lines:
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        out.append(line if in_fence else _LINK.sub(r"\1", line))
    body = "\n".join(out)
    return re.sub(r"\n{3,}", "\n\n", body).strip()


def _paragraphs(body: str) -> list[str]:
    """Blank-line separated blocks, never splitting inside a code fence."""
    paras, cur, in_fence = [], [], False
    for line in body.split("\n"):
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        if not line.strip() and not in_fence:
            if cur:
                paras.append("\n".join(cur))
                cur = []
            continue
        cur.append(line)
    if cur:
        paras.append("\n".join(cur))
    return paras


def _windows(body: str, max_words: int) -> list[str]:
    out, cur, n = [], [], 0
    for p in _paragraphs(body):
        w = len(p.split())
        if cur and n + w > max_words:
            out.append("\n\n".join(cur))
            cur, n = [], 0
        if w > max_words and not p.lstrip().startswith(("```", "~~~")):
            words = p.split()
            for i in range(0, len(words), max_words):
                out.append(" ".join(words[i : i + max_words]))
            continue
        cur.append(p)
        n += w
    if cur:
        out.append("\n\n".join(cur))
    return out


def page_url(version: str, page_path: str, anchor: str) -> str:
    host = (
        "https://kubernetes.io"
        if version == "v1.38"
        else f"https://v{version.lstrip('v').replace('.', '-')}.docs.kubernetes.io"
    )
    path = page_path[:-3]
    path = path[: -len("_index")] if path.endswith("_index") else path + "/"
    url = f"{host}/docs/{path}"
    return f"{url}#{anchor}" if anchor else url


def chunk_page(
    text: str, ctx: VersionContext, page_path: str, max_words: int = 350
) -> list[Section]:
    meta, body = _split_front_matter(text)
    title = _plain_inline(render_shortcodes(str(meta.get("title") or ""), ctx)) or page_path.rsplit(
        "/", 1
    )[-1].removesuffix(".md")
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    body = render_shortcodes(body, ctx)
    lines = body.split("\n")

    tokens = _MD.parse(body)
    heads = []  # (line_no, level, title, anchor)
    used: dict[str, int] = {}
    for i, tok in enumerate(tokens):
        if tok.type == "heading_open" and tok.tag in SPLIT_LEVELS and tok.map:
            raw = tokens[i + 1].content
            m = _EXPLICIT_ID.search(raw)
            if m:
                raw = raw[: m.start()]
            htitle = _plain_inline(raw)
            anchor = m.group(1) if m else anchorize(htitle)
            if not m and anchor in used:
                used[anchor] += 1
                anchor = f"{anchor}-{used[anchor]}"
            else:
                used.setdefault(anchor, 0)
            heads.append((tok.map[0], tok.map[1], int(tok.tag[1]), htitle, anchor))

    # (start, end, heading_path, anchor)
    blocks = []
    first = heads[0][0] if heads else len(lines)
    blocks.append((0, first, (title,), ""))
    stack: list[tuple[int, str]] = []
    for idx, (_start, hend, level, htitle, anchor) in enumerate(heads):
        stack = [(lv, t) for lv, t in stack if lv < level]
        stack.append((level, htitle))
        end = heads[idx + 1][0] if idx + 1 < len(heads) else len(lines)
        blocks.append((hend, end, (title, *[t for _, t in stack]), anchor))

    sections: list[Section] = []
    for start, end, hpath, anchor in blocks:
        content = _clean_body(lines[start:end])
        if not content:
            continue
        prefix = " > ".join(hpath)
        for part, win in enumerate(_windows(content, max_words)):
            sections.append(
                Section(
                    version=ctx.version,
                    page_path=page_path,
                    page_title=title,
                    heading_path=hpath,
                    anchor=anchor,
                    part=part,
                    text=f"{prefix}\n\n{win}",
                    url=page_url(ctx.version, page_path, anchor),
                )
            )
    return sections
