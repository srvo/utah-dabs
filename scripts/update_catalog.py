#!/usr/bin/env python3
"""Standalone hardened updater for the Utah DABS GitHub Pages catalog.

Features:
- Auto-discovers the latest official monthly Excel product list
- Retries transient HTTP failures (429 / 5xx / network) with exponential backoff
- Validates .xlsx bytes before replacing last-known-good local file
- Canonicalizes 40-char truncated DABS names into clean human-readable titles
- Joins historic Wine Enthusiast critic scores from spawn99/wine-reviews
  (strict country, color, winery-recall, truncated-prefix & designation guards)
- Atomic temp-file + os.replace writes for cache, metadata, index, and catalog.json
- Circuit breaker on repeated live DABS store lookup failures
- Defaults to Salt Lake Area (UI dynamically switches to any region or store)
"""

import argparse
import collections
import html
import io
import json
import os
import re
import sys
import tempfile
import time
import unicodedata
import zipfile
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

import pandas as pd
import requests
from bs4 import BeautifulSoup

DISCOVERY_URL = "https://abs.utah.gov/shop-products/interactive-product-list/"
FALLBACK_EXCEL_URL = "https://abs.utah.gov/wp-content/uploads/Dec2026ProductListFY27_P5.xlsx"
DABS_BASE = "https://webapps2.abc.utah.gov/ProdApps/ProductLocatorCore"
IOWA_ABD_URL = "https://idh-be.iowa.gov/api/v1/datasets/1029/rows.csv"
IOWA_ABD_TTL_DAYS = 30
ETHANOL_KCAL_PER_ML = 0.789 * 6.93
WE_SPLITS = [
    "https://huggingface.co/datasets/spawn99/wine-reviews/resolve/main/data/train-00000-of-00001.parquet",
    "https://huggingface.co/datasets/spawn99/wine-reviews/resolve/main/data/validation-00000-of-00001.parquet",
    "https://huggingface.co/datasets/spawn99/wine-reviews/resolve/main/data/test-00000-of-00001.parquet",
]
DEFAULT_HOME_REGION = "region:salt_lake"
MIN_EXPECTED_ROWS = 1000
MAX_CONSECUTIVE_ERRORS = 5
KEENABLE_EXCLUDE_DOMAINS = [
    "amazon.com", "amazon.co.jp", "amazon.co.uk", "walmart.com", "ebay.com",
    "pinterest.com", "instagram.com", "facebook.com", "tiktok.com", "youtube.com",
]
TRUSTED_REVIEW_DOMAINS = [
    ("untappd.com", "Untappd"),
    ("beeradvocate.com", "BeerAdvocate"),
    ("beerandbrewing.com", "Beer & Brewing"),
    ("distiller.com", "Distiller"),
    ("vinepair.com", "VinePair"),
    ("liquor.com", "Liquor.com"),
    ("dramface.com", "Dramface"),
    ("whiskybase.com", "Whiskybase"),
    ("whiskyfun.com", "Whiskyfun"),
    ("flaviar.com", "Flaviar"),
    ("drinkhacker.com", "Drinkhacker"),
    ("wine-searcher.com", "Wine-Searcher"),
    ("vivino.com", "Vivino"),
    ("therealreview.com", "The Real Review"),
    ("ozwinereview.com", "OzWineReview"),
    ("tastings.com", "Tastings"),
    ("rumratings.com", "RumRatings"),
    ("tequilamatchmaker.com", "Tequila Matchmaker"),
]
TRUSTED_DOMAIN_LABELS = dict(TRUSTED_REVIEW_DOMAINS)
TRUSTED_DOMAIN_RANK = {dom: i for i, (dom, _lbl) in enumerate(TRUSTED_REVIEW_DOMAINS)}
SECONDARY_DOMAIN_LABELS = {
    "thedailypour.com": "Daily Pour",
    "connosr.com": "Connosr",
    "tequila.net": "Tequila.net",
    "gin.directory": "Gin.Directory",
    "rum.directory": "Rum.Directory",
    "whiskeyraiders.com": "Whiskey Raiders",
    "vinonotebook.com": "Vino Notebook",
}
LOW_TRUST_RATING_DOMAINS = {"target.com", "totalwine.com", "drizly.com", "instacart.com", "pourreserve.com"}
RATING_ALLOWED_DOMAINS = set(TRUSTED_DOMAIN_LABELS.keys()) | {
    "thedailypour.com", "connosr.com", "whiskeyraiders.com", "vinonotebook.com",
    "wineenthusiast.com", "winespectator.com", "decanter.com", "jebdunnuck.com",
    "vinous.com", "jamessuckling.com", "robertparker.com",
}
ALLOWED_RATING_SOURCES = (
    set(TRUSTED_DOMAIN_LABELS.values())
    | {
        "Daily Pour", "Connosr", "Whiskey Raiders", "Vino Notebook",
        "Wine Enthusiast", "Wine Spectator", "Wine Advocate", "Decanter",
        "Vinous", "Jeb Dunnuck", "James Suckling", "Robert Parker",
    }
)
CATEGORY_ABV_BOUNDS = {
    "Beer": (2.0, 18.0),
    "Cider & Fruit Wine": (2.0, 20.0),
    "Premixed / FMB": (2.0, 20.0),
    "Special Order DSD": (2.0, 20.0),
    "Wine": (5.0, 22.0),
    "Sake": (5.0, 22.0),
    "Dessert & Fortified Wine": (8.0, 26.0),
    "Cream Liqueurs": (8.0, 55.0),
    "Liqueurs & Schnapps": (8.0, 55.0),
    "Spirits": (20.0, 75.0),
    "Other": (2.0, 75.0),
}
_RE_ABV_PATTERNS = [
    re.compile(r"\b(\d{1,2}(?:\.\d{1,2})?)\s*%\s*(?:ABV|alc\.?|alcohol)\b", re.IGNORECASE),
    re.compile(r"\b(?:ABV|alcohol(?:\s+by\s+volume)?|alcohol\s*%)\s*[:|\-*\n\s]{1,10}(\d{1,2}(?:\.\d{1,2})?)\s*%?", re.IGNORECASE),
    re.compile(r"\b(\d{2,3}(?:\.\d)?)\s*proof\b", re.IGNORECASE),
]
_STOP_NAME_WORDS = {
    "the", "and", "of", "de", "la", "le", "les", "with", "yr", "yrs", "year",
    "years", "old", "single", "double", "reserve", "reserva", "original",
    "classic", "estate", "vineyard", "vineyards", "winery", "brewing", "brewery",
    "co", "inc", "distillery", "select", "edition", "limited", "special",
}

REQUIRED_COLS = [
    "CSC", "Description", "Size", "Retail Price",
    "Div Name", "Dept Name", "Class name", "Item Status", "On Spa", "Vendor Name",
]

UPPER_ACRONYMS = {
    "IPA", "IIPA", "DIPA", "VSOP", "XO", "VS", "DOC", "DOCG", "AOC", "AOP",
    "IGT", "IGP", "VDP", "NV", "USA", "UK", "NY", "CA", "WA", "OR", "UT",
    "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII", "XIII", "XIV",
    "XV", "XVI", "XVII", "XVIII", "XX", "ABV", "RTD", "DSD", "BIB", "SR", "JR",
    "LTD", "LLC", "CK", "GD", "JD", "OG", "SM", "SB", "CS", "PN", "PG", "LBV",
    "TBA", "BA", "GNT", "BBQ",
}

LOWER_CONNECTORS = {
    "de", "du", "des", "la", "le", "les", "di", "da", "del", "della",
    "of", "and", "for", "in", "on", "at", "the", "by", "w/", "el", "los", "las",
}

STANDARD_ABBREVS = [
    (r"\bCAB\s+SAUV\b", "Cabernet Sauvignon"),
    (r"\bCAB\b", "Cabernet"),
    (r"\bSAUV\s+BL\b", "Sauvignon Blanc"),
    (r"\bSAUV\b", "Sauvignon"),
    (r"\bCHARD\b", "Chardonnay"),
    (r"\bZINF\b", "Zinfandel"),
    (r"\bBLC\b", "Blanc"),
    (r"\bPN\b", "Pinot Noir"),
    (r"\bPG\b", "Pinot Grigio"),
    (r"\bDOM\b", "Domaine"),
    (r"\bCHAT\b", "Château"),
    (r"^CH\s+", "Château "),
    (r"\bST\.?\b", "St."),
    (r"\bSTE\.?\b", "Ste."),
    (r"\bMT\b", "Mount"),
    (r"\bMTN\b", "Mountain"),
    (r"\bVNYDS\b", "Vineyards"),
    (r"\bVYDS\b", "Vineyards"),
    (r"\bVNYD\b", "Vineyard"),
    (r"\bVYD\b", "Vineyard"),
    (r"\bRNCH\b", "Ranch"),
    (r"\bEST\b", "Estate"),
    (r"\bBROS\b", "Brothers"),
    (r"\bFAM\b", "Family"),
    (r"\bVV\b", "Valley Vineyards"),
    (r"\bVLY\b", "Valley"),
    (r"\bCLRS\b", "Cellars"),
    (r"\bCLLR\b", "Cellar"),
    (r"\bWNRY\b", "Winery"),
    (r"\bSPKL\b", "Sparkling"),
    (r"\bPROS\b", "Prosecco"),
    (r"\bTENN\b", "Tennessee"),
    (r"\bSNGLE\b", "Single"),
    (r"\bBLK\b", "Black"),
    (r"\bSM\b(?=\s+SCOTCH)", "Single Malt"),
    (r"\bW/\s*GLSS\b", "w/ Glasses"),
    (r"\bW/\s*", "w/ "),
]

WE_STOPWORDS = {
    "the", "and", "of", "de", "la", "le", "les", "du", "des", "di", "da", "del", "della",
    "il", "el", "los", "las", "wine", "wines", "winery", "vineyard", "vineyards", "estate",
    "cellars", "cellar", "red", "white", "rose", "dry", "brut", "cuvee", "doc", "docg",
    "vdp", "aoc", "igp", "igt", "case", "mixed", "keg", "can", "gift", "set", "box", "nv",
    "barrel", "sample", "reserve", "reserva", "riserva", "gran", "grand",
}

VARIETAL_AND_STYLE_TOKENS = {
    "cabernet", "sauvignon", "chardonnay", "pinot", "noir", "grigio", "gris", "merlot",
    "zinfandel", "syrah", "shiraz", "malbec", "riesling", "sangiovese", "chianti", "barolo",
    "barbaresco", "tempranillo", "rioja", "garnacha", "grenache", "moscato", "muscat",
    "viognier", "semillon", "prosecco", "champagne", "sparkling", "blanc", "blancs", "rosso",
    "rouge", "bianco", "tinto", "blend", "demi", "sec", "extra", "superiore", "classico",
    "crianza", "brut", "vouvray", "chablis", "bordeaux", "medoc", "napa", "sonoma", "coast",
    "valley", "toscana", "tuscany", "piedmont", "oregon", "california", "washington",
    "australia", "france", "italy", "spain",
}

_SPARKLING_ROSE_RE = re.compile(r"\b(ros[eé]|rosato|rosado|blanc de noirs)\b", re.IGNORECASE)

REGIONS = [
    {
        "id": "region:salt_lake",
        "label": "Salt Lake Area",
        "short": "Salt Lake",
        "cities": [
            "cottonwood heights", "draper", "herriman", "holladay", "kearns",
            "magna", "midvale", "millcreek", "murray", "riverton",
            "salt lake city", "sandy", "south jordan", "south salt lake",
            "taylorsville", "west jordan", "west valley city",
        ],
        "store_ids": [],
    },
    {"id": "region:slc", "label": "Salt Lake City", "short": "SLC", "cities": ["salt lake city"], "store_ids": []},
    {
        "id": "region:utah_county",
        "label": "Utah County",
        "short": "Utah Co",
        "cities": [
            "american fork", "lehi", "lindon", "orem", "payson",
            "pleasant grove", "provo", "saratoga springs", "spanish fork",
            "springville", "vineyard",
        ],
        "store_ids": [],
    },
    {
        "id": "region:ogden_davis",
        "label": "Ogden & Davis",
        "short": "Ogden/Davis",
        "cities": [
            "bountiful", "farmington", "layton", "marriott-slaterville",
            "ogden", "roy", "syracuse",
        ],
        "store_ids": [],
    },
    {
        "id": "region:park_city",
        "label": "Park City & Heber",
        "short": "Park City",
        "cities": ["heber city", "park city"],
        "store_ids": [],
    },
    {
        "id": "region:northern_utah",
        "label": "Cache & Box Elder",
        "short": "Northern UT",
        "cities": ["brigham city", "logan"],
        "store_ids": [],
    },
    {
        "id": "region:southern_utah",
        "label": "Southern Utah",
        "short": "So. Utah",
        "cities": ["cedar city", "hurricane", "saint george"],
        "store_ids": [],
    },
    {
        "id": "region:eastern_utah",
        "label": "Eastern Utah (Moab / Price / Vernal)",
        "short": "Eastern UT",
        "cities": ["moab", "price", "vernal"],
        "store_ids": [],
    },
    {
        "id": "region:tooele",
        "label": "Tooele Valley",
        "short": "Tooele",
        "cities": ["tooele"],
        "store_ids": [],
    },
]
REGION_BY_ID = {r["id"]: r for r in REGIONS}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
}

