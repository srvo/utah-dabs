# Utah DABS Catalog Explorer

> [!IMPORTANT]
> **Disclaimer:** This is an independent, unofficial community project. It is **not affiliated with, endorsed by, sponsored by, or maintained by** the Utah Department of Alcoholic Beverage Services (DABS) or the State of Utah.
>
> - **Snapshot data only:** Product lists, pricing, SPA sales, and store inventory counts are periodic snapshots of publicly posted Utah DABS files and `ProductLocatorCore` pages. Always verify live pricing and availability at [abs.utah.gov](https://abs.utah.gov/) or directly with a store before visiting.
> - **Estimates vs. verified ABV & calories:** Utah DABS spreadsheets omit per-SKU ABV/proof and nutrition facts. Items marked **`✓` Verified** use official **Iowa ABD Open Data** (exact 6-digit NABCA CSC match), grounded web labels via [keenable.ai](https://keenable.ai), or exact zero-carb straight-spirit math. Unverified values are prefixed with **`~`** and use category ABV defaults or **USDA FoodData Central (SR Legacy)** subcategory carb/sugar baselines.
> - **Third-party scores & links:** Wine Enthusiast critic scores come from [`spawn99/wine-reviews`](https://huggingface.co/datasets/spawn99/wine-reviews) (historic producer/cuvée averages across pre-2018 vintages). Web grounding adds cached third-party ratings, source URLs, and short plain-text excerpts via [keenable.ai](https://keenable.ai). All trademarks, ratings, and excerpts belong to their respective publishers.
> - **Age notice:** Alcohol purchase in Utah is **21+ only**. Please drink responsibly.

- **Live site (GitHub Pages):** https://srvo.github.io/utah-dabs/
- **Quick link — Mineral & Saline White Wines:** https://srvo.github.io/utah-dabs/?wstyle=White+%C2%B7+Mineral+%26+Saline

## Features

- **Faceted catalog search** across 10,300+ Utah DABS SKUs: Category, **Wine Style** (including `White · Mineral & Saline`, `White · Crisp & Aromatic`, `White · Rich & Oaked`, `White · Off-Dry & Sweet`, `Sparkling`, `Rosé & Blush`, `Red · Light & Earthy`, `Red · Bold & Structured`, `Dessert & Fortified`), Subcategory, Size Tier, Price Range, Distribution Status, On Sale (SPA), In-Store Only, and Reviews & Grounding (`Verified ABV Only`, `Verified Calories Only`).
- **Statewide store coverage:** Defaults to **Salt Lake Area** with instant switching across **9 balanced Utah regions** or all **52 individual Utah DABS state stores** (every store in stock is shown in the Detail Drawer).
- **Persistent preferences:** Stored locally in a browser cookie (`dabs_prefs`, with `localStorage` fallback) and shareable via URL query parameters (`home`, `wstyle`, `cat`, `store`, `critic`, `sort`, etc.).
- **Explicit Verified (`✓`) vs. Estimate (`~`) labeling:** Persistent legend bar, `~` prefixes with tooltips across Cards & Table views, and a dedicated explanation callout in every product's Detail Drawer.
- **Loud error handling:** Global runtime/rejection error banner in the UI, strict schema/physics validation on `data/catalog.json`, GitHub Actions annotations, step summaries, and non-zero exit codes on `--strict` failures.
- **Zero-dependency static frontend:** Plain `index.html`, `styles.css`, and `app.js` consuming a compact 35-column `data/catalog.json`.

## Data Sources & Update Cadence

| Source | What It Provides | Refresh / Cache |
|---|---|---|
| [Utah DABS Product List](https://abs.utah.gov/shop-products/interactive-product-list/) (`.xlsx`) | SKU (`CSC`), name, size, price, status, SPA sale flag, taxonomy | Auto-discovered daily |
| [Utah DABS `ProductLocatorCore`](https://webapps2.abc.utah.gov/ProdApps/ProductLocatorCore) | Live per-store stock across all 52 stores, warehouse qty, tasting notes | 12-hour TTL cache (`data/dabs_store_cache.json`) |
| [Iowa ABD Open Data](https://idh-be.iowa.gov/api/v1/datasets/1029/rows.csv) | Official spirit/liqueur proof/ABV via guarded exact 6-digit NABCA `CSC` match | 30-day TTL cache (`data/iowa_abd_proof.json`) |
| [USDA FoodData Central (SR Legacy)](https://fdc.nal.usda.gov/) | Subcategory carb/sugar baselines for wines, beers, cider, sake, RTDs, liqueurs | Static profile table |
| [`spawn99/wine-reviews`](https://huggingface.co/datasets/spawn99/wine-reviews) | Historic pre-2018 Wine Enthusiast critic scores & tasting notes | Cached Parquet index in Actions (`actions/cache@v4`) |
| [keenable.ai](https://keenable.ai) (keyless) | Bounded per-SKU ABV, serving-normalized calories, web ratings & review links | 30-day TTL cache (`data/keenable_cache.json`) |

## Verified (`✓`) vs. Estimate (`~`) Methodology

- **Standard Unit:** `10 ml` pure ethanol (`size_ml × ABV / 100 / 10`).
- **ABV priority:** (1) Iowa ABD exact NABCA `CSC` registration (with `0xxxxx`-only, name-token, and straight-spirit `proof >= 60` typo guards) → (2) Keenable web grounding (validated against category bounds) → (3) category-default estimate (`~`).
- **Calories priority:** (1) **Exact zero-carb straight-spirit math** (`ml × ABV/100 × 0.789 × 6.93 kcal/ml`, USDA Atwater factor) whenever ABV is verified → (2) **Serving-normalized grounded nutrition labels** (requires explicit `oz`/`100 ml`/`can` serving, bounded by ethanol floor & category ceiling) → (3) **USDA SR Legacy subcategory baseline** (`~`).

## Automated Daily Updates & Loud Failure Policy

[`.github/workflows/update-pages.yml`](.github/workflows/update-pages.yml) runs daily at `13:15 UTC` (morning Mountain Time) and on pushes to `main`:

1. Runs syntax checks (`py_compile`, `node --check`) and `pytest -v` **before** updating data.
2. Runs `scripts/update_catalog.py --strict --max-warnings 0` (emits `::warning::`/`::error::` annotations, writes a Markdown table to `$GITHUB_STEP_SUMMARY`, validates schema & physics invariants, and exits non-zero loudly if warnings occur).
3. Runs `pytest -v tests/test_site_integrity.py` on the refreshed `data/catalog.json` **before** committing or deploying.
4. Commits refreshed JSON caches and `data/catalog.json` back to `main`.
5. Publishes **only** `_site/` (`index.html`, `styles.css`, `app.js`, `data/catalog.json`, `.nojekyll`) to GitHub Pages.
6. Emits a loud `::error::` alert if any step fails, aborting deployment so broken data never ships.

Pull requests run [`.github/workflows/ci.yml`](.github/workflows/ci.yml) (syntax, `pytest -v`, and `_site/` bundle verification).

## Local Usage & CLI Options

```bash
pip install -r requirements.txt
pytest -v

# Rebuild catalog.json offline using existing caches
python scripts/update_catalog.py --out-dir . --max-live-checks 0 --max-keenable-checks 0

# Targeted refresh focusing on a specific Wine Style
python scripts/update_catalog.py --out-dir . --focus-wine-style "White · Mineral & Saline" --max-live-checks 160 --max-keenable-checks 160

# Serve locally
python -m http.server 8000
```

| Flag | Default | Purpose |
|---|---|---|
| `--out-dir` | `.` | Site root containing `data/` |
| `--max-live-checks` | `50` | Max live DABS store lookups per run (`0` to skip) |
| `--ttl-hours` | `12` | Store cache freshness TTL |
| `--max-keenable-checks` | `50` | Max Keenable grounding lookups per run (`0` to skip) |
| `--keenable-ttl-days` | `30` | Keenable grounding cache TTL |
| `--iowa-ttl-days` | `30` | Iowa ABD proof cache TTL |
| `--focus-wine-style` | `""` | Prioritize a `wine_style` in both live stock & Keenable queues |
| `--strict` | `false` | Fail with exit code `1` if warnings exceed `--max-warnings` |
| `--max-warnings` | `0` | Allowed warning count under `--strict` |

`keenable` runs **keyless** by default (1,000 req/hr per IP); optionally set `KEENABLE_API_KEY` as an environment variable or GitHub Actions secret to raise the limit.

## Repository Layout

- `index.html`, `styles.css`, `app.js` — Static GitHub Pages UI
- `scripts/update_catalog.py` — Hardened ETL, enrichment, validation & export pipeline
- `tests/` — Unit tests (`test_update_catalog.py`) and integrity/contract tests (`test_site_integrity.py`)
- `.github/workflows/` — `update-pages.yml` (daily refresh & deploy) and `ci.yml` (PR checks)
- `data/` — Tracked `catalog.json` + JSON caches (raw `.xlsx` and `.parquet` are gitignored)
- `CONTRIBUTING.md` — Contribution guidelines & guardrails
- `UtahDABS.ipynb` — Companion Colab notebook

## Contributing & License

See [`CONTRIBUTING.md`](CONTRIBUTING.md). Licensed under MIT — see [`LICENSE`](LICENSE).
