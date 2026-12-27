from gatekube.ingest.corpus import page_filter, select_versions


def test_no_globs_keeps_everything():
    assert page_filter(()) is None


def test_globs_match_page_paths():
    keep = page_filter(("concepts/policy/*", "concepts/workloads/pods/_index.md"))
    assert keep("concepts/policy/resource-quotas.md")
    assert keep("concepts/workloads/pods/_index.md")
    assert not keep("concepts/workloads/pods/probes.md")
    assert not keep("tasks/x.md")


def test_select_versions():
    allv = ["v1.38", "v1.37", "v1.36"]
    assert select_versions(allv, ()) == allv
    assert select_versions(allv, ("v1.38",)) == ["v1.38"]
    import pytest

    with pytest.raises(ValueError):
        select_versions(allv, ("v9.9",))