CATEGORY_ESTIMATES = {
    "Spirits": (40.0, 0.0),
    "Wine": (13.0, 11.0),
    "Sake": (15.0, 20.0),
    "Dessert & Fortified Wine": (18.0, 52.0),
    "Beer": (5.0, 15.0),
    "Cider & Fruit Wine": (6.0, 24.0),
    "Premixed / FMB": (7.0, 35.0),
    "Liqueurs & Schnapps": (25.0, 120.0),
    "Cream Liqueurs": (17.0, 220.0),
    "Special Order DSD": (7.5, 20.0),
    "Other": (13.0, 15.0),
}

STATUS_LABELS = {
    "1": "Regular",
    "L": "Limited",
    "T": "Seasonal/LTO",
    "S": "Special Order",
    "D": "Discontinued",
    "X": "Closeout",
}
IN_STORE_STATUSES = {"Regular", "Limited", "Seasonal/LTO"}

SIZE_TIER_BINS = [0, 500, 800, 1750, float("inf")]
SIZE_TIER_LABELS = [
    "Single / Mini (<=500ml)",
    "Standard (700–750ml)",
    "Large (1L–1.75L)",
    "Box / Keg (>1.75L)",
]

EXPORT_COLUMNS = [
    "sku", "name", "category", "subcategory", "vendor", "status",
    "on_sale", "size_ml", "size_tier", "price", "abv", "units",
    "cal_per_unit", "price_per_unit", "availability", "local_qty",
    "local_stores", "other_stores", "other_qty", "warehouse_qty",
    "other_locations", "tasting_notes",
    "critic_score", "critic_reviews", "critic_match", "critic_region", "critic_note",
    "abv_verified", "web_rating", "web_source", "web_url", "web_note",
    "abv_source", "cal_verified", "wine_style",
]

WINE_STYLE_ORDER = [
    "White · Mineral & Saline",
    "White · Crisp & Aromatic",
    "White · Rich & Oaked",
    "White · Off-Dry & Sweet",
    "Sparkling",
    "Rosé & Blush",
    "Red · Light & Earthy",
    "Red · Bold & Structured",
    "Dessert & Fortified",
]
_MINERAL_APPELLATION_RE = re.compile(
    r"\b(chablis|petit chablis|pouilly[- ]fuiss|saint[- ]v[eé]ran|m[aâ]con|puligny|chassagne|"
    r"sancerre|pouilly[- ]fum|blanc fum[eé]|muscadet|vouvray|savenni[eè]res|menetou|reuilly|quincy|touraine|"
    r"albari[nñ]o|alvarinho|assyrtiko|santorini|etna bianco|soave|vermentino|gavi|cortese|picpoul|"
    r"gr[uü]ner|txakol|vinho verde|loureiro|godello|verdejo|fiano|greco|pecorino|falanghina|"
    r"alto adige|lugana|verdicchio|pewsey vale|clare valley|eden valley|trimbach|hugel|riesling trock)\b",
    re.I,
)
_MINERAL_NOTE_RE = re.compile(
    r"\b(mineral\w*|chalk\w*|flint\w*|salin\w*|slate|wet stone|stony|limestone|oyster shell|steely)\b",
    re.I,
)
_SWEET_WHITE_RE = re.compile(
    r"\b(moscato|muscat|spumante|asti|late harvest|ice wine|sauternes|sweet|demi[- ]sec|piesporter|"
    r"auslese|spatlese|spätlese|kabinett|white zinfandel)\b",
    re.I,
)
_JUG_WINE_RE = re.compile(
    r"\b(livingston|franzia|almaden|carlo rossi|peter vella|gallo family|barefoot|yellow tail|sutter home)\b",
    re.I,
)
_RICH_WHITE_RE = re.compile(
    r"\b(chardonnay|viognier|roussanne|marsanne|semillon|sémillon|white rhone|white bordeaux|meursault|montrachet)\b",
    re.I,
)
_LIGHT_RED_RE = re.compile(
    r"\b(pinot noir|gamay|beaujolais|barbera|dolcetto|frappato|etna rosso|nerello|lambrusco|burgundy|bourgogne|"
    r"grenache|garnacha|zweigelt|blaufr[aä]nkisch|chianti|sangiovese|nebbiolo|barolo|barbaresco|valpolicella|"
    r"cotes du rhone|côtes du rhône)\b",
    re.I,
)
_FRENCH_MINERAL_CHARD_RE = re.compile(
    r"\b(chablis|petit chablis|m[aâ]con|pouilly[- ]fuiss|saint[- ]v[eé]ran|puligny|chassagne)\b",
    re.I,
)


def classify_wine_style(category, subcategory, div_name, name, critic_match="", critic_region="", critic_note="", tasting_notes=""):
    if category == "Dessert & Fortified Wine":
        return "Dessert & Fortified"
    if category != "Wine":
        return ""
    sub = str(subcategory or "").upper()
    dv = str(div_name or "").upper()
    nm = str(name or "")
    hay = f"{nm} {sub} {critic_match} {critic_region}"
    notes = f"{critic_note} {tasting_notes}"

    if "SPARKLING" in sub or "CHAMPAGNE" in sub or "PROSECCO" in sub or "CAVA" in sub or "CHAMPAGNE" in dv:
        return "Sparkling"
    if "ROSE" in sub or "BLUSH" in sub or "BLUSH & ROSE" in dv or re.search(r"\bros[eé]\b", nm, re.I):
        return "Rosé & Blush"

    is_red = (
        "RED" in sub or "RED TABLE" in dv or "CHIANTI" in sub or "RIOJA" in sub
        or ("BORDEAUX" in sub and "WHITE" not in sub)
        or any(k in sub for k in (
            "CABERNET", "MERLOT", "PINOT NOIR", "ZINFANDEL", "SYRAH", "MALBEC",
            "SHIRAZ", "PETITE SIRAH", "SANGIOVESE", "PIEDMONT", "TUSCANY", "RHONE",
        ))
    )
    is_white = (
        "WHITE" in sub or "WHITE TABLE" in dv or "CHARDONNAY" in sub or "SAUVIGNON BLANC" in sub
        or "PINOT GRIG" in sub or "RIESLING" in sub or "MOSCATO" in sub or "VIOGNIER" in sub
        or "ORANGE WINE" in sub or (not is_red and bool(_MINERAL_APPELLATION_RE.search(hay)))
    )
    if is_white and not is_red:
        if _SWEET_WHITE_RE.search(f"{nm} {sub}"):
            return "White · Off-Dry & Sweet"
        is_chard = "CHARDONNAY" in sub or "CHARDONNAY" in nm.upper()
        if not _JUG_WINE_RE.search(nm):
            if is_chard:
                if _FRENCH_MINERAL_CHARD_RE.search(hay):
                    return "White · Mineral & Saline"
            elif _MINERAL_APPELLATION_RE.search(hay) or _MINERAL_NOTE_RE.search(notes):
                return "White · Mineral & Saline"
        if _RICH_WHITE_RE.search(hay):
            return "White · Rich & Oaked"
        return "White · Crisp & Aromatic"
    if is_red:
        return "Red · Light & Earthy" if _LIGHT_RED_RE.search(hay) else "Red · Bold & Structured"
    return ""

_STRAIGHT_SPIRIT_CLASS_PREFIXES = (
    "GIN - DRY", "VODKA - BASIC", "VODKA - DOMESTIC", "VODKA - IMPORTED",
    "WHISKEY - BOURBON", "WHISKEY - SCOTCH", "WHISKEY - RYE",
    "WHISKEY - CANADIAN", "WHISKEY - IRISH", "WHISKEY - SINGLE MALT",
    "WHISKEY - TENNESSEE", "TEQUILA - SILVER", "TEQUILA - REPOSADO",
    "TEQUILA - ANEJO", "TEQUILA - BLANCO", "BRANDY - COGNAC",
    "BRANDY - ARMAGNAC", "RUM - WHITE", "RUM - GOLD", "RUM - DARK",
)
_LOW_PROOF_OR_FLAVOR_KW = (
    "soju", "buzzballz", "margarita", "cocktail", "cream", "nog", "rtd",
    "spritz", "seltzer", "moonshine", "flavored", "flav ", "spiced",
    "coconut", "mango", "peach", "berry", "cherry", "banana", "pineapple",
    "apple", "honey", "fire", "cinnamon", "liqueur", "vanilla", "caramel",
    "butterscotch", "chocolate", "coffee", "peanut", "melon", "lime", "lemon",
    "orange", "grapefruit", "watermelon", "strawberry", "raspberry", "espresso",
    "salted", "mint", "ginger", "root beer", "rootbeer", "cola", "sour",
)
_IOWA_STOPWORDS = {
    "the", "and", "with", "for", "old", "single", "double", "reserve", "reserva",
    "riserva", "estate", "select", "edition", "limited", "special", "classic",
    "original", "bottle", "pack", "gift", "set", "glass", "glasses", "shot",
    "shots", "round", "pet", "use", "code", "disco", "min", "mini", "yr", "yrs",
    "year", "years", "straight", "small", "batch", "cask", "barrel", "proof",
    "whiskey", "whisky", "bourbon", "scotch", "vodka", "gin", "rum", "tequila",
    "brandy", "cognac", "liqueur", "schnapps", "flavored", "spiced", "aged",
}
_CAL_SERVING_OZ_ML = {
    "1": 29.57, "1.0": 29.57, "1.5": 44.36, "2": 59.15, "4": 118.29,
    "5": 147.87, "6": 177.44, "8": 236.59, "12": 354.88, "16": 473.18, "19.2": 567.81,
}
_CAL_MAX_NON_ALC_100ML = {
    "Beer": 60.0, "Cider & Fruit Wine": 80.0, "Premixed / FMB": 150.0,
    "Special Order DSD": 120.0, "Wine": 90.0, "Dessert & Fortified Wine": 140.0,
    "Sake": 60.0, "Spirits": 70.0, "Liqueurs & Schnapps": 260.0,
    "Cream Liqueurs": 300.0, "Other": 180.0,
}


def gh_annotate(level, msg):
    """Emit GitHub Actions workflow annotations and always mirror errors/warnings to stderr."""
    clean = str(msg).replace("\r", " ").replace("\n", " ").strip()
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::{level}::{clean}", file=sys.stderr, flush=True)
    else:
        print(f"[{level.upper()}] {clean}", file=sys.stderr, flush=True)


def write_step_summary(meta):
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    lines = [
        "### Utah DABS Catalog Refresh Summary",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Source file | `{meta.get('source_filename')}` |",
        f"| Total products | {meta.get('total_products', 0):,} ({meta.get('in_store_products', 0):,} in-store) |",
        f"| Critic-scored wines (WE) | {meta.get('critic_scored_wines', 0):,} |",
        f"| Iowa ABD CSC matches | {meta.get('iowa_matched_skus', 0):,} |",
        f"| Verified ABV SKUs | {meta.get('verified_abv_skus', 0):,} |",
        f"| Verified Calorie SKUs | {meta.get('verified_cal_skus', 0):,} |",
        f"| Mineral & Saline Whites (in-store) | {meta.get('mineral_white_skus', 0):,} |",
        f"| Checked SKUs / Stores | {meta.get('checked_skus', 0):,} SKUs / {meta.get('total_stores', 0)} stores |",
        f"| Warnings | {len(meta.get('warnings', []))} |",
        "",
    ]
    if meta.get("warnings"):
        lines.append("**Warnings:**")
        for w in meta["warnings"]:
            lines.append(f"- {w}")
    try:
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except OSError as exc:
        gh_annotate("warning", f"Could not write GITHUB_STEP_SUMMARY: {exc}")


