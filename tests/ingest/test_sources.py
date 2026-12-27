import pytest

from gatekube.ingest.sources import in_scope, load_sources


@pytest.mark.parametrize(
    "path",
    [
        "content/en/docs/concepts/x.md",
        "content/en/docs/tasks/a/_index.md",
        "content/en/docs/setup/b.md",
    ],
)
def test_in_scope_true(path):
    assert in_scope(path)


@pytest.mark.parametrize(
    "path",
    [
        "content/zh-cn/docs/concepts/x.md",
        "content/en/docs/reference/x.md",
        "content/en/docs/concepts/img.svg",
        "content/en/blog/x.md",
        "content/en/docs/concepts.md",
    ],
)
def test_in_scope_false(path):
    assert not in_scope(path)


def test_load_real_sources():
    src = load_sources("config/sources.yaml")
    assert list(src) == ["v1.38", "v1.37", "v1.36"]
    assert src["v1.38"].branch == "main"


def _write(tmp_path, body):
    p = tmp_path / "s.yaml"
    p.write_text(body)
    return p


def test_rejects_short_commit(tmp_path):
    p = _write(tmp_path, "repo: x\nsources:\n  - {version: v1.38, branch: main, commit: abc}\n")
    with pytest.raises(ValueError, match="40"):
        load_sources(p)


def test_rejects_duplicate_version(tmp_path):
    c = "a" * 40
    p = _write(
        tmp_path,
        f"repo: x\nsources:\n  - {{version: v1.38, branch: main, commit: {c}}}\n"
        f"  - {{version: v1.38, branch: main, commit: {c}}}\n",
    )
    with pytest.raises(ValueError, match="duplicate"):
        load_sources(p)
