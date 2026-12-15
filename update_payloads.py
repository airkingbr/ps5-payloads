#!/usr/bin/env python3
"""Atualiza payloads.json com o release mais recente de cada projeto em sources.json."""
import hashlib
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
SOURCES = os.path.join(ROOT, "sources.json")
OUTPUT = os.path.join(ROOT, "payloads.json")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
UA = "ps5-payloads-updater"


def api_base(host):
    if host == "github.com":
        return "https://api.github.com"
    return f"https://{host}/api/v1"  # Gitea/Forgejo


def api(url):
    req = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "User-Agent": UA,
    })
    # O token do GitHub so vai para a API do GitHub.
    if TOKEN and url.startswith("https://api.github.com/"):
        req.add_header("Authorization", f"Bearer {TOKEN}")
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def download(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def pick_release(host, repo, include_pre):
    base = f"{api_base(host)}/repos/{repo}/releases"
    if not include_pre:
        return api(f"{base}/latest")
    for rel in api(f"{base}?per_page=20&limit=20"):
        if not rel.get("draft"):
            return rel
    raise RuntimeError("nenhum release encontrado")


def build_entry(src, include_pre, old):
    host = src.get("host", "github.com")
    rel = pick_release(host, src["repo"], src.get("include_prereleases", include_pre))
    tag = rel["tag_name"]
    pattern = re.compile(src["asset"])
    asset = next((a for a in rel.get("assets", []) if pattern.search(a["name"])), None)
    if asset is None:
        raise RuntimeError(f"nenhum asset casa com {src['asset']!r} no release {tag}")

    # Mesma versão e mesmo arquivo: mantém a entrada (preserva last_update/checksum).
    if old and old.get("version") == tag and old.get("url") == asset["browser_download_url"]:
        entry = dict(old)
        for key in ("name", "description", "category"):
            entry[key] = src.get(key, entry.get(key))
        return entry

    data = download(asset["browser_download_url"])
    ext = os.path.splitext(asset["name"])[1] or ".elf"
    entry = {
        "id": src["id"],
        "name": src.get("name", src["id"]),
        "filename": f"{src['id']}_{tag}{ext}",
        "url": asset["browser_download_url"],
        "source": f"https://{host}/{src['repo']}/releases",
        "source_direct": asset["browser_download_url"],
        "description": src.get("description", ""),
        "last_update": (rel.get("published_at") or rel.get("created_at") or "")[:10],
        "version": tag,
        "category": src.get("category", "Other"),
        "checksum": hashlib.sha256(data).hexdigest(),
    }
    print(f"{src['id']}: {old.get('version') if old else '(novo)'} -> {tag}")
    return entry


def main():
    with open(SOURCES, encoding="utf-8") as f:
        cfg = json.load(f)

    old_doc = {}
    if os.path.exists(OUTPUT):
        with open(OUTPUT, encoding="utf-8") as f:
            old_doc = json.load(f)
    old_by_id = {p["id"]: p for p in old_doc.get("payloads", [])}

    include_pre = cfg.get("include_prereleases", False)
    payloads, failed = [], 0
    for src in cfg["sources"]:
        old = old_by_id.get(src["id"])
        try:
            payloads.append(build_entry(src, include_pre, old))
        except Exception as e:  # mantém a entrada antiga se algo falhar
            failed += 1
            print(f"::warning::{src['id']}: {e}")
            if old:
                payloads.append(old)

    doc = {"name": cfg.get("name", "Payloads"), "payloads": payloads}
    new_text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    old_text = open(OUTPUT, encoding="utf-8").read() if os.path.exists(OUTPUT) else ""
    if new_text != old_text:
        with open(OUTPUT, "w", encoding="utf-8") as f:
            f.write(new_text)
        print("payloads.json atualizado")
    else:
        print("Nenhuma mudança")
    return 1 if failed and not payloads else 0


if __name__ == "__main__":
    sys.exit(main())