def validate_catalog_payload(payload):
    """Fail loudly if any core catalog invariant is violated."""
    cols = payload.get("columns", [])
    rows = payload.get("rows", [])
    meta = payload.get("meta", {})
    if len(cols) != len(EXPORT_COLUMNS):
        raise RuntimeError(f"Column count mismatch: expected {len(EXPORT_COLUMNS)}, got {len(cols)}")
    if len(rows) < MIN_EXPECTED_ROWS:
        raise RuntimeError(f"Too few exported rows: {len(rows)} < {MIN_EXPECTED_ROWS}")
    ci = {c: i for i, c in enumerate(cols)}
    bad_widths = sum(1 for r in rows if len(r) != len(cols))
    if bad_widths:
        raise RuntimeError(f"{bad_widths} row(s) do not match column width {len(cols)}")
    if payload.get("store_details") and meta.get("total_stores", 0) < 50:
        raise RuntimeError(f"Expected >= 50 Utah DABS stores, got {meta.get('total_stores')}")
    low_cal = [r[ci["sku"]] for r in rows if r[ci["cal_per_unit"]] < 50.0]
    if low_cal:
        raise RuntimeError(f"Found {len(low_cal)} row(s) below ethanol calorie floor (50 kcal/unit): {low_cal[:5]}")
    nine_iowa = [r[ci["sku"]] for r in rows if str(r[ci["sku"]]).startswith("9") and r[ci["abv_source"]] == "Iowa ABD"]
    if nine_iowa:
        raise RuntimeError(f"Invalid 9xxxxx Iowa ABD CSC match(es): {nine_iowa[:5]}")
    oob = [
        (r[ci["sku"]], r[ci["category"]], r[ci["abv"]])
        for r in rows
        if r[ci["abv_verified"]] and _valid_abv(r[ci["abv"]], r[ci["category"]]) is None
    ]
    if oob:
        raise RuntimeError(f"Found {len(oob)} verified ABV value(s) outside category bounds: {oob[:5]}")


def safe_load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r") as f:
            data = json.load(f)
        return data if type(data) is type(default) else default
    except Exception as exc:
        print(f"Warning: corrupt JSON in {path} ({exc}); recovering with default.")
        return default


def atomic_write_bytes(path, data):
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".tmp_", dir=directory)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def atomic_write_json(path, obj, compact=False):
    raw = json.dumps(obj, separators=(",", ":") if compact else None, indent=None if compact else 2)
    atomic_write_bytes(path, raw.encode("utf-8"))


def request_with_retry(session, url, params=None, timeout=20, retries=3, backoff=0.8):
    last_exc = None
    for attempt in range(retries):
        try:
            resp = session.get(url, params=params, timeout=timeout)
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                ra = resp.headers.get("Retry-After", "")
                wait = float(ra) if ra.isdigit() else backoff * (2 ** attempt)
                time.sleep(min(wait, 10.0))
                continue
            resp.raise_for_status()
            return resp
        except requests.RequestException as exc:
            last_exc = exc
            if attempt < retries - 1:
                time.sleep(backoff * (2 ** attempt))
    raise last_exc


