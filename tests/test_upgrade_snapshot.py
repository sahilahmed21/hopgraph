import io
import json
import tarfile

from proveit.upgrade import snapshot


def tar(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, text in files.items():
            b = text.encode()
            ti = tarfile.TarInfo(f"repo-abc/{name}")
            ti.size = len(b)
            tf.addfile(ti, io.BytesIO(b))
    return buf.getvalue()


def test_read_base_extracts_facts_and_skips_noise():
    t = tar({"package.json": json.dumps({"name": "root", "devDependencies": {"eslint": "^9"}, "engines": {"node": ">=20"}}),
             "package-lock.json": json.dumps({"packages": {"": {}, "node_modules/eslint": {"version": "9.1.0"}}}),
             ".nvmrc": "v22.1.0\n", "src/a.ts": "import x from '@eslint/js';\nimport './c.css';",
             "node_modules/zzz/index.js": "import q from 'should-not-be-seen';", "apps/web/package.json": json.dumps({"name": "web"}),
             "README.md": "import nothing"})
    b = snapshot.read_base(t)
    assert [m["path"] for m in b["manifests"]] == ["apps/web/package.json", "package.json"]
    assert b["locks"]["package-lock.json"]["resolved"] == {"eslint": ["9.1.0"]}
    assert b["imports"] == [("src/a.ts", "@eslint/js")] or b["imports"] == [["src/a.ts", "@eslint/js"]]
    assert b["pins"] == {"node": "22.1.0"} and b["engines_node"] == {"package.json": ">=20"}
    assert b["files_scanned"] == 1 and b["truncated"] is False


def test_snapshot_is_deterministic_and_never_reads_checks():
    class H:
        def __init__(self):
            self.urls = []

        def get_bytes(self, url, **kw):
            self.urls.append(url)
            return tar({"package.json": "{}"}) if "codeload" in url else json.dumps({"name": "x"}).encode()

    h = H()
    s1 = snapshot.snapshot(h, "o/r", "b" * 40, "h" * 40, ["package.json", "README.md"])
    s2 = snapshot.snapshot(H(), "o/r", "b" * 40, "h" * 40, ["package.json", "README.md"])
    assert json.dumps(s1, sort_keys=True) == json.dumps(s2, sort_keys=True)
    assert not any("check-runs" in u or "/status" in u or "/logs" in u or "/actions/" in u for u in h.urls)


def test_ci_peer_flag_and_npmrc_read_from_base():
    t = tar({"package.json": json.dumps({"name": "r", "scripts": {"ci": "npm ci --legacy-peer-deps"}}),
             ".npmrc": "legacy-peer-deps=true\nregistry=x\n", ".github/workflows/a.yml": "run: npm test"})
    b = snapshot.read_base(t)
    assert b["npmrc"] == {"legacy-peer-deps": "true"} and b["ci_peer_flag"] is True
    assert snapshot.read_base(tar({"package.json": "{}"}))["ci_peer_flag"] is False


def test_head_read_quotes_non_ascii_paths():
    seen = []

    class H:
        def get_bytes(self, url, **kw):
            seen.append(url)
            return b"{}"

    snapshot.read_head(H(), "o/r", "a" * 40, ["packages/\u00e9t\u00e9/package.json"])
    assert seen and seen[0].isascii() and "%C3%A9" in seen[0]
