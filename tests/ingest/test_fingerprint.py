from gatekube.ingest.fingerprint import fingerprint


def test_whitespace_insensitive():
    assert fingerprint("a  b\n") == fingerprint("a b")
    assert fingerprint("a\n\nb") == fingerprint("a b")


def test_content_sensitive():
    assert fingerprint("a b") != fingerprint("a b.")


def test_is_sha256_hex():
    h = fingerprint("x")
    assert len(h) == 64 and int(h, 16) >= 0
