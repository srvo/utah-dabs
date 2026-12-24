# Utah DABS Catalog Explorer

> [!IMPORTANT]
> **Disclaimer:** This is an independent, unofficial community project. It is **not affiliated with, endorsed by, sponsored by, or maintained by** the Utah Department of Alcoholic Beverage Services (DABS) or the State of Utah.
>
> - **Snapshot data only:** Product lists, pricing, SPA sales, and store inventory counts are periodic snapshots of publicly posted Utah DABS files and `ProductLocatorCore` pages. Always verify live pricing and availability at [abs.utah.gov](https://abs.utah.gov/) or directly with a store before visiting.
> - **Estimates vs. verified ABV & calories:** Utah DABS spreadsheets omit per-SKU ABV/proof and nutrition facts. Items marked verified (`✓`) use official **Iowa ABD Open Data** (exact 6-digit NABCA CSC match for spirits/liqueurs) or grounded web data via [keenable.ai](https://keenable.ai). Calories are exact for zero-carb straight spirits with verified ABV or serving-normalized grounded nutrition labels; remaining items use **USDA FoodData Central (SR Legacy)** subcategory carb/sugar profiles.
> - **Third-party scores & links:** Wine Enthusiast critic scores come from the public [`spawn99/wine-reviews`](https://huggingface.co/datasets/spawn99/wine-reviews) dataset (historic producer/cuvée averages across pre-2018 vintages). Web grounding pulls cached third-party ratings, source URLs, and short plain-text excerpts via [keenable.ai](https://keenable.ai). All trademarks, ratings, and excerpts belong to their respective publishers.
> - **Age notice:** Alcohol purchase in Utah is **21+ only**. Please drink responsibly.

Live site (GitHub Pages): **https://srvo.github.io/utah-dabs/**

## Features

- **Faceted catalog search** across 10,300+ Utah DABS SKUs (Category, Subcategory, Size Tier, Price Range, Distribution Status, On Sale / SPA, In-Store Only, Reviews & Grounding).
- **Salt Lake Area default** with instant switching across all 9 Utah regions (Salt Lake Area, Salt Lake City, Utah County, Ogden & Davis, Park City & Heber, Cache & Box Elder, Southern Utah, Eastern Utah, Tooele Valley) or any of the 52 individual Utah DABS state stores.
- **Persistent preferences** saved locally in a browser cookie (`dabs_prefs`, with `localStorage` fallback) and shareable via URL query parameters.
- **Wine Enthusiast critic matching** with strict country, color, winery-recall, truncated-prefix, and designation guards.
- **Verified ABV & nutrition:** Joins official **Iowa ABD Open Data** proof/ABV via guarded exact 6-digit NABCA CSC keys (~70% of in-store spirits), calibrates baseline calories/carbs to **USDA FoodData Central (SR Legacy)** subcategory profiles, and layers **Keenable** serving-normalized calorie/ABV grounding for beers, RTDs, liqueurs, and wines.
- **Zero-dependency static frontend** (`index.html`, `styles.css`, `app.js`) consuming a compact, schema-validated `data/catalog.json`.

## Automated Daily Updates

The GitHub Actions workflow in [`.github/workflows/update-pages.yml`](.github/workflows/update-pages.yml) runs daily at `13:15 UTC` (morning Mountain Time):

1. Restores the cached `data/we_wine_index.parquet` index (`actions/cache@v4`).
2. Runs `scripts/update_catalog.py` to auto-discover the latest `.xlsx` catalog, match Wine Enthusiast scores, refresh bounded Keenable grounding (`--max-keenable-checks 50 --keenable-ttl-days 30`), and refresh stale `ProductLocatorCore` store stock (`--max-live-checks 60 --ttl-hours 12`).
3. Commits refreshed `data/catalog.json`, `data/catalog_meta.json`, `data/dabs_store_cache.json`, `data/keenable_cache.json`, and `data/iowa_abd_proof.json` back to `main`.
4. Bundles only the published web assets (`index.html`, `styles.css`, `app.js`, `data/catalog.json`, `.nojekyll`) into `_site/` and deploys to GitHub Pages.

## Local Usage

```bash
pip install pandas openpyxl pyarrow requests beautifulsoup4 keenable
python scripts/update_catalog.py --out-dir . --max-live-checks 0 --max-keenable-checks 0
python -m http.server 8000
```

## License

MIT — see [`LICENSE`](LICENSE).
