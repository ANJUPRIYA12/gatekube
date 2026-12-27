from gatekube.ingest.chunk import page_url
from gatekube.types import Section


def sec(version, page="concepts/p.md", anchor="a", text="hello world", part=0, title="P"):
    return Section(
        version=version,
        page_path=page,
        page_title=title,
        heading_path=(title, anchor),
        anchor=anchor,
        part=part,
        text=text,
        url=page_url(version, page, anchor),
    )
