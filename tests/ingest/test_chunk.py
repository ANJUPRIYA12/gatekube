from gatekube.ingest.chunk import VersionContext, anchorize, chunk_page, page_url

CTX38 = VersionContext(
    version="v1.38",
    feature_gates={
        "Foo": [
            {"stage": "alpha", "defaultValue": False, "fromVersion": "1.30", "toVersion": "1.36"},
            {"stage": "beta", "defaultValue": True, "fromVersion": "1.37"},
        ]
    },
)
CTX36 = VersionContext(version="v1.36", feature_gates=CTX38.feature_gates)

PAGE = """---
title: Widgets
content_type: concept
---

<!-- overview -->

Widgets are {{< glossary_tooltip text="Pods" term_id="pod" >}} with hats.

## A

Body of A.

```shell
# create a pod
kubectl apply -f x.yaml
```

### B

Body of B.

## C

Body of C.
"""


def _secs(text=PAGE, ctx=CTX38, **kw):
    return chunk_page(text, ctx, "concepts/widgets.md", **kw)


def test_splits_on_h2_and_h3():
    secs = _secs()
    assert [s.anchor for s in secs] == ["", "a", "b", "c"]
    b = secs[2]
    assert b.heading_path == ("Widgets", "A", "B")
    assert b.page_title == "Widgets"


def test_empty_intro_dropped():
    secs = _secs(
        PAGE.replace("Widgets are", "")
        .replace("with hats.", "")
        .replace('{{< glossary_tooltip text="Pods" term_id="pod" >}}', "")
    )
    assert secs[0].anchor == "a"


def test_hash_lines_in_code_fence_do_not_split():
    secs = _secs()
    assert all("create a pod" not in s.heading_path for s in secs)
    a = next(s for s in secs if s.anchor == "a")
    assert "# create a pod" in a.text
    assert "kubectl apply" in a.text


def test_shortcodes_cleaned():
    page = """---
title: T
---
Use {{< glossary_tooltip text="Pods" term_id="pod" >}} now.

{{< note >}}
Be careful.
{{< /note >}}

## {{% heading "prerequisites" %}}

{{< include "task-tutorial-prereqs.md" >}} {{< version-check >}}

Kubernetes v{{< skew currentVersion >}} and v{{< skew currentVersionAddMinor -1 >}}.
See /docs/reference/generated/kubernetes-api/{{< param "version" >}}/.

{{< feature-state for_k8s_version="v1.24" state="stable" >}}

{{< feature-state feature_gate_name="Foo" >}}

{{< tabs name="t" >}}
{{% tab name="Linux" %}}
on linux
{{% /tab %}}
{{< /tabs >}}

## {{% heading "whatsnext" %}}

* next
"""
    secs = _secs(page)
    text = "\n".join(s.text for s in secs)
    assert "{{" not in text and "}}" not in text
    assert "Use Pods now." in text
    assert "Note: Be careful." in text
    assert [s.anchor for s in secs] == ["", "before-you-begin", "what-s-next"]
    assert secs[1].heading_path[-1] == "Before you begin"
    assert "Kubernetes v1.38 and v1.37." in text
    assert "kubernetes-api/v1.38/" in text
    assert "FEATURE STATE: Kubernetes v1.24 [stable]" in text
    assert "FEATURE STATE: Kubernetes v1.37 [beta]" in text
    assert "Linux:" in text and "on linux" in text
    assert "title:" not in text and "<!--" not in text


def test_feature_gate_stage_depends_on_version():
    page = '---\ntitle: T\n---\n{{< feature-state feature_gate_name="Foo" >}} hello\n'
    t36 = chunk_page(page, CTX36, "concepts/t.md")[0].text
    assert "FEATURE STATE: Kubernetes v1.30 [alpha]" in t36
    assert "Foo" in t36


def test_duplicate_headings_get_hugo_anchors():
    page = "---\ntitle: T\n---\n## Example\nx\n## Example\ny\n## Foo {#bar}\nz\n"
    secs = _secs(page)
    assert [s.anchor for s in secs] == ["example", "example-1", "bar"]
    assert secs[2].heading_path[-1] == "Foo"


def test_anchorize_blackfriday():
    assert anchorize("What's next") == "what-s-next"
    assert anchorize("Using `kubectl` to create a Deployment") == (
        "using-kubectl-to-create-a-deployment"
    )
    assert anchorize("  Before you begin  ") == "before-you-begin"


def test_heading_with_link_and_code():
    page = "---\ntitle: T\n---\n## The [kubelet](/docs/x) and `--flag`\nbody\n"
    s = _secs(page)[0]
    assert s.heading_path[-1] == "The kubelet and --flag"
    assert s.anchor == "the-kubelet-and-flag"


def test_links_reduced_to_text():
    page = "---\ntitle: T\n---\nRead [the guide](/docs/x/) please.\n"
    assert "Read the guide please." in _secs(page)[0].text


def test_long_section_windowed():
    para = " ".join(["word"] * 100)
    page = "---\ntitle: T\n---\n## Big\n\n" + "\n\n".join([para] * 9) + "\n"
    secs = _secs(page, max_words=350)
    assert [s.part for s in secs] == [0, 1, 2]
    assert all(s.anchor == "big" for s in secs)
    for s in secs:
        body = s.text.split("\n\n", 1)[1]
        assert len(body.split()) <= 350


def test_code_fence_not_split_by_windowing():
    code = "```yaml\n" + "\n\n".join(f"k{i}: v" for i in range(50)) + "\n```"
    page = "---\ntitle: T\n---\n## Big\n\n" + code + "\n"
    secs = _secs(page, max_words=20)
    assert sum(s.text.count("```") for s in secs) % 2 == 0
    assert all(s.text.count("```") % 2 == 0 for s in secs)


def test_text_has_heading_prefix():
    b = _secs()[2]
    assert b.text.startswith("Widgets > A > B\n\n")


def test_urls_per_version():
    assert page_url("v1.38", "concepts/workloads/pods/_index.md", "using-pods") == (
        "https://kubernetes.io/docs/concepts/workloads/pods/#using-pods"
    )
    assert page_url("v1.37", "tasks/run/x.md", "") == (
        "https://v1-37.docs.kubernetes.io/docs/tasks/run/x/"
    )
    s = _secs()[1]
    assert s.url == "https://kubernetes.io/docs/concepts/widgets/#a"
    assert s.version == "v1.38" and s.page_path == "concepts/widgets.md"


def test_no_frontmatter_title_falls_back_to_filename():
    secs = chunk_page("Hello there.\n", CTX38, "concepts/my-page.md")
    assert secs[0].page_title == "my-page"
