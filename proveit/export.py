"""Static export of the demo for GitHub Pages: the page, plus real recorded answers to the sample questions.

Reads a running `proveit serve` over HTTP (so the answers, passages and HydraDB evidence chain are exactly what the live
demo returns, from the same cache) and writes:
  <out>/index.html, <out>/static/*   the page (same files the server serves)
  <out>/config.json                  {exported_at, git_sha, live_api, meta, examples, answers: {question: /api/ask response},
                                      screens: {lowercased name: /api/screen response}}
The page reads config.json: with it, sample questions replay the recorded answers and typed questions go to `live_api`
only while that server answers. Nothing secret is written: responses carry answers, passages and costs only.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

WEB = Path(__file__).parent / "web"


def _get(url: str, body: dict | None = None, timeout: float = 90) -> dict:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers={"content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True,
                              cwd=Path(__file__).parent).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def export_static(src: str, out: Path, live_api: str | None) -> dict:
    src = src.rstrip("/")
    meta, examples = _get(src + "/api/meta"), _get(src + "/api/examples")
    answers, failed = {}, []
    for x in examples:
        try:
            r = _get(src + "/api/ask", {"question": x["question"]})
        except OSError as e:  # urllib errors are OSError; one bad question must not lose the rest
            failed.append(f"{x['id']}: {e}")
            continue
        answers[x["question"].strip()] = r
    screens = {}
    for name in meta.get("screen_examples", []):  # the example people on the screening panel, recorded the same way
        try:
            screens[name.strip().lower()] = _get(src + "/api/screen", {"name": name})
        except OSError as e:
            failed.append(f"screen {name}: {e}")
    if failed and not answers:
        raise SystemExit("no answers recorded: " + "; ".join(failed))
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(WEB, out / "static")
    shutil.move(str(out / "static" / "index.html"), out / "index.html")
    (out / ".nojekyll").write_text("", encoding="utf-8")  # GitHub Pages: serve files as they are
    cfg = {"exported_at": time.strftime("%Y-%m-%d %H:%M %Z"), "git_sha": git_sha(),
           "live_api": live_api.rstrip("/") if live_api else None, "meta": meta, "examples": examples, "answers": answers, "screens": screens}
    (out / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"out": str(out), "answers": len(answers), "failed": failed, "git_sha": cfg["git_sha"],
            "screens": len(screens), "chains": sum(bool((a.get("graph") or {}).get("chain", {}).get("paths")) for a in answers.values())}
