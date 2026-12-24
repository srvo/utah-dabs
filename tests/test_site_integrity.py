import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import update_catalog as uc  # noqa: E402


def test_python_and_js_syntax():
    res_py = subprocess.run(
        [sys.executable, "-m", "py_compile", str(ROOT / "scripts" / "update_catalog.py")],
        capture_output=True,
        text=True,
    )
    assert res_py.returncode == 0, res_py.stderr

    res_js = subprocess.run(
        ["node", "--check", str(ROOT / "app.js")],
        capture_output=True,
        text=True,
    )
    assert res_js.returncode == 0, res_js.stderr


def test_dom_id_parity():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    js = (ROOT / "app.js").read_text(encoding="utf-8")
    html_ids = set(re.findall(r'id="([^"]+)"', html))
    js_ids = set(re.findall(r'getElementById\("([^"]+)"\)', js))
    dynamic_ids = {"swapPriceBtn", "copySkuBtn", "retryLoadBtn"}
    missing = sorted(js_ids - html_ids - dynamic_ids)
    assert not missing, f"app.js references missing DOM IDs: {missing}"


def test_disclaimers_estimate_callouts_and_safe_links():
    html = (ROOT / "index.html").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "disclaimer-bar" in html
    assert "Unofficial community explorer" in html
    assert "estimate-legend" in html
    assert 'role="alert"' in html
    assert "not affiliated with, endorsed by" in readme.lower()
    # Every target="_blank" anchor in index.html must include rel="noopener noreferrer"
    for tag in re.findall(r"<a\b[^>]*target=\"_blank\"[^>]*>", html):
        assert 'rel="noopener noreferrer"' in tag, f"Unsafe external link: {tag}"


def test_no_provo_special_casing():
    forbidden_files = [
        ROOT / "index.html",
        ROOT / "styles.css",
        ROOT / "README.md",
        ROOT / "CONTRIBUTING.md",
        ROOT / ".github" / "workflows" / "update-pages.yml",
    ]
    for path in forbidden_files:
        text = path.read_text(encoding="utf-8").lower()
        assert "provo" not in text and "0005" not in text, f"Unexpected Provo reference in {path.name}"

    for path in (ROOT / "app.js", ROOT / "scripts" / "update_catalog.py"):
        hits = [
            line.strip()
            for line in path.read_text(encoding="utf-8").splitlines()
            if re.search(r"provo|0005", line, re.I)
        ]
        assert len(hits) == 1 and '"pleasant grove", "provo", "saratoga springs"' in hits[0], (
            f"Unexpected Provo special-casing in {path.name}: {hits}"
        )


def test_no_hardcoded_secrets():
    patterns = [
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
        re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b"),
        re.compile(r"\bsk-[A-Za-z0-9]{20,}\b"),
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
        re.compile(r'(?:api_key|api_secret|access_token|secret_key|password)\s*=\s*["\'][^"\']{6,}["\']', re.I),
    ]
    scan_paths = [
        ROOT / "index.html",
        ROOT / "styles.css",
        ROOT / "app.js",
        ROOT / "scripts" / "update_catalog.py",
        ROOT / ".github" / "workflows" / "update-pages.yml",
        ROOT / ".github" / "workflows" / "ci.yml",
    ]
    for path in scan_paths:
        text = path.read_text(encoding="utf-8")
        for pat in patterns:
            assert not pat.search(text), f"Potential secret found in {path.name}"


def test_catalog_json_contract():
    cat_path = ROOT / "data" / "catalog.json"
    assert cat_path.exists(), "data/catalog.json is missing"
    payload = json.loads(cat_path.read_text(encoding="utf-8"))

    # Uses the updater's own loud invariant validator
    uc.validate_catalog_payload(payload)

    meta = payload["meta"]
    cols = payload["columns"]
    rows = payload["rows"]
    ci = {c: i for i, c in enumerate(cols)}
    by_sku = {r[ci["sku"]]: r for r in rows}

    assert meta["warnings"] == [], f"Unexpected warnings in catalog.json: {meta['warnings']}"
    assert "provo_in_stock" not in meta
    assert all(r["id"] != "region:provo" for r in meta["regions"])

    # 100% store-to-region coverage
    stores = meta["stores"]
    assert meta["total_stores"] == len(stores) >= 50
    covered_cities = {c for r in meta["regions"] for c in r["cities"]}
    unmatched = [s for s in stores if s["city"].strip().lower() not in covered_cities]
    assert not unmatched, f"Stores missing region mapping: {unmatched}"

    # Audited regression guards
    if "004046" in by_sku:
        r = by_sku["004046"]
        assert r[ci["abv"]] == 61.5 and r[ci["abv_verified"]] and r[ci["cal_verified"]]
    if "028465" in by_sku:
        assert not by_sku["028465"][ci["abv_verified"]]
    if "003461" in by_sku:
        assert not by_sku["003461"][ci["abv_verified"]]
    if "024960" in by_sku:
        assert not by_sku["024960"][ci["abv_verified"]]

    # Mineral white style contract & grounding coverage
    in_store = {"Regular", "Limited", "Seasonal/LTO"}
    mineral = [r for r in rows if r[ci["status"]] in in_store and r[ci["wine_style"]] == "White · Mineral & Saline"]
    assert len(mineral) >= 100, f"Expected >=100 mineral white wines, got {len(mineral)}"
    checked_mineral = sum(1 for r in mineral if r[ci["availability"]] != "Not Checked")
    assert checked_mineral >= int(len(mineral) * 0.9), (
        f"Expected >=90% live stock coverage on mineral whites, got {checked_mineral}/{len(mineral)}"
    )
    assert meta["mineral_white_skus"] == len(mineral)