def validate_xlsx_bytes(data):
    if not data or len(data) < 4096:
        raise ValueError("Downloaded Excel file is empty or unexpectedly small.")
    if not data.startswith(b"PK\x03\x04"):
        raise ValueError("Downloaded file is not a valid .xlsx (ZIP) archive.")
    preview = pd.read_excel(io.BytesIO(data), header=1, dtype={"CSC": str})
    missing = [c for c in REQUIRED_COLS if c not in preview.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")
    if len(preview) < MIN_EXPECTED_ROWS:
        raise ValueError(f"Too few rows ({len(preview)}); expected >= {MIN_EXPECTED_ROWS}.")
    return preview


def discover_latest_excel_url(session, warnings):
    try:
        r = request_with_retry(session, DISCOVERY_URL, timeout=20, retries=2)
        soup = BeautifulSoup(r.text, "html.parser")
        links = [
            urljoin(DISCOVERY_URL, a["href"].strip())
            for a in soup.find_all("a", href=True)
            if ".xlsx" in a["href"].lower()
        ]
        if links:
            preferred = [u for u in links if "productlist" in u.lower()]
            return preferred[0] if preferred else links[0]
        warnings.append(f"No .xlsx link found at {DISCOVERY_URL}; used fallback URL.")
    except Exception as exc:
        warnings.append(f"Catalog discovery failed ({exc}); used fallback URL.")
    return FALLBACK_EXCEL_URL


def strip_truncated_size(description, size):
    s = re.sub(r"\s+", " ", str(description)).strip()
    full_sz = f"{int(size)}ml"
    s = re.sub(r"\s+\d+\s*m[l]?$", "", s, flags=re.IGNORECASE).strip()
    m = re.search(r"\s+(\d+)$", s)
    if m and full_sz.startswith(m.group(1)):
        if not (len(m.group(1)) == 4 and m.group(1).startswith(("19", "20"))):
            s = s[: m.start()].strip()
    return s


def _smart_title_token(tok, is_first):
    if not tok:
        return tok
    if tok.lower() == "w/":
        return "w/"
    if re.fullmatch(r"\d+[a-z]*", tok, flags=re.IGNORECASE):
        return tok.lower() if tok.lower().endswith(("yr", "yrs", "st", "nd", "rd", "th")) else tok
    if tok.upper().rstrip(".,") in UPPER_ACRONYMS:
        return tok.upper()
    if not is_first and tok.lower() in LOWER_CONNECTORS:
        return tok.lower()

    def cap_piece(piece):
        m = re.match(r"^([ldoLDO]')(.+)$", piece)
        if m:
            return m.group(1).capitalize() + m.group(2).capitalize()
        if piece.upper() in UPPER_ACRONYMS:
            return piece.upper()
        return piece[:1].upper() + piece[1:].lower() if piece else piece

    return "-".join(cap_piece(p) for p in tok.split("-"))


def clean_product_name(description, size, class_name=""):
    s = strip_truncated_size(description, size)
    s = re.sub(r"\s*&\s*", " & ", s)

    def _expand_vintage(m):
        yy = int(m.group(1))
        full = 2000 + yy if yy <= 30 else 1900 + yy
        return f" {full}{m.group(2) or ''}"

    s = re.sub(r"'(\d{2})(/\d{2})?(?=\b|$)", _expand_vintage, s)

    cl = str(class_name).upper()
    is_es_pt = any(k in cl for k in ("SPANISH", "RIOJA", "CHILEAN", "ARGENTINE", "PORTUGUESE", "PORT"))
    is_it = any(k in cl for k in ("ITALIAN", "CHIANTI", "PROSECCO", "PIEDMONT", "TUSCANY"))
    if is_es_pt:
        s = re.sub(r"\bG\.?\s*R\.?\b", "Gran Reserva", s, flags=re.IGNORECASE)
        s = re.sub(r"\bGR\s+RES\b", "Gran Reserva", s, flags=re.IGNORECASE)
        reserve_word = "Reserva"
    elif is_it:
        s = re.sub(r"\bG\.?\s*R\.?\b", "Gran Riserva", s, flags=re.IGNORECASE)
        reserve_word = "Riserva"
    else:
        s = re.sub(r"\bG\.?\s*R\.?\b", "Grand Reserve", s, flags=re.IGNORECASE)
        reserve_word = "Reserve"

    s = re.sub(r"\b(RSV|RSRV|RES)\b", reserve_word, s, flags=re.IGNORECASE)
    for pat, repl in STANDARD_ABBREVS:
        s = re.sub(pat, repl, s, flags=re.IGNORECASE)

    tokens = re.sub(r"\s+", " ", s).strip().split(" ")
    return " ".join(_smart_title_token(t, i == 0) for i, t in enumerate(tokens))


def classify_taxonomy(div_name, dept_name, class_name, unmapped):
    if div_name == "SPIRITS" or class_name in {
        "GIFT SETS - SPIRITS", "SPECIAL ORDERS - SPIRITS", "ALLOCATED SPIRIT", "SPIRIT OFFER"
    }:
        return "Spirits"
    if div_name in {
        "WINE - RED TABLE", "WINE - WHITE TABLE", "WINE - CHAMPAGNE & SPARKLING", "WINE - BLUSH & ROSE"
    } or class_name in {
        "GIFT SETS - WINES", "SPECIAL ORDERS - WINE", "ALLOCATED WINE", "WINE OFFER"
    }:
        return "Wine"
    if div_name == "WINE - DESSERT, APERITIF, & LATE HARVEST":
        return "Dessert & Fortified Wine"
    if dept_name == "SAKE":
        return "Sake"
    if dept_name in {"CIDER", "WINE - FRUIT & FLAVORED"}:
        return "Cider & Fruit Wine"
    if div_name == "BEER" or class_name in {
        "SPECIAL ORDERS - BEER", "ALLOCATED BEER", "BEER OFFER"
    }:
        return "Beer"
    if class_name == "LIQUEURS - CREAM":
        return "Cream Liqueurs"
    if (dept_name in {"LIQUEURS", "SCHNAPPS"} and class_name != "LIQUEURS - CREAM") or class_name in {
        "GIFT SETS - LIQUEURS", "SPECIAL ORDERS - LIQUEURS"
    }:
        return "Liqueurs & Schnapps"
    if div_name == "FLAVORED MALT BEVERAGES - R" or dept_name == "PREMIXED":
        return "Premixed / FMB"
    if class_name == "SPECIAL ORDERS - DSD":
        return "Special Order DSD"
    unmapped.append((div_name, dept_name, class_name))
    return "Other"


def _strip_accents(s):
    return "".join(ch for ch in unicodedata.normalize("NFKD", str(s)) if not unicodedata.combining(ch))


def _norm_we_tokens(text):
    s = _strip_accents(text).lower()
    s = re.sub(r"\b(19|20)\d{2}(/\d{2})?\b", " ", s)
    s = re.sub(r"'\d{2}(/\d{2})?", " ", s)
    s = re.sub(r"[&/]", " ", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return s.split()


def _infer_we_color(variety, designation, title):
    txt = f"{variety} {designation} {title}".lower()
    is_sparkling = any(k in txt for k in (
        "sparkling", "champagne", "prosecco", "cava", "cremant", "crémant",
        "brut", "spumante", "franciacorta",
    ))
    is_rose = bool(_SPARKLING_ROSE_RE.search(txt)) or "blush" in txt
    if is_sparkling and is_rose:
        return "Sparkling Rosé"
    if is_sparkling:
        return "Sparkling"
    if is_rose:
        return "Rosé"
    if any(k in txt for k in (
        "cabernet", "merlot", "pinot noir", "zinfandel", "syrah", "shiraz", "malbec",
        "sangiovese", "chianti", "nebbiolo", "barolo", "barbaresco", "tempranillo", "rioja",
        "garnacha", "grenache", "red blend", "bordeaux-style red", "rosso", "rouge", "tinto",
        "petite sirah", "barbera", "primitivo", "montepulciano", "dolcetto", "corvina",
    )):
        return "Red"
    if any(k in txt for k in (
        "chardonnay", "sauvignon blanc", "pinot grigio", "pinot gris", "riesling", "chenin",
        "moscato", "muscat", "viognier", "semillon", "sémillon", "albariño", "albarino",
        "grüner", "gruner", "vermentino", "bianco", "blanc", "white blend", "gewürz", "torrontes",
    )):
        return "White"
    return "Other"


def _dabs_hints(class_name, div_name=""):
    cl = str(class_name).upper()
    dv = str(div_name).upper()
    country = None
    for kw, val in [
        ("FRENCH", "France"), ("CHAMPAGNE", "France"), ("ITALIAN", "Italy"), ("PROSECCO", "Italy"),
        ("CHIANTI", "Italy"), ("SPANISH", "Spain"), ("RIOJA", "Spain"), ("ARGENTINE", "Argentina"),
        ("CHILEAN", "Chile"), ("AUSTRALIAN", "Australia"), ("NEW ZEALAND", "New Zealand"),
        ("SOUTH AFRICAN", "South Africa"), ("GERMAN", "Germany"), ("PORTUGUESE", "Portugal"),
        ("PORT", "Portugal"), ("DOMESTIC", "US"),
    ]:
        if kw in cl:
            country = val
            break

    is_sparkling = "SPARKLING" in cl or "CHAMPAGNE" in dv or "PROSECCO" in cl
    is_rose = "ROSE" in cl or "BLUSH" in cl or "BLUSH & ROSE" in dv or "BLANC DE NOIRS" in cl
    color = None
    if is_sparkling and is_rose:
        color = "Sparkling Rosé"
    elif is_sparkling:
        color = "Sparkling"
    elif is_rose:
        color = "Rosé"
    elif "RED" in cl or "RED TABLE" in dv or "CHIANTI" in cl or "RIOJA" in cl or ("BORDEAUX" in cl and "WHITE" not in cl):
        color = "Red"
    elif "WHITE" in cl or "WHITE TABLE" in dv:
        color = "White"

    varietal = None
    for kw, var in [
        ("CABERNET", "cabernet"), ("CHARDONNAY", "chardonnay"), ("PINOT NOIR", "pinot noir"),
        ("SAUVIGNON BLANC", "sauvignon blanc"), ("ZINFANDEL", "zinfandel"), ("MERLOT", "merlot"),
        ("PINOT GRIGIO", "pinot grigio"), ("PINOT GRIS", "pinot gris"), ("RIESLING", "riesling"),
        ("MALBEC", "malbec"), ("SYRAH", "syrah"), ("PROSECCO", "glera"), ("CHIANTI", "sangiovese"),
        ("SEMILLON", "semillon"),
    ]:
        if kw in cl:
            varietal = var
            break
    return country, color, varietal


def load_or_build_we_index(index_path):
    if os.path.exists(index_path):
        return pd.read_parquet(index_path)
    print("Building Wine Enthusiast index from spawn99/wine-reviews...")
    cols = ["winery", "title", "designation", "variety", "country", "province", "region_1", "points", "description"]
    we = pd.concat([pd.read_parquet(url, columns=cols) for url in WE_SPLITS], ignore_index=True)
    for col in ["winery", "designation", "variety", "country", "region_1", "province", "title", "description"]:
        we[col] = we[col].fillna("").astype(str).str.strip()
    we = we[~we["designation"].str.contains("barrel sample", case=False, na=False)]
    we = we.drop_duplicates(subset=["title", "points", "description"])
    we = we[we["winery"] != ""]
    we["color"] = [_infer_we_color(v, d, t) for v, d, t in zip(we["variety"], we["designation"], we["title"])]
    we["key"] = we["winery"] + "|" + we["designation"] + "|" + we["variety"] + "|" + we["country"]
    idx_df = we.groupby("key", as_index=False).agg(
        winery=("winery", "first"),
        designation=("designation", "first"),
        variety=("variety", "first"),
        country=("country", "first"),
        region=("region_1", "first"),
        province=("province", "first"),
        color=("color", "first"),
        avg_points=("points", lambda s: round(float(s.mean()), 1)),
        n_reviews=("points", "count"),
        sample_desc=("description", "first"),
    ).drop(columns=["key"])
    idx_df["sample_desc"] = idx_df["sample_desc"].str.slice(0, 260)
    idx_df.to_parquet(index_path, index=False)
    return idx_df


def match_wine_enthusiast(enriched_df, index_path, warnings):
    n = len(enriched_df)
    empty = ([None] * n, [None] * n, [""] * n, [""] * n, [""] * n)
    try:
        we_idx = load_or_build_we_index(index_path)
    except Exception as exc:
        msg = f"Wine Enthusiast enrichment skipped ({exc})."
        warnings.append(msg)
        print(f"Warning: {msg}")
        return empty

    we_rows = list(we_idx.itertuples(index=False))
    winery_toks, desig_toks, full_toks, cand_colors = [], [], [], []
    inv_idx = collections.defaultdict(list)
    for i, r in enumerate(we_rows):
        wt = [t for t in _norm_we_tokens(r.winery) if t not in WE_STOPWORDS and len(t) >= 2]
        dt = [t for t in _norm_we_tokens(r.designation) if t not in WE_STOPWORDS and len(t) >= 2]
        ft = set(wt) | set(dt) | set(_norm_we_tokens(r.variety)) | set(_norm_we_tokens(r.region)) | set(_norm_we_tokens(r.province))
        c_col = r.color
        if c_col == "Sparkling" and _SPARKLING_ROSE_RE.search(f"{r.variety} {r.designation}"):
            c_col = "Sparkling Rosé"
        winery_toks.append(wt)
        desig_toks.append(dt)
        full_toks.append(ft)
        cand_colors.append(c_col)
        for t in set(wt):
            inv_idx[t].append(i)

    scores, reviews, matches, regions_out, notes_out = [], [], [], [], []
    for name, cat, sub, dv in zip(
        enriched_df["Description"], enriched_df["Category"],
        enriched_df["Class name"], enriched_df["Div Name"],
    ):
        if cat not in {"Wine", "Dessert & Fortified Wine"}:
            scores.append(None); reviews.append(None); matches.append(""); regions_out.append(""); notes_out.append("")
            continue
        qtoks = _norm_we_tokens(name)
        sig = [t for t in qtoks if t not in WE_STOPWORDS and len(t) >= 2]
        if not sig:
            scores.append(None); reviews.append(None); matches.append(""); regions_out.append(""); notes_out.append("")
            continue
        last_tok = sig[-1]
        c_hint, color_hint, v_hint = _dabs_hints(sub, dv)
        low_n = name.lower()
        name_has_rose = bool(_SPARKLING_ROSE_RE.search(low_n))
        if color_hint == "Sparkling" and name_has_rose:
            color_hint = "Sparkling Rosé"
        elif color_hint is None:
            if name_has_rose:
                color_hint = "Rosé"
            elif re.search(r"\b(red|rosso|rouge|tinto|cabernet|merlot|pinot noir|zinfandel|malbec|syrah|chianti|barolo)\b", low_n):
                color_hint = "Red"
            elif re.search(r"\b(white|bianco|blanc|chardonnay|sauvignon blanc|pinot grigio|pinot gris|riesling)\b", low_n):
                color_hint = "White"

        cand_counts = collections.Counter()
        for t in sig[:4]:
            for idx in inv_idx.get(t, ()):
                cand_counts[idx] += 1

        best = None
        best_score = -1.0
        for idx, _ in cand_counts.most_common(100):
            r = we_rows[idx]
            if c_hint and r.country and r.country != c_hint:
                continue
            cand_col = cand_colors[idx]
            if color_hint and cand_col != "Other" and cand_col != color_hint:
                continue
            wt = winery_toks[idx]
            if not wt:
                continue
            w_matched = sum(1 for t in wt if t in sig or (len(last_tok) >= 4 and t.startswith(last_tok)))
            w_recall = w_matched / len(wt)
            if len(wt) == 1:
                if w_matched < 1 or len(wt[0]) < 4:
                    continue
            elif w_recall < 0.75:
                continue

            ft = full_toks[idx]
            matched_q = 0
            for j, qt in enumerate(sig):
                if qt in ft:
                    matched_q += 1
                elif j == len(sig) - 1 and len(qt) >= 4 and any(f.startswith(qt) for f in ft):
                    matched_q += 1
            q_prec = matched_q / len(sig)
            if q_prec < 0.72:
                continue

            dt = desig_toks[idx]
            dt_hit = sum(1 for t in dt if t in sig or (len(last_tok) >= 4 and t.startswith(last_tok))) if dt else 0
            wt_set = set(wt)
            query_extra = [t for t in sig if t not in wt_set and t not in VARIETAL_AND_STYLE_TOKENS]
            if query_extra and dt:
                extra_matched = any(
                    qt in ft or (qt == last_tok and len(qt) >= 4 and any(f.startswith(qt) for f in ft))
                    for qt in query_extra
                )
                if not extra_matched:
                    continue
            if not query_extra and len(dt) >= 2 and dt_hit == 0:
                continue

            desig_score = ((dt_hit / len(dt)) * 0.14 - ((len(dt) - dt_hit) * 0.04)) if dt else 0.08

            row_var = r.variety.lower()
            var_bonus = 0.15 if (
                v_hint and (
                    v_hint in row_var
                    or (v_hint == "pinot gris" and "pinot grig" in row_var)
                    or (v_hint == "pinot grigio" and "pinot gris" in row_var)
                    or (v_hint == "glera" and "prosecco" in row_var)
                )
            ) else 0.0

            score = 0.42 * w_recall + 0.58 * q_prec + var_bonus + desig_score + min(int(r.n_reviews), 25) * 0.002
            if score > best_score:
                best_score = score
                best = r

        if best is None:
            scores.append(None); reviews.append(None); matches.append(""); regions_out.append(""); notes_out.append("")
        else:
            scores.append(float(best.avg_points))
            reviews.append(int(best.n_reviews))
            label = f"{best.winery} — {best.designation} ({best.variety})" if best.designation else f"{best.winery} ({best.variety})"
            matches.append(label)
            regions_out.append(", ".join(p for p in [best.region or best.province, best.country] if p))
            notes_out.append(str(best.sample_desc))

    return scores, reviews, matches, regions_out, notes_out


def _norm_domain(url_or_domain):
    txt = str(url_or_domain or "").strip().lower()
    if "://" in txt:
        txt = urlparse(txt).netloc.lower()
    return txt[4:] if txt.startswith("www.") else txt


def _domain_label(domain):
    d = _norm_domain(domain)
    if d in TRUSTED_DOMAIN_LABELS:
        return TRUSTED_DOMAIN_LABELS[d]
    if d in SECONDARY_DOMAIN_LABELS:
        return SECONDARY_DOMAIN_LABELS[d]
    return d.split(".")[0].capitalize() if d else "Web"


def _plain_excerpt(text, max_len=220):
    s = html.unescape(str(text or ""))
    s = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", s)
    s = re.sub(r"(?m)^\s*#{1,6}\s*", "", s)
    s = re.sub(r"(?m)^\s*>\s*", "", s)
    s = re.sub(r"\*{1,3}|_{2}|`", "", s)
    s = re.sub(r"(?:\|\s*)+-{2,}(?:\s*\|-+)*\s*\|?", " ", s)
    s = re.sub(r"%([A-Z])", r"% \1", s)
    s = s.replace("|", " · ")
    s = re.sub(r"(?:\s*·\s*)+", " · ", s)
    s = re.sub(r"\s+", " ", s).strip(" ·-")
    if len(s) <= max_len:
        return s
    cut = s[:max_len].rsplit(" ", 1)[0].rstrip(" ,.;:·-")
    return f"{cut}…"


def _is_result_relevant(product_name, title, url, snippet):
    tokens = [
        t for t in re.findall(r"[a-z0-9]{3,}", str(product_name).lower())
        if t not in _STOP_NAME_WORDS and not t.isdigit()
    ]
    if not tokens:
        return True
    hay = f"{title} {url} {snippet}".lower()
    hits = sum(1 for t in tokens if t in hay)
    if len(tokens) == 1:
        return hits == 1
    return hits >= max(1, min(2, (len(tokens) + 1) // 2))


def _valid_abv(val, category):
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    lo, hi = CATEGORY_ABV_BOUNDS.get(category, (2.0, 75.0))
    return round(num, 1) if lo <= num <= hi else None


def _extract_abv_from_text(text, category):
    s = str(text or "")
    for idx, pat in enumerate(_RE_ABV_PATTERNS):
        for m in pat.finditer(s):
            raw = float(m.group(1))
            if idx == 2:
                raw = raw / 2.0
            valid = _valid_abv(raw, category)
            if valid is not None:
                return valid
    return None


def _extract_rating_from_result(domain, snippet):
    d = _norm_domain(domain)
    s = str(snippet or "")
    if d == "untappd.com":
        m = re.search(r"\(([1-4](?:\.\d{1,2})|5(?:\.0{1,2})?)\)\s*[\d,]+\s+Rating", s, re.IGNORECASE)
        if m:
            return f"{float(m.group(1)):.2f}/5", "Untappd"
    elif d == "beeradvocate.com":
        m = re.search(r"\*\*([1-5](?:\.\d{1,2})?)\*\*\s*/\s*5", s)
        if not m:
            m = re.search(r"(?:^|\n)\s*\*\*([1-5](?:\.\d{1,2})?)\*\*\s*(?:\n|\[)", s)
        if m:
            return f"{float(m.group(1)):.2f}/5", "BeerAdvocate"
    elif d == "vinepair.com":
        m = re.search(r"\|\s*\*{0,2}Rating\*{0,2}\s*\|\s*\*{0,2}([6-9]\d|100)\*{0,2}\s*\|", s, re.IGNORECASE)
        if m:
            return f"{int(m.group(1))}/100", "VinePair"
    elif d == "flaviar.com":
        m = re.search(r"average rating[^.\n]{0,70}?\bis\s+([1-9](?:\.\d)?|10(?:\.0)?)\s*/\s*10\b", s, re.IGNORECASE)
        if m:
            return f"{float(m.group(1)):.1f}/10", "Flaviar"
    elif d == "beerandbrewing.com":
        m = re.search(r"\b([6-9]\d|100)\s+Overall\b", s, re.IGNORECASE)
        if m:
            return f"{int(m.group(1))}/100", "Beer & Brewing"
    elif d == "ozwinereview.com":
        m = re.search(r"Score\s*\(out of 100\)\s*:\s*([7-9]\d|100)\b", s, re.IGNORECASE)
        if m:
            return f"{int(m.group(1))}/100", "OzWineReview"
    elif d == "therealreview.com":
        m = re.search(r"Score\s*:\s*([7-9]\d|100)\b", s, re.IGNORECASE)
        if m:
            return f"{int(m.group(1))}/100", "The Real Review"
    elif d == "distiller.com":
        m = re.search(r"\bScore\s+([6-9]\d|100)\b", s, re.IGNORECASE)
        if m:
            return f"{int(m.group(1))}/100", "Distiller"
    elif d == "thedailypour.com":
        m = re.search(r"Raided Score\s*:\s*([5-9]\d|100)\b", s, re.IGNORECASE)
        if m:
            return f"{int(m.group(1))}/100", "Daily Pour"

    # Named critic quotes are allowed on winery/merchant pages (explicit critic attribution)
    m = re.search(r"\bws\s*([89]\d|100)\b", s, re.IGNORECASE)
    if m:
        return f"{int(m.group(1))}/100", "Wine Spectator"
    m = re.search(
        r"\b([89]\d|100)\s*(?:pts|points)\s*(?:[-–—:,]|\s)+\s*(James Suckling|Wine Enthusiast|Wine Advocate|Wine Spectator|Decanter|Vinous|Jeb Dunnuck)\b",
        s, re.IGNORECASE,
    )
    if m:
        return f"{int(m.group(1))}/100", m.group(2).title()

    # Generic /100 and /5 scores are restricted to the vetted review-domain allowlist only
    if d not in RATING_ALLOWED_DOMAINS:
        return "", ""

    m = re.search(r"\b([89]\d(?:\.\d)?|100)\s*/\s*100\b", s)
    if m:
        val = float(m.group(1))
        return (f"{int(val)}/100" if val.is_integer() else f"{val:.1f}/100"), _domain_label(d)
    m = re.search(r"\b([2-4](?:\.\d{1,2})?|5(?:\.0{1,2})?)\s*(?:/\s*5|out of 5)\b", s, re.IGNORECASE)
    if m:
        return f"{float(m.group(1)):.2f}/5", _domain_label(d)
    return "", ""


def is_keenable_stale(rec, ttl_days=30):
    if not isinstance(rec, dict) or not rec.get("fetched_at"):
        return True
    try:
        fetched = datetime.fromisoformat(str(rec["fetched_at"]).replace("Z", "+00:00"))
        if fetched.tzinfo is None:
            fetched = fetched.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - fetched) > timedelta(days=ttl_days)
    except ValueError:
        return True


_EXPLICIT_STRAIGHT_SPIRIT_NAME_KW = (
    "tequila", "reposado", "anejo", "añejo", "blanco", "mezcal",
    "bourbon", "scotch", "single malt", "rye", "whiskey", "whisky",
    "vodka", "gin", "cognac", "armagnac",
)


def _is_straight_unflavored_spirit(category, class_name, name):
    if category != "Spirits":
        return False
    cl = str(class_name or "").upper()
    nm = str(name or "").lower()
    if any(k in nm for k in _LOW_PROOF_OR_FLAVOR_KW):
        return False
    if any(k in cl for k in ("FLAVORED", "SPICED", "LIQUEUR", "CREAM", "PREMIXED")):
        return False
    if cl.startswith(_STRAIGHT_SPIRIT_CLASS_PREFIXES):
        return True
    if cl in (
        "GIFT SETS - SPIRITS", "SPECIAL ORDERS - SPIRITS",
        "ALLOCATED SPIRIT", "SPIRIT OFFER",
    ):
        return any(k in nm for k in _EXPLICIT_STRAIGHT_SPIRIT_NAME_KW)
    if cl in ("RUM - DOMESTIC", "RUM - IMPORTED", "BRANDY - BASIC", "WHISKEY - MISC IMPORTED", "TEQUILA - MISC"):
        return not any(k in nm for k in ("flav", "spic", "soju", "buzzballz", "cream", "nog", "rita", "cocktail"))
    return False


def estimate_non_alc_kcal_100ml(category, class_name, div_name, name):
    """Return (non_alc_kcal_per_100ml, is_zero_carb_spirit) calibrated to USDA SR Legacy."""
    cl = str(class_name or "").upper()
    dv = str(div_name or "").upper()
    nm = str(name or "").lower()

    if category == "Spirits":
        if "zero sugar" in nm:
            return (0.0, False)
        if "soju" in nm:
            return (20.0, False)
        if _is_straight_unflavored_spirit(category, class_name, name):
            return (0.0, True)
        if any(k in nm for k in (
            "coconut", "honey", "fire", "cinnamon", "cream", "caramel", "vanilla",
            "butterscotch", "maple", "nog", "chocolate", "coffee", "peanut",
            "peach", "mango", "berry", "banana", "apple", "melon", "cherry",
        )):
            return (35.0, False)
        return (22.0, False)

    if category == "Wine":
        is_spark = "SPARKLING" in cl or "CHAMPAGNE" in dv or "PROSECCO" in cl or "CAVA" in cl
        if is_spark:
            if any(k in (nm + " " + cl.lower()) for k in ("moscato", "spumante", "demi-sec", "demi sec", "asti")):
                return (30.0, False)
            if any(k in (nm + " " + cl.lower()) for k in ("extra dry", "prosecco")):
                return (16.0, False)
            return (7.0, False)
        if any(k in cl for k in ("LATE HARVEST", "SAUTERNES")):
            return (55.0, False)
        if any(k in (nm + " " + cl.lower()) for k in ("moscato", "white zinfandel", "sweet")):
            return (30.0, False)
        if any(k in cl for k in ("ROSE", "BLUSH", "RIESLING", "ORANGE")) or "BLUSH & ROSE" in dv or any(
            k in nm for k in ("riesling", "gewurz", "chenin", "rosé", "rose")
        ):
            return (16.0, False)
        if "WHITE" in dv or "WHITE" in cl or any(k in cl for k in ("CHARDONNAY", "SAUVIGNON BLANC", "PINOT GRIS", "PINOT GRIGIO")):
            return (9.0, False)
        return (10.5, False)

    if category == "Dessert & Fortified Wine":
        if "dry" in cl.lower() or "dry vermouth" in nm or "sercial" in nm:
            return (18.0, False)
        return (55.0, False)

    if category == "Sake":
        return (20.0, False)

    if category == "Cider & Fruit Wine":
        if "FRUIT" in cl and "CIDER" not in cl:
            return (55.0, False)
        if "dry" in nm:
            return (12.0, False)
        return (24.0, False)

    if category == "Beer":
        if any(k in nm for k in ("light", "lite", "ultra", "zero", "low carb", "michelob")):
            return (6.5, False)
        if any(k in cl for k in ("IPA", "HEAVY", "PORTER", "STOUT", "BELGIAN", "RED, AMBER, BROWN", "BITTER", "ESB")) or any(
            k in nm for k in ("ipa", "stout", "porter", "double", "imperial", "bock", "barleywine", "tripel", "dubbel")
        ):
            return (22.0, False)
        return (14.5, False)

    if category in ("Premixed / FMB", "Special Order DSD"):
        if any(k in nm for k in ("seltzer", "vodka soda", "tequila soda", "high noon", "white claw", "truly", "nutrl", "ranch water", "zero sugar")):
            return (4.0, False)
        if any(k in nm for k in ("colada", "cream", "mudslide", "nog", "white russian")):
            return (110.0, False)
        return (65.0, False)

    if category == "Cream Liqueurs":
        return (210.0, False)

    if category == "Liqueurs & Schnapps":
        if any(k in (nm + " " + cl.lower()) for k in ("coffee", "kahlua", "chocolate", "cacao", "cocoa", "mocha", "creme de")):
            return (165.0, False)
        return (120.0, False)

    return (15.0, False)


def _iowa_tokens(text):
    s = re.sub(r"['’]", "", str(text or "").lower())
    s = re.sub(r"[&/\-]", " ", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    nospace = s.replace(" ", "")
    alpha = {t for t in s.split() if len(t) >= 3 and not t.isdigit() and t not in _IOWA_STOPWORDS}
    short_alnum = {t for t in s.split() if len(t) == 2 and t not in _IOWA_STOPWORDS}
    return alpha, short_alnum, nospace


_KNOWN_INITIAL_BRANDS = {("e", "j"), ("b", "b"), ("u", "v")}


def _iowa_names_match(ut_name, ia_desc):
    a1, s1, ns1 = _iowa_tokens(ut_name)
    a2, s2, ns2 = _iowa_tokens(ia_desc)
    if a1 & a2:
        return True
    # Catch compound words like 'rootbeer' vs 'root beer'
    if any(t in ns2 for t in a1 if len(t) >= 5) or any(t in ns1 for t in a2 if len(t) >= 5):
        return True
    # Safe 4+ char prefix match covers Grant's/Grants, Tin Cup/Tincup, Michter's/Michters, D'usse/Dusse
    if len(ns1) >= 4 and len(ns2) >= 4 and ns1[:4] == ns2[:4]:
        return True
    # Short exact numeric/initial token match (e.g., "UV Silver" vs "UV Vodka")
    if s1 & s2:
        return True
    # Explicit known 2-letter initial brands (e.g., "E&J" vs "E & J", "B&B" vs "B & B")
    for p, q in _KNOWN_INITIAL_BRANDS:
        if ns1.startswith(p + q) and ns2.startswith(p + q):
            return True
    return False


def _is_iowa_stale(cache, ttl_days=IOWA_ABD_TTL_DAYS):
    if not isinstance(cache, dict) or not cache.get("fetched_at") or not isinstance(cache.get("items"), dict):
        return True
    try:
        fetched = datetime.fromisoformat(str(cache["fetched_at"]).replace("Z", "+00:00"))
        if fetched.tzinfo is None:
            fetched = fetched.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - fetched) > timedelta(days=ttl_days)
    except ValueError:
        return True


def load_or_fetch_iowa_abd(cache_path, utah_df, warnings, sess, skip=False, ttl_days=IOWA_ABD_TTL_DAYS):
    cached = safe_load_json(cache_path, {})
    if skip:
        return cached.get("items", {}) if isinstance(cached.get("items"), dict) else {}
    if not _is_iowa_stale(cached, ttl_days):
        return cached.get("items", {})

    print(f"Downloading Iowa ABD liquor products proof data: {IOWA_ABD_URL}")
    try:
        r = request_with_retry(sess, IOWA_ABD_URL, timeout=45, retries=3)
        raw = r.content
        if raw.startswith(b"PK\x03\x04"):
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                csv_name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
                ia = pd.read_csv(z.open(csv_name), dtype=str)
        else:
            ia = pd.read_csv(io.BytesIO(raw), dtype=str)
        for col in ("item_no", "im_desc", "proof"):
            if col not in ia.columns:
                raise ValueError(f"Iowa ABD CSV missing required column '{col}'")

        ia["csc6"] = ia["item_no"].fillna("").str.strip().str.zfill(6)
        ia["proof_num"] = pd.to_numeric(ia["proof"], errors="coerce")
        ia = ia[ia["proof_num"].notna() & (ia["proof_num"] > 0) & ia["csc6"].str.startswith("0")]
        ia_by_csc = ia.drop_duplicates("csc6", keep="first").set_index("csc6")

        items = {}
        rejected_name = rejected_typo = 0
        for sku, name, cat, cls_name in zip(
            utah_df["CSC"], utah_df["Description"], utah_df["Category"], utah_df["Class name"]
        ):
            csc6 = str(sku).strip().zfill(6)
            # Guard 1: NABCA range only (000001-099999)
            if not csc6.startswith("0") or csc6 not in ia_by_csc.index:
                continue
            row = ia_by_csc.loc[csc6]
            ia_desc = str(row.get("im_desc", "") or "").strip()
            proof = float(row["proof_num"])
            # Guard 2: Normalized brand/product name token verification
            if not _iowa_names_match(name, ia_desc):
                rejected_name += 1
                continue
            # Guard 3: Straight-spirit proof typo guard (catches ABV entered in proof column)
            if _is_straight_unflavored_spirit(cat, cls_name, name) and proof < 60.0:
                rejected_typo += 1
                continue
            abv = round(proof / 2.0, 1)
            if _valid_abv(abv, cat) is None:
                rejected_typo += 1
                continue
            items[csc6] = {
                "proof": round(proof, 1),
                "abv": abv,
                "desc": ia_desc[:60],
                "age": str(row.get("age", "") or "").strip()[:12],
                "upc": str(row.get("upc", "") or "").strip()[:20],
            }

        payload = {
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source_url": IOWA_ABD_URL,
            "matched_count": len(items),
            "rejected_name_mismatch": rejected_name,
            "rejected_proof_typo": rejected_typo,
            "items": items,
        }
        atomic_write_json(cache_path, payload, compact=True)
        print(f"Iowa ABD exact-CSC proof cache: {len(items):,} matched ({rejected_name} name-mismatch rejected, {rejected_typo} proof-typo rejected)")
        return items
    except Exception as exc:
        msg = f"Iowa ABD proof refresh failed ({exc}); using cached file if available."
        warnings.append(msg)
        print(f"Warning: {msg}")
        return cached.get("items", {}) if isinstance(cached.get("items"), dict) else {}


def _extract_kcal_per_100ml(text, abv_pct, category, size_ml):
    """Extract serving-normalized kcal/100ml only when explicit serving size is stated."""
    if not text:
        return None
    s = str(text)
    candidates = []

    for m in re.finditer(r"\b(\d{2,4})\s*(?:cal(?:ories)?|kcal)\b[^.\n]{0,40}?\b(?:per\s*)?(19\.2|16|12|8|6|5|4|2|1\.5|1\.0|1)\s*(?:fl\.?\s*)?oz\b", s, re.IGNORECASE):
        oz = m.group(2)
        if oz in _CAL_SERVING_OZ_ML:
            candidates.append(float(m.group(1)) / (_CAL_SERVING_OZ_ML[oz] / 100.0))
    for m in re.finditer(r"\b(?:per\s*)?(19\.2|16|12|8|6|5|4|2|1\.5|1\.0|1)\s*(?:fl\.?\s*)?oz\b[^.\n]{0,30}?\b(\d{2,4})\s*(?:cal(?:ories)?|kcal)\b", s, re.IGNORECASE):
        oz = m.group(1)
        if oz in _CAL_SERVING_OZ_ML:
            candidates.append(float(m.group(2)) / (_CAL_SERVING_OZ_ML[oz] / 100.0))
    for m in re.finditer(r"\b(\d{2,4})\s*(?:cal(?:ories)?|kcal)\b[^.\n]{0,25}?\bper\s*100\s*ml\b", s, re.IGNORECASE):
        candidates.append(float(m.group(1)))
    if category in ("Beer", "Cider & Fruit Wine", "Premixed / FMB"):
        serving_ml = float(size_ml) if (size_ml and 330 <= size_ml <= 473) else 354.88
        for m in re.finditer(r"\b(\d{2,4})\s*(?:cal(?:ories)?|kcal)\b[^.\n]{0,25}?\bper\s*(?:can|bottle|serving)\b", s, re.IGNORECASE):
            candidates.append(float(m.group(1)) / (serving_ml / 100.0))

    if not candidates:
        return None
    abv_val = float(abv_pct) if abv_pct is not None else CATEGORY_ESTIMATES.get(category, (13.0, 15.0))[0]
    eth_kcal_100 = abv_val * ETHANOL_KCAL_PER_ML
    lo = max(15.0, eth_kcal_100 * 0.90)
    hi = eth_kcal_100 + _CAL_MAX_NON_ALC_100ML.get(category, 180.0)
    for kcal_100 in candidates:
        if lo <= kcal_100 <= hi:
            return round(kcal_100, 1)
    return None


def extract_grounding_from_results(product_name, category, results, default_abv=None, size_ml=None):
    ranked = []
    for pos, r in enumerate(results):
        title = getattr(r, "title", None) or (r.get("title", "") if isinstance(r, dict) else "")
        url = getattr(r, "url", None) or (r.get("url", "") if isinstance(r, dict) else "")
        dom = _norm_domain(getattr(r, "domain", None) or (r.get("domain", "") if isinstance(r, dict) else "") or url)
        snippet = getattr(r, "snippet", None) or (r.get("snippet", "") if isinstance(r, dict) else "")
        if not url or not _is_result_relevant(product_name, title, url, snippet):
            continue
        ranked.append((TRUSTED_DOMAIN_RANK.get(dom, 999), pos, dom, url, title, snippet))
    ranked.sort(key=lambda x: (x[0], x[1]))

    best_abv = None
    abv_source = abv_url = abv_note = ""
    best_rating = rating_source = rating_url = rating_note = ""
    best_kcal_100 = None
    cal_source = ""

    for _rank, _pos, dom, url, _title, snippet in ranked:
        if best_abv is None:
            found_abv = _extract_abv_from_text(snippet, category)
            if found_abv is not None:
                best_abv = found_abv
                abv_source = _domain_label(dom)
                abv_url = url
                abv_note = _plain_excerpt(snippet)
        if not best_rating:
            r_str, r_src = _extract_rating_from_result(dom, snippet)
            if r_str:
                best_rating = r_str
                rating_source = r_src
                rating_url = url
                rating_note = _plain_excerpt(snippet)
        if best_kcal_100 is None:
            ref_abv = best_abv if best_abv is not None else default_abv
            found_cal = _extract_kcal_per_100ml(snippet, ref_abv, category, size_ml)
            if found_cal is not None:
                best_kcal_100 = found_cal
                cal_source = _domain_label(dom)
        if best_abv is not None and best_rating and best_kcal_100 is not None:
            break

    if best_rating:
        web_source, web_url, web_note = rating_source, rating_url, rating_note
    elif best_abv is not None:
        web_source, web_url, web_note = abv_source, abv_url, abv_note
    else:
        non_retail = [x for x in ranked if x[2] not in LOW_TRUST_RATING_DOMAINS and x[5]]
        pick = non_retail[0] if non_retail else (ranked[0] if ranked else None)
        if pick:
            web_source, web_url, web_note = _domain_label(pick[2]), pick[3], _plain_excerpt(pick[5])
        else:
            web_source = web_url = web_note = ""

    return {
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "abv": best_abv,
        "abv_source": abv_source,
        "abv_url": abv_url,
        "kcal_per_100ml": best_kcal_100,
        "cal_source": cal_source,
        "web_rating": best_rating,
        "web_source": web_source,
        "web_url": web_url,
        "web_note": web_note,
    }


def _match_home_store(row, home_key):
    if home_key.startswith("store:"):
        return row["store"] == home_key.split(":", 1)[1]
    reg = REGION_BY_ID.get(home_key, REGION_BY_ID[DEFAULT_HOME_REGION])
    return (row["city"].strip().lower() in reg["cities"]) or (row["store"] in reg["store_ids"])


def _title_case_city(city):
    s = str(city or "").strip().lower()
    return "-".join(" ".join(w.capitalize() for w in part.split()) for part in s.split("-"))


def _format_other_locations(other_stores):
    city_totals = {}
    for row in other_stores:
        city_key = _title_case_city(row["city"])
        city_totals[city_key] = city_totals.get(city_key, 0) + row["qty"]
    ranked = sorted(city_totals.items(), key=lambda kv: (-kv[1], kv[0]))
    top = [f"{city} ({qty})" for city, qty in ranked[:4]]
    rem = len(ranked) - 4
    if rem > 0:
        top.append(f"+{rem} more")
    return ", ".join(top)


def summarize_for_region(stores, home_key=DEFAULT_HOME_REGION):
    home_rows = [r for r in stores if _match_home_store(r, home_key)]
    other_rows = [r for r in stores if not _match_home_store(r, home_key)]
    return {
        "home_qty": sum(r["qty"] for r in home_rows),
        "home_stores_count": len(home_rows),
        "other_stores_count": len(other_rows),
        "other_stores_qty": sum(r["qty"] for r in other_rows),
        "other_locations": _format_other_locations(other_rows),
    }


def is_entry_stale(rec, ttl_hours):
    if not isinstance(rec, dict) or not rec.get("fetched_at"):
        return True
    try:
        fetched = datetime.fromisoformat(str(rec["fetched_at"]).replace("Z", "+00:00"))
        if fetched.tzinfo is None:
            fetched = fetched.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - fetched) > timedelta(hours=ttl_hours)
    except ValueError:
        return True


def fetch_dabs_store_stock(sku, session):
    r_url = request_with_retry(session, f"{DABS_BASE}/Products/GetDetailUrl", params={"sku": sku}, timeout=15, retries=2)
    detail_url = r_url.text.strip()
    if not detail_url:
        raise RuntimeError(f"Empty detail URL for SKU {sku}")
    if detail_url.startswith("/"):
        detail_url = f"https://webapps2.abc.utah.gov{detail_url}"

    r_det = request_with_retry(session, detail_url, timeout=15, retries=2)
    soup = BeautifulSoup(r_det.text, "html.parser")
    page_text = soup.get_text(" ", strip=True)
    if "At Warehouse" not in page_text:
        raise RuntimeError(f"Missing inventory header for SKU {sku}")

    wh_m = re.search(r"(\d[\d,]*)\s+At Warehouse", page_text)
    oo_m = re.search(r"(\d[\d,]*)\s+On Order", page_text)
    warehouse_qty = int(wh_m.group(1).replace(",", "")) if wh_m else 0
    on_order_qty = int(oo_m.group(1).replace(",", "")) if oo_m else 0

    tasting_notes = ""
    for p_tag in soup.find_all("p"):
        if "At Warehouse" in p_tag.get_text(" ", strip=True):
            nxt = p_tag.find_next("p")
            if nxt:
                txt = nxt.get_text(" ", strip=True)
                if txt and not txt.startswith("* Product information"):
                    tasting_notes = txt
            break

    stores = []
    table = soup.find("table", id="storeTable")
    if table:
        for tr in table.find_all("tr")[1:]:
            tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(tds) < 6:
                continue
            store_id, store_name, address, city, _phone, qty_str = tds[:6]
            qty_clean = qty_str.replace(",", "").strip()
            qty = int(qty_clean) if qty_clean.isdigit() else 0
            if qty > 0 and store_id.strip():
                stores.append({
                    "store": store_id.strip(),
                    "name": store_name.strip(),
                    "address": address.strip(),
                    "city": city.strip(),
                    "qty": qty,
                })

    return {
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "warehouse_qty": warehouse_qty,
        "on_order_qty": on_order_qty,
        "tasting_notes": tasting_notes,
        "stores": stores,
    }


def main():
    parser = argparse.ArgumentParser(description="Update Utah DABS catalog.json for GitHub Pages")
    parser.add_argument("--out-dir", default=".", help="Site root directory containing data/")
    parser.add_argument("--max-live-checks", type=int, default=50, help="Max live DABS SKU lookups per run")
    parser.add_argument("--ttl-hours", type=int, default=12, help="Store cache freshness TTL in hours")
    parser.add_argument("--delay", type=float, default=0.15, help="Delay between live HTTP requests (s)")
    parser.add_argument("--max-keenable-checks", type=int, default=50, help="Max Keenable grounding lookups per run (0 to skip)")
    parser.add_argument("--keenable-ttl-days", type=int, default=30, help="Keenable grounding cache TTL in days")
    parser.add_argument("--force-download", action="store_true", help="Force re-download of Excel catalog")
    parser.add_argument("--skip-critic-scores", action="store_true", help="Skip Wine Enthusiast enrichment")
    parser.add_argument("--skip-iowa-abd", action="store_true", help="Skip Iowa ABD exact-CSC proof/ABV join")
    parser.add_argument("--iowa-ttl-days", type=int, default=IOWA_ABD_TTL_DAYS, help="Iowa ABD proof cache TTL in days")
    parser.add_argument("--focus-wine-style", default="", help="Prioritize a wine_style (e.g. 'White · Mineral & Saline') for live stock & Keenable grounding")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero loudly if warnings exceed --max-warnings")
    parser.add_argument("--max-warnings", type=int, default=0, help="Maximum allowed warnings under --strict (default: 0)")
    args = parser.parse_args()

    warnings = []
    data_dir = os.path.join(args.out_dir, "data")
    os.makedirs(data_dir, exist_ok=True)
    excel_path = os.path.join(data_dir, "utah_products.xlsx")
    meta_path = os.path.join(data_dir, "catalog_meta.json")
    cache_path = os.path.join(data_dir, "dabs_store_cache.json")
    keenable_cache_path = os.path.join(data_dir, "keenable_cache.json")
    iowa_cache_path = os.path.join(data_dir, "iowa_abd_proof.json")
    we_index_path = os.path.join(data_dir, "we_wine_index.parquet")
    output_json = os.path.join(data_dir, "catalog.json")

    sess = requests.Session()
    sess.headers.update(HEADERS)

    prev_meta = safe_load_json(meta_path, {})
    excel_url = discover_latest_excel_url(sess, warnings)
    df_raw = None

    if args.force_download or not os.path.exists(excel_path) or excel_url != prev_meta.get("source_url"):
        print(f"Downloading catalog: {excel_url}")
        try:
            r = request_with_retry(sess, excel_url, timeout=30, retries=3)
            df_raw = validate_xlsx_bytes(r.content)
            atomic_write_bytes(excel_path, r.content)
            catalog_meta = {
                "source_url": excel_url,
                "source_filename": os.path.basename(excel_url),
                "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            atomic_write_json(meta_path, catalog_meta)
        except Exception as exc:
            if os.path.exists(excel_path):
                msg = f"Download/validation failed ({exc}); fell back to cached {excel_path}."
                warnings.append(msg)
                print(f"Warning: {msg}")
                catalog_meta = prev_meta or {
                    "source_url": FALLBACK_EXCEL_URL,
                    "source_filename": os.path.basename(excel_path),
                    "downloaded_at": None,
                }
            else:
                raise
    else:
        catalog_meta = prev_meta
        print(f"Catalog already up-to-date: {catalog_meta.get('source_filename')}")

    if df_raw is None:
        df_raw = pd.read_excel(excel_path, header=1, dtype={"CSC": str})
        missing = [c for c in REQUIRED_COLS if c not in df_raw.columns]
        if missing:
            raise ValueError(f"Missing required columns in {excel_path}: {missing}")

    df = df_raw.copy()
    for col in ["CSC", "Description", "Div Name", "Dept Name", "Class name", "Item Status", "On Spa", "Vendor Name"]:
        df[col] = df[col].fillna("").astype(str).str.strip()
    df["Size"] = pd.to_numeric(df["Size"], errors="coerce")
    df["Retail Price"] = pd.to_numeric(df["Retail Price"], errors="coerce")

    valid_mask = (
        (df["CSC"] != "")
        & (df["Description"] != "")
        & df["Size"].notna() & (df["Size"] > 0)
        & df["Retail Price"].notna() & (df["Retail Price"] >= 0)
    )
    dropped = int((~valid_mask).sum())
    if dropped > 0:
        warnings.append(f"Dropped {dropped} invalid rows (blank SKU/name or invalid size/price).")
    df = df[valid_mask].copy()

    dups = int(df.duplicated(subset=["CSC"], keep="first").sum())
    if dups > 0:
        warnings.append(f"Deduplicated {dups} duplicate CSC SKU entries.")
        df = df.drop_duplicates(subset=["CSC"], keep="first").copy()

    df["Size"] = df["Size"].astype(int)
    df["Retail Price"] = df["Retail Price"].astype(float)
    df["Description"] = [
        clean_product_name(d, s, cl)
        for d, s, cl in zip(df["Description"], df["Size"], df["Class name"])
    ]

    unmapped = []
    tax = df[["Div Name", "Dept Name", "Class name"]].drop_duplicates().copy()
    tax["Category"] = [classify_taxonomy(d, dp, c, unmapped) for d, dp, c in zip(tax["Div Name"], tax["Dept Name"], tax["Class name"])]
    if unmapped:
        warnings.append(f"Mapped {len(unmapped)} unknown DABS taxonomy tuples to 'Other'.")

    enriched = df.merge(tax, on=["Div Name", "Dept Name", "Class name"], how="left")
    enriched["Category"] = enriched["Category"].fillna("Other")

    unknown_statuses = sorted(set(enriched["Item Status"].unique()) - set(STATUS_LABELS.keys()))
    if unknown_statuses:
        warnings.append(f"Unknown Item Status codes preserved verbatim: {unknown_statuses}")
    status_labels = enriched["Item Status"].map(lambda code: STATUS_LABELS.get(code, f"Status {code}"))

    est_abv = enriched["Category"].map(lambda c: CATEGORY_ESTIMATES[c][0])
    usda_profiles = [
        estimate_non_alc_kcal_100ml(cat, cls_n, div_n, nm)
        for cat, cls_n, div_n, nm in zip(
            enriched["Category"], enriched["Class name"], enriched["Div Name"], enriched["Description"]
        )
    ]
    non_alc_kcal_100 = pd.Series([p[0] for p in usda_profiles], index=enriched.index, dtype=float)
    is_zero_carb_spirit = pd.Series([p[1] for p in usda_profiles], index=enriched.index, dtype=bool)
    pure_eth = enriched["Size"] * (est_abv / 100.0)
    est_units = pure_eth / 10.0
    total_cal = pure_eth * ETHANOL_KCAL_PER_ML + enriched["Size"] * (non_alc_kcal_100 / 100.0)

    unexpected_spa = sorted(set(enriched["On Spa"].str.lower().unique()) - {"yes", "no"})
    if unexpected_spa:
        warnings.append(f"Unexpected On Spa values treated as 'No': {unexpected_spa}")
    on_sale = enriched["On Spa"].str.lower() == "yes"
    size_tier = pd.cut(enriched["Size"], bins=SIZE_TIER_BINS, labels=SIZE_TIER_LABELS, include_lowest=True).astype(str)

    if args.skip_critic_scores:
        c_scores, c_revs, c_matches, c_regions, c_notes = (
            [None] * len(enriched), [None] * len(enriched), [""] * len(enriched), [""] * len(enriched), [""] * len(enriched)
        )
    else:
        c_scores, c_revs, c_matches, c_regions, c_notes = match_wine_enthusiast(enriched, we_index_path, warnings)

    store_cache = safe_load_json(cache_path, {})
    keenable_cache = safe_load_json(keenable_cache_path, {})
    iowa_proof = load_or_fetch_iowa_abd(
        iowa_cache_path, enriched, warnings, sess, skip=args.skip_iowa_abd, ttl_days=args.iowa_ttl_days
    )

    in_store_mask = status_labels.isin(IN_STORE_STATUSES)
    wine_styles = [
        classify_wine_style(
            enriched["Category"].iat[i],
            enriched["Class name"].iat[i],
            enriched["Div Name"].iat[i],
            enriched["Description"].iat[i],
            c_matches[i],
            c_regions[i],
            c_notes[i],
            str(store_cache.get(enriched["CSC"].iat[i], {}).get("tasting_notes", ""))
            if isinstance(store_cache.get(enriched["CSC"].iat[i]), dict) else "",
        )
        for i in range(len(enriched))
    ]
    wine_style_series = pd.Series(wine_styles, index=enriched.index, dtype=str)
    mineral_white_mask = in_store_mask & (wine_style_series == "White · Mineral & Saline")
    focus_mask = (
        in_store_mask & (wine_style_series == args.focus_wine_style)
        if args.focus_wine_style
        else pd.Series([False] * len(enriched), index=enriched.index)
    )
    if args.focus_wine_style:
        print(f"Focus wine style '{args.focus_wine_style}': {int(focus_mask.sum())} in-store SKUs prioritized.")

    if args.max_keenable_checks > 0:
        valid_skus = set(enriched["CSC"])
        k_seed = []
        k_seen = set()

        def _k_add(sku_list, cap=None):
            added = 0
            for s in sku_list:
                if s in k_seen or s not in valid_skus:
                    continue
                k_seed.append(s)
                k_seen.add(s)
                added += 1
                if cap is not None and added >= cap:
                    break

        if args.focus_wine_style:
            focus_k = enriched.loc[focus_mask].sort_values("Retail Price")["CSC"].tolist()
            _k_add(focus_k)

        not_iowa_mask = ~enriched["CSC"].str.zfill(6).isin(iowa_proof)
        # Prioritize mineral whites, then non-Iowa SKUs where ABV & calories vary most:
        min_w_skus = enriched.loc[mineral_white_mask].sort_values("Retail Price")["CSC"].tolist()
        _k_add(min_w_skus, cap=40)
        beer_sale = enriched.loc[in_store_mask & on_sale & (enriched["Category"] == "Beer")].sort_values("Retail Price")["CSC"].tolist()
        beer_all = enriched.loc[in_store_mask & (enriched["Category"] == "Beer")].sort_values("Description")["CSC"].tolist()
        _k_add(beer_sale + beer_all, cap=20)
        rtd_cats = {"Premixed / FMB", "Cider & Fruit Wine", "Sake"}
        rtd_list = enriched.loc[in_store_mask & enriched["Category"].isin(rtd_cats)].sort_values("Retail Price")["CSC"].tolist()
        _k_add(rtd_list, cap=15)
        liq_cats = {"Cream Liqueurs", "Liqueurs & Schnapps"}
        liq_list = enriched.loc[in_store_mask & not_iowa_mask & enriched["Category"].isin(liq_cats)].sort_values("Retail Price")["CSC"].tolist()
        _k_add(liq_list, cap=15)
        unmatched_wine_mask = in_store_mask & (enriched["Category"] == "Wine") & pd.Series([s is None for s in c_scores], index=enriched.index)
        wine_sale = enriched.loc[unmatched_wine_mask & on_sale].sort_values("Retail Price")["CSC"].tolist()
        wine_all = enriched.loc[unmatched_wine_mask].sort_values("Retail Price")["CSC"].tolist()
        _k_add(wine_sale + wine_all, cap=15)
        _k_add([s for s in store_cache.keys() if str(s).zfill(6) not in iowa_proof], cap=15)
        spirit_rem = enriched.loc[in_store_mask & not_iowa_mask & (enriched["Category"] == "Spirits") & on_sale].sort_values("Retail Price")["CSC"].tolist()
        _k_add(spirit_rem, cap=15)

        k_pending = [s for s in k_seed if is_keenable_stale(keenable_cache.get(s), args.keenable_ttl_days)][: args.max_keenable_checks]
        fatal_errors = []
        if k_pending:
            try:
                from keenable import Keenable
                k_api_key = os.environ.get("KEENABLE_API_KEY")
                k_client = Keenable(api_key=k_api_key) if k_api_key else Keenable()
                row_lookup = enriched.set_index("CSC")[["Description", "Category", "Size"]].to_dict("index")
                k_ok = k_errs = k_consec = 0
                for idx_k, sku in enumerate(k_pending):
                    if idx_k > 0 and args.delay > 0:
                        time.sleep(args.delay)
                    meta_k = row_lookup[sku]
                    cat_k = meta_k["Category"]
                    query = (
                        f"{meta_k['Description']} ABV calories carbs nutrition review"
                        if cat_k in {"Beer", "Premixed / FMB", "Cider & Fruit Wine", "Cream Liqueurs", "Liqueurs & Schnapps"}
                        else f"{meta_k['Description']} ABV review rating"
                    )
                    try:
                        resp = k_client.search(
                            query,
                            exclude_domains=KEENABLE_EXCLUDE_DOMAINS,
                            max_results=5,
                            snippet_max_length=550,
                            timeout=20.0,
                        )
                        res_list = list(getattr(resp, "results", resp) or [])
                        rec = extract_grounding_from_results(
                            meta_k["Description"], cat_k, res_list,
                            default_abv=CATEGORY_ESTIMATES.get(cat_k, (13.0, 15.0))[0],
                            size_ml=int(meta_k["Size"]),
                        )
                        rec["query"] = query
                        keenable_cache[sku] = rec
                        k_ok += 1
                        k_consec = 0
                    except Exception as exc:
                        k_errs += 1
                        k_consec += 1
                        print(f"Warning: Keenable lookup failed for SKU {sku}: {exc}", file=sys.stderr)
                        if k_consec >= MAX_CONSECUTIVE_ERRORS:
                            msg = f"Keenable grounding paused after {MAX_CONSECUTIVE_ERRORS} consecutive failures."
                            warnings.append(msg)
                            fatal_errors.append(msg)
                            gh_annotate("error", msg)
                            break
                if k_ok > 0:
                    atomic_write_json(keenable_cache_path, keenable_cache, compact=True)
                k_attempted = k_ok + k_errs
                if k_attempted >= 5 and (k_errs / k_attempted) > 0.5:
                    msg = f"Keenable high failure rate: {k_errs}/{k_attempted} lookups failed (>50%)."
                    warnings.append(msg)
                    fatal_errors.append(msg)
                    gh_annotate("error", msg)
                print(f"Keenable grounding: {k_ok} updated, {k_errs} errors (cache total: {len(keenable_cache)})")
            except Exception as exc:
                msg = f"Keenable quick grounding skipped ({exc})."
                warnings.append(msg)
                gh_annotate("warning", msg)
    else:
        fatal_errors = []

    priority_skus = (
        (enriched.loc[focus_mask, "CSC"].tolist() if args.focus_wine_style else [])
        + enriched.loc[in_store_mask & on_sale, "CSC"].tolist()
        + enriched.loc[status_labels == "Limited", "CSC"].tolist()
        + enriched.loc[in_store_mask, "CSC"].tolist()
    )
    pending = []
    seen = set()
    for sku in priority_skus:
        if sku in seen:
            continue
        rec = store_cache.get(sku)
        if not isinstance(rec, dict) or is_entry_stale(rec, args.ttl_hours):
            seen.add(sku)
            pending.append(sku)
        if len(pending) >= args.max_live_checks:
            break

    if pending:
        ok = errs = consec = 0
        for i, sku in enumerate(pending):
            if i > 0 and args.delay > 0:
                time.sleep(args.delay)
            try:
                store_cache[sku] = fetch_dabs_store_stock(sku, sess)
                ok += 1
                consec = 0
            except Exception as exc:
                errs += 1
                consec += 1
                print(f"Warning: SKU {sku} lookup failed: {exc}", file=sys.stderr)
                if consec >= MAX_CONSECUTIVE_ERRORS:
                    msg = f"Live store lookup paused after {MAX_CONSECUTIVE_ERRORS} consecutive failures."
                    warnings.append(msg)
                    fatal_errors.append(msg)
                    gh_annotate("error", msg)
                    break
        if ok > 0:
            atomic_write_json(cache_path, store_cache, compact=True)
        dabs_attempted = ok + errs
        if dabs_attempted >= 5 and (errs / dabs_attempted) > 0.5:
            msg = f"Live DABS store lookup high failure rate: {errs}/{dabs_attempted} lookups failed (>50%)."
            warnings.append(msg)
            fatal_errors.append(msg)
            gh_annotate("error", msg)
        print(f"Live lookups: {ok} updated, {errs} errors (cache total: {len(store_cache)})")

    rows = []
    slc_in_stock = other_only = critic_scored = verified_abv_skus = verified_cal_skus = iowa_matched_skus = grounded_skus = 0
    for i in range(len(enriched)):
        sku = enriched["CSC"].iat[i]
        csc6 = str(sku).strip().zfill(6)
        cat_name = enriched["Category"].iat[i]
        size_ml_val = int(enriched["Size"].iat[i])
        rec = store_cache.get(sku)
        if not isinstance(rec, dict):
            avail = "Not Checked"
            l_qty = l_cnt = o_cnt = o_qty = wh_qty = None
            o_loc = notes = ""
        else:
            stores = [r for r in rec.get("stores", []) if isinstance(r, dict) and isinstance(r.get("qty"), int) and r["qty"] > 0]
            summary = summarize_for_region(stores, DEFAULT_HOME_REGION)
            l_qty, l_cnt = summary["home_qty"], summary["home_stores_count"]
            o_cnt, o_qty = summary["other_stores_count"], summary["other_stores_qty"]
            wh_qty = int(rec.get("warehouse_qty", 0))
            o_loc = summary["other_locations"]
            notes = str(rec.get("tasting_notes", ""))
            if l_qty > 0:
                avail = "In Stock Locally"
                slc_in_stock += 1
            elif o_cnt > 0:
                avail = "Other Stores Only"
                other_only += 1
            else:
                avail = "Warehouse / None"

        abv_val = float(est_abv.iat[i])
        abv_ver = False
        abv_source = ""
        cal_ver = False
        non_alc_100 = float(non_alc_kcal_100.iat[i])
        zero_carb = bool(is_zero_carb_spirit.iat[i])
        web_rating = web_source = web_url = web_note = ""
        k_kcal_100 = None

        # Priority 1 for ABV: Iowa ABD exact NABCA CSC registration
        irec = iowa_proof.get(csc6)
        if isinstance(irec, dict):
            i_abv = _valid_abv(irec.get("abv"), cat_name)
            if i_abv is not None:
                abv_val = i_abv
                abv_ver = True
                abv_source = "Iowa ABD"
                iowa_matched_skus += 1

        # Priority 2 for ABV + web review/rating/calories: Keenable quick grounding
        krec = keenable_cache.get(sku)
        if isinstance(krec, dict):
            if not abv_ver and krec.get("abv") is not None:
                v_abv = _valid_abv(krec.get("abv"), cat_name)
                if v_abv is not None:
                    abv_val = v_abv
                    abv_ver = True
                    k_src = str(krec.get("abv_source") or "").strip()
                    abv_source = f"Keenable ({k_src})" if k_src else "Keenable"
            raw_kcal = krec.get("kcal_per_100ml")
            if raw_kcal is not None:
                try:
                    cand_kcal = float(raw_kcal)
                    eth_k = abv_val * ETHANOL_KCAL_PER_ML
                    if max(15.0, eth_k * 0.90) <= cand_kcal <= (eth_k + _CAL_MAX_NON_ALC_100ML.get(cat_name, 180.0)):
                        k_kcal_100 = cand_kcal
                except (TypeError, ValueError):
                    pass
            raw_rating = str(krec.get("web_rating") or "")
            raw_source = str(krec.get("web_source") or "")
            web_source = raw_source
            web_rating = raw_rating if (raw_rating and raw_source in ALLOWED_RATING_SOURCES) else ""
            web_url = str(krec.get("web_url") or "")
            web_note = str(krec.get("web_note") or "")

        p_eth = size_ml_val * (abv_val / 100.0)
        u = p_eth / 10.0
        if u <= 0:
            continue
        # Calories priority: 1) zero-carb straight spirit w/ verified ABV, 2) grounded serving-normalized kcal, 3) USDA SR Legacy subcategory baseline
        if zero_carb and abv_ver:
            cal_val = p_eth * ETHANOL_KCAL_PER_ML
            cal_ver = True
        elif k_kcal_100 is not None:
            cal_val = size_ml_val * (k_kcal_100 / 100.0)
            cal_ver = True
        else:
            cal_val = p_eth * ETHANOL_KCAL_PER_ML + size_ml_val * (non_alc_100 / 100.0)

        p = float(enriched["Retail Price"].iat[i])
        if c_scores[i] is not None:
            critic_scored += 1
        if abv_ver:
            verified_abv_skus += 1
        if cal_ver:
            verified_cal_skus += 1
        if abv_ver or web_rating or web_url:
            grounded_skus += 1
        rows.append([
            sku,
            enriched["Description"].iat[i],
            cat_name,
            enriched["Class name"].iat[i],
            enriched["Vendor Name"].iat[i],
            status_labels.iat[i],
            bool(on_sale.iat[i]),
            size_ml_val,
            size_tier.iat[i],
            round(p, 2),
            round(abv_val, 1),
            round(u, 2),
            round(cal_val / u, 1),
            round(p / u, 2),
            avail,
            l_qty, l_cnt, o_cnt, o_qty, wh_qty, o_loc, notes,
            round(c_scores[i], 1) if c_scores[i] is not None else None,
            int(c_revs[i]) if c_revs[i] is not None else None,
            c_matches[i], c_regions[i], c_notes[i],
            abv_ver, web_rating, web_source, web_url, web_note,
            abv_source, cal_ver, wine_styles[i],
        ])

    store_directory = {}
    store_details = {}
    for sku, rec in store_cache.items():
        if not isinstance(rec, dict):
            continue
        qty_by_store = {}
        for s in rec.get("stores", []):
            if isinstance(s, dict) and s.get("store"):
                sid = str(s["store"]).strip()
                if sid not in store_directory:
                    store_directory[sid] = {
                        "store": sid,
                        "name": str(s.get("name", "")).strip(),
                        "address": str(s.get("address", "")).strip(),
                        "city": _title_case_city(s.get("city", "")),
                    }
                qty_val = s.get("qty")
                if isinstance(qty_val, int) and qty_val > 0:
                    qty_by_store[sid] = qty_val
        store_details[sku] = {
            "fetched_at": rec.get("fetched_at"),
            "warehouse_qty": int(rec.get("warehouse_qty", 0)),
            "on_order_qty": int(rec.get("on_order_qty", 0)),
            "qty_by_store": qty_by_store,
        }
    stores_list = sorted(
        store_directory.values(),
        key=lambda st: (st["city"].lower(), int(st["store"]) if st["store"].isdigit() else 999999, st["store"]),
    )

    payload = {
        "meta": {
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source_url": catalog_meta.get("source_url"),
            "source_filename": catalog_meta.get("source_filename"),
            "downloaded_at": catalog_meta.get("downloaded_at"),
            "total_products": len(rows),
            "in_store_products": int(in_store_mask.sum()),
            "on_sale_products": int(on_sale.sum()),
            "checked_skus": len(store_details),
            "critic_scored_wines": critic_scored,
            "critic_source": "Wine Enthusiast (spawn99/wine-reviews)",
            "grounded_skus": grounded_skus,
            "verified_abv_skus": verified_abv_skus,
            "verified_cal_skus": verified_cal_skus,
            "iowa_matched_skus": iowa_matched_skus,
            "abv_sources": "Iowa ABD Open Data (NABCA CSC) + Keenable (keenable.ai)",
            "cal_source": "Zero-carb spirit physics + USDA FoodData Central SR Legacy + Keenable",
            "mineral_white_skus": int(mineral_white_mask.sum()),
            "wine_styles": WINE_STYLE_ORDER,
            "grounding_source": "Keenable (keenable.ai)",
            "keenable_ttl_days": args.keenable_ttl_days,
            "default_home": DEFAULT_HOME_REGION,
            "slc_in_stock": slc_in_stock,
            "other_stores_only": other_only,
            "total_stores": len(stores_list),
            "cache_ttl_hours": args.ttl_hours,
            "warnings": warnings,
            "regions": REGIONS,
            "stores": stores_list,
        },
        "columns": EXPORT_COLUMNS,
        "rows": rows,
        "store_details": store_details,
    }

    atomic_write_json(output_json, payload, compact=True)
    check = safe_load_json(output_json, {})
    validate_catalog_payload(check)
    write_step_summary(check.get("meta", {}))

    for w in warnings:
        gh_annotate("warning", w)

    size_mb = os.path.getsize(output_json) / (1024 * 1024)
    print(f"Validated & wrote {output_json} ({size_mb:.2f} MB) | Products: {len(rows):,} | Critic-scored: {critic_scored:,} | Iowa CSC: {iowa_matched_skus:,} | Verified ABV: {verified_abv_skus:,} | Verified Cal: {verified_cal_skus:,} | Grounded: {grounded_skus:,} | Store details: {len(store_details):,} | Warnings: {len(warnings)}")

    if fatal_errors:
        for fe in fatal_errors:
            gh_annotate("error", fe)
        sys.exit(1)

    if args.strict and len(warnings) > args.max_warnings:
        gh_annotate(
            "error",
            f"Strict mode failed: {len(warnings)} warning(s) exceeded --max-warnings={args.max_warnings}.",
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
