import hashlib
import json

import pytest

from gatekube.updates.messages import InvalidMessage, PageUpdate, git_blob_sha

A = "a" * 40
B = "b" * 40
C = "c" * 40


def upd(**kw):
    base = dict(
        version="v1.38",
        page_path="concepts/workloads/pods/_index.md",
        from_commit=A,
        to_commit=B,
        action="upsert",
        content_sha=C,
        polled_at="2026-12-26T10:00:00Z",
    )
    base.update(kw)
    return PageUpdate(**base)


def test_message_id_is_sha256_of_identity_fields():
    u = upd()
    raw = f"v1.38|concepts/workloads/pods/_index.md|{B}|upsert|{C}"
    assert u.message_id == hashlib.sha256(raw.encode()).hexdigest()


def test_message_id_ignores_from_commit_and_poll_time():
    assert (
        upd().message_id == upd(from_commit="d" * 40, polled_at="2027-01-01T00:00:00Z").message_id
    )


def test_message_id_changes_with_content():
    assert upd().message_id != upd(content_sha="e" * 40).message_id


def test_key_is_version_and_page():
    assert upd().key == "v1.38:concepts/workloads/pods/_index.md"


def test_roundtrip_json():
    u = upd()
    data = json.loads(u.to_bytes())
    assert data["message_id"] == u.message_id
    assert PageUpdate.from_bytes(u.to_bytes()) == u


def test_delete_has_empty_content_sha():
    u = upd(action="delete", content_sha="")
    assert PageUpdate.from_bytes(u.to_bytes()) == u
    with pytest.raises(InvalidMessage):
        upd(action="delete", content_sha=C)


@pytest.mark.parametrize(
    "raw",
    [
        b"not json",
        b"[]",
        b"{}",
        json.dumps({"version": "v1.38"}).encode(),
    ],
)
def test_poison_bytes_raise_invalid(raw):
    with pytest.raises(InvalidMessage):
        PageUpdate.from_bytes(raw)


@pytest.mark.parametrize(
    "kw",
    [
        {"version": "1.38"},
        {"page_path": "reference/x.md"},
        {"page_path": "../etc/passwd"},
        {"page_path": "concepts/x.txt"},
        {"to_commit": "abc"},
        {"from_commit": "zz" * 20},
        {"action": "rename"},
        {"content_sha": ""},
        {"polled_at": "yesterday"},
    ],
)
def test_invalid_fields(kw):
    with pytest.raises(InvalidMessage):
        upd(**kw)


def test_tampered_message_id_rejected():
    data = json.loads(upd().to_bytes())
    data["message_id"] = "0" * 64
    with pytest.raises(InvalidMessage):
        PageUpdate.from_bytes(json.dumps(data).encode())


def test_git_blob_sha_matches_git():
    # `printf 'hello\n' | git hash-object --stdin`
    assert git_blob_sha(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"
