"""In-memory stand-ins for the Store and page sources used by the update consumer."""

from contextlib import contextmanager
from datetime import datetime

from gatekube.db.store import SyncStats
from gatekube.ingest.fingerprint import fingerprint
from gatekube.updates.messages import git_blob_sha


class FakeStore:
    def __init__(self):
        self.texts = {}  # hash -> text
        self.embeddings = {}  # hash -> vec
        self.refs = {}  # (version, page, anchor, part) -> hash
        self.processed = {}  # message_id -> row
        self.page_states = {}  # (version, page) -> (to_commit, polled_at)
        self.heads = {}

    @contextmanager
    def transaction(self):
        snap = (dict(self.texts), dict(self.refs), dict(self.processed), dict(self.page_states))
        try:
            yield
        except BaseException:
            self.texts, self.refs, self.processed, self.page_states = snap
            raise

    def lock_page(self, version, page_path):
        pass

    def is_processed(self, mid):
        return mid in self.processed

    def mark_processed(self, mid, version, page_path, content_hash, outcome):
        self.processed.setdefault(mid, (version, page_path, content_hash, outcome))

    def page_state(self, version, page_path):
        st = self.page_states.get((version, page_path))
        return st[1] if st else None

    def set_page_state(self, version, page_path, to_commit, polled_at: datetime):
        self.page_states[(version, page_path)] = (to_commit, polled_at)

    def replace_page(self, version, page_path, sections):
        old = {k for k in self.refs if k[0] == version and k[1] == page_path}
        new = {}
        added_texts = 0
        for s in sections:
            h = fingerprint(s.text)
            if h not in self.texts:
                self.texts[h] = s.text
                added_texts += 1
            new[(version, page_path, s.anchor, s.part)] = h
        removed = [k for k in old if self.refs[k] != new.get(k)]
        added = [k for k in new if self.refs.get(k) != new[k]]
        for k in old:
            del self.refs[k]
        self.refs.update(new)
        return SyncStats(added_texts, len(sections) - added_texts, len(added), len(removed))

    def prune_orphans(self):
        used = set(self.refs.values())
        gone = [h for h in self.texts if h not in used]
        for h in gone:
            del self.texts[h]
            self.embeddings.pop(h, None)
        return len(gone)

    def hashes_missing_embeddings(self, limit=None):
        rows = [(h, t) for h, t in sorted(self.texts.items()) if h not in self.embeddings]
        return rows[:limit] if limit else rows

    def set_embeddings(self, rows):
        self.embeddings.update(dict(rows))

    def poller_head(self, version):
        return self.heads.get(version)

    def set_poller_head(self, version, commit):
        self.heads[version] = commit

    def snapshot(self):
        return (
            dict(self.texts),
            set(self.embeddings),
            dict(self.refs),
            dict(self.processed),
            dict(self.page_states),
        )


class FakePages:
    """page content by (version, page_path, commit); counts fetches; can fail N times."""

    def __init__(self, pages=None, fail_times=0):
        self.pages = dict(pages or {})
        self.fail_times = fail_times
        self.calls = 0

    def add(self, version, page_path, commit, text):
        self.pages[(version, page_path, commit)] = text.encode()
        return git_blob_sha(text.encode())

    def get(self, version, page_path, commit):
        self.calls += 1
        if self.fail_times > 0:
            self.fail_times -= 1
            raise ConnectionError("simulated fetch failure")
        try:
            return self.pages[(version, page_path, commit)]
        except KeyError:
            raise FileNotFoundError(f"{page_path}@{commit}") from None
