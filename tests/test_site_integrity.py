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
    assert 'role="dialog"' in html
    assert 'aria-modal="true"' in html
    assert 'rel="icon"' in html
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

    nb_path = ROOT / "UtahDABS.ipynb"
    if nb_path.exists():
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        for idx, cell in enumerate(nb.get("cells", [])):
            src = "".join(cell.get("source", []))
            for line in src.splitlines():
                if re.search(r"provo|0005", line, re.I):
                    assert '"pleasant grove", "provo", "saratoga springs"' in line, (
                        f"Unexpected Provo special-casing in UtahDABS.ipynb cell {idx}: {line}"
                    )
            out_txt = json.dumps(cell.get("outputs", []))
            assert not re.search(r"provo|0005", out_txt, re.I), (
                f"Stale Provo reference in UtahDABS.ipynb cell {idx} outputs"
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


def test_compact_store_details_and_no_junk_ratings():
    cat_path = ROOT / "data" / "catalog.json"
    size_mb = cat_path.stat().st_size / (1024 * 1024)
    assert size_mb < 4.5, f"catalog.json unexpectedly large ({size_mb:.2f} MB); ensure store_details uses compact qty_by_store"

    payload = json.loads(cat_path.read_text(encoding="utf-8"))
    for sku, det in payload["store_details"].items():
        assert "qty_by_store" in det and isinstance(det["qty_by_store"], dict), f"Missing compact qty_by_store for {sku}"
        assert "stores" not in det, f"Legacy verbose stores array still exported for {sku}"

    ci = {c: i for i, c in enumerate(payload["columns"])}
    junk_sources = {"Knowyourliquor", "Reddit", "Sainsburys", "Samsclub", "Harristeeter", "Empirewine", "Millesima-usa"}
    bad = [
        (r[ci["sku"]], r[ci["web_source"]], r[ci["web_rating"]])
        for r in payload["rows"]
        if r[ci["web_rating"]] and r[ci["web_source"]] in junk_sources
    ]
    assert not bad, f"Junk/retail web ratings found in catalog.json: {bad[:10]}"


def test_frontend_js_behavior_in_node():
    # Load app.js in a minimal Node VM sandbox and verify core hydration, filtering, cookie sanitization, and loud 0-row error
    node_script = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const code = fs.readFileSync(process.argv[1], 'utf8');

function makeEl() {
  return {
    textContent: '', innerHTML: '', value: '', checked: false, hidden: false,
    className: '', title: '', dataset: {},
    classList: { add(){}, remove(){}, toggle(){}, contains(){ return false; } },
    addEventListener(){}, setAttribute(){}, querySelector(){ return null; },
    querySelectorAll(){ return []; }, appendChild(){}, focus(){}, remove(){},
  };
}

const elMap = {};
const doc = {
  cookie: 'dabs_prefs=' + encodeURIComponent(JSON.stringify({ home: 'region:provo', wineStyles: ['White · Mineral & Saline'] })),
  activeElement: { tagName: 'BODY' },
  getElementById(id) { return (elMap[id] = elMap[id] || makeEl()); },
  querySelectorAll() { return []; },
  createElement() { return makeEl(); },
  addEventListener() {},
};

const catalog = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
const ctx = {
  console, setTimeout: () => 0, clearTimeout: () => {},
  requestAnimationFrame: (cb) => cb(),
  URLSearchParams, CSS: { escape: (s) => s },
  location: { search: '', pathname: '/', href: 'http://localhost/' },
  history: { replaceState() {} },
  localStorage: { getItem(){ return null; }, setItem(){}, removeItem(){} },
  navigator: { clipboard: { writeText: async () => {} } },
  window: { addEventListener(){}, scrollTo(){} },
  document: doc,
  AbortController,
  fetch: async () => ({ ok: true, json: async () => catalog }),
};

vm.createContext(ctx);
vm.runInContext(code, ctx);

setImmediate(() => {
  try {
    // 1. Stale region:provo cookie must sanitize back to Salt Lake Area default
    assert.ok(elMap.brandKicker.textContent.includes('Salt Lake Area'), 'Expected Salt Lake Area default, got: ' + elMap.brandKicker.textContent);
    // 2. Compact qty_by_store hydration must produce real matching products in Salt Lake Area
    assert.ok(Number(elMap.kpiTotal.textContent.replace(/,/g, '')) >= 100, 'Expected >=100 mineral whites matched');
    assert.ok(Number(elMap.kpiLocal.textContent.replace(/,/g, '')) >= 80, 'Expected >=80 mineral whites in stock in Salt Lake Area');
    // 3. No fatal error banner shown on valid load
    assert.strictEqual(elMap.dataWarningBanner.hidden, true, 'Unexpected warning banner: ' + elMap.dataWarningBanner.innerHTML);
    console.log('NODE_BEHAVIOR_OK', elMap.kpiTotal.textContent, elMap.kpiLocal.textContent);
  } catch (err) {
    console.error(err);
    process.exit(1);
  }
});
"""
    res = subprocess.run(
        ["node", "-e", node_script, str(ROOT / "app.js"), str(ROOT / "data" / "catalog.json")],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"Node behavior test failed:\n{res.stdout}\n{res.stderr}"
    assert "NODE_BEHAVIOR_OK" in res.stdout
