# Contributing to Utah DABS Catalog Explorer

Thanks for contributing! Please keep pull requests focused, small, and aligned with the project's core guardrails.

## Guiding Principles

1. **Unofficial & transparent:** Keep the unofficial disclaimer visible in the UI header, footer, and `README.md`. Never imply affiliation with or endorsement by Utah DABS or the State of Utah.
2. **No secrets or API keys:** Do not commit tokens, API keys, or credentials. `keenable` runs keyless by default and reads an optional `KEENABLE_API_KEY` strictly from the environment.
3. **Statewide neutrality:** Do not hardcode personal/home store defaults or special-case any single Utah city or store. Default home stays `region:salt_lake`, and all 52 active Utah DABS stores must remain mapped across balanced regions.
4. **Honest Verified (`✓`) vs. Estimate (`~`) labeling:** Never present estimated ABV, units, calories, or $/unit as verified facts. Any new nutrition/ABV source must include documented sanity bounds and unit tests.
5. **Zero-dependency static frontend:** Keep `index.html`, `styles.css`, and `app.js` buildless and free of external JS/CSS frameworks. Escape all dynamic HTML with `escapeHtml()` and include `rel="noopener noreferrer"` on external `target="_blank"` links.
6. **Fail loudly:** Prefer explicit assertions, `::error::` annotations in Actions, non-zero exit codes under `--strict`, and visible UI error alerts over silent fallbacks or swallowed exceptions.

## Local Setup

```bash
pip install -r requirements.txt
pytest -v
```

To rebuild `data/catalog.json` offline without hitting external APIs:

```bash
python scripts/update_catalog.py --out-dir . --max-live-checks 0 --max-keenable-checks 0
python -m http.server 8000
```

## Data & Pipeline Guardrails

When modifying [`scripts/update_catalog.py`](scripts/update_catalog.py):

- **Iowa ABD exact-CSC join:** Only join `0xxxxx` NABCA codes (never `9xxxxx` state-local codes), verify normalized product name token overlap, and enforce the straight-spirit `proof >= 60` typo guard (including `GIFT SETS - SPIRITS`).
- **Wine Enthusiast matching:** Preserve country, color (`Sparkling` vs `Sparkling Rosé`), winery-recall, truncated-prefix, and distinctive designation guards.
- **Wine Style classifier:** Keep jug/sweet wines and oaked New-World Chardonnays out of `White · Mineral & Saline`.
- **Calorie physics:** Every row must satisfy `cal_per_unit >= 50.0` (ethanol floor), and Keenable calories must include an explicit serving size (`oz`, `100 ml`, or `can`).
- **Deploy isolation:** Only `index.html`, `styles.css`, `app.js`, `data/catalog.json`, and `.nojekyll` are copied into `_site/` for GitHub Pages. Do not commit `data/utah_products.xlsx` or `data/we_wine_index.parquet`.

## Pull Request Checklist

- [ ] `python -m py_compile scripts/update_catalog.py` passes
- [ ] `node --check app.js` passes
- [ ] `pytest -v` passes with 0 failures and 0 skipped tests
- [ ] Any new DOM IDs in `app.js` exist in `index.html`
- [ ] No hardcoded API keys, tokens, or single-store special-casing
- [ ] Documentation (`README.md` / `CONTRIBUTING.md`) updated if behavior, flags, or data schema changed
