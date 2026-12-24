(() => {
  "use strict";

  const PAGE_SIZE = 48;
  const COOKIE_NAME = "dabs_prefs";
  const STORAGE_KEY = "dabs_prefs_v1";
  const COOKIE_MAX_AGE = 60 * 60 * 24 * 365;
  const DEFAULT_HOME = "region:salt_lake";
  const IN_STORE_STATUSES = new Set(["Regular", "Limited", "Seasonal/LTO"]);
  const ALLOWED_SORTS = new Set([
    "price_per_unit", "critic_score", "price", "local_qty", "other_stores",
    "cal_per_unit", "size_ml", "abv", "name",
  ]);
  const CRITIC_OPTIONS = [
    { value: "", label: "All Products" },
    { value: "any_review", label: "Has Any Score / Grounding" },
    { value: "any", label: "Has Critic Score (WE)" },
    { value: "88", label: "88+ pts" },
    { value: "90", label: "90+ pts" },
    { value: "92", label: "92+ pts" },
    { value: "95", label: "95+ pts" },
    { value: "abv_verified", label: "Verified ABV Only" },
    { value: "cal_verified", label: "Verified Calories Only" },
  ];
  const ALLOWED_STORES = new Set([
    "All", "In Stock Locally", "Other Stores Only", "Warehouse / None", "Not Checked",
  ]);
  const WINE_STYLE_ORDER = [
    "White · Mineral & Saline",
    "White · Crisp & Aromatic",
    "White · Rich & Oaked",
    "White · Off-Dry & Sweet",
    "Sparkling",
    "Rosé & Blush",
    "Red · Light & Earthy",
    "Red · Bold & Structured",
    "Dessert & Fortified",
  ];
  const FALLBACK_REGIONS = [
    {
      id: DEFAULT_HOME,
      label: "Salt Lake Area",
      short: "Salt Lake",
      cities: [
        "cottonwood heights", "draper", "herriman", "holladay", "kearns",
        "magna", "midvale", "millcreek", "murray", "riverton",
        "salt lake city", "sandy", "south jordan", "south salt lake",
        "taylorsville", "west jordan", "west valley city",
      ],
      store_ids: [],
    },
    { id: "region:slc", label: "Salt Lake City", short: "SLC", cities: ["salt lake city"], store_ids: [] },
    {
      id: "region:utah_county",
      label: "Utah County",
      short: "Utah Co",
      cities: [
        "american fork", "lehi", "lindon", "orem", "payson",
        "pleasant grove", "provo", "saratoga springs", "spanish fork",
        "springville", "vineyard",
      ],
      store_ids: [],
    },
    {
      id: "region:ogden_davis",
      label: "Ogden & Davis",
      short: "Ogden/Davis",
      cities: ["bountiful", "farmington", "layton", "marriott-slaterville", "ogden", "roy", "syracuse"],
      store_ids: [],
    },
    { id: "region:park_city", label: "Park City & Heber", short: "Park City", cities: ["heber city", "park city"], store_ids: [] },
    { id: "region:northern_utah", label: "Cache & Box Elder", short: "Northern UT", cities: ["brigham city", "logan"], store_ids: [] },
    { id: "region:southern_utah", label: "Southern Utah", short: "So. Utah", cities: ["cedar city", "hurricane", "saint george"], store_ids: [] },
    { id: "region:eastern_utah", label: "Eastern Utah (Moab / Price / Vernal)", short: "Eastern UT", cities: ["moab", "price", "vernal"], store_ids: [] },
    { id: "region:tooele", label: "Tooele Valley", short: "Tooele", cities: ["tooele"], store_ids: [] },
  ];

  let allItems = [];
  let storeDetails = {};
  let regions = FALLBACK_REGIONS;
  let regionById = new Map(regions.map((r) => [r.id, r]));
  let allStoresList = [];
  let storeDirectoryById = new Map();
  let persistenceMode = "session"; // "cookie" | "localStorage" | "session"
  let lastTriggerEl = null;
  let loadWarnings = [];

  const state = {
    home: DEFAULT_HOME,
    q: "",
    store: "All",
    criticMin: "",
    inStoreOnly: true,
    onSaleOnly: false,
    categories: new Set(),
    wineStyles: new Set(),
    subcategories: new Set(),
    sizeTiers: new Set(),
    statuses: new Set(),
    minPrice: null,
    maxPrice: null,
    sort: "price_per_unit",
    dir: "asc",
    view: "cards",
    page: 1,
    subcatFilter: "",
  };

  const el = {
    brandKicker: document.getElementById("brandKicker"),
    homeSelect: document.getElementById("homeSelect"),
    quickLocalBtn: document.getElementById("quickLocalBtn"),
    metaPill: document.getElementById("metaPill"),
    dataWarningBanner: document.getElementById("dataWarningBanner"),
    kpiTotal: document.getElementById("kpiTotal"),
    kpiLocalBtn: document.getElementById("kpiLocalBtn"),
    kpiLocalLabel: document.getElementById("kpiLocalLabel"),
    kpiLocal: document.getElementById("kpiLocal"),
    kpiSaleBtn: document.getElementById("kpiSaleBtn"),
    kpiSale: document.getElementById("kpiSale"),
    kpiValue: document.getElementById("kpiValue"),
    sidebar: document.getElementById("sidebar"),
    sidebarBackdrop: document.getElementById("sidebarBackdrop"),
    openSidebarBtn: document.getElementById("openSidebarBtn"),
    closeSidebarBtn: document.getElementById("closeSidebarBtn"),
    resetFiltersBtn: document.getElementById("resetFiltersBtn"),
    clearCookieBtn: document.getElementById("clearCookieBtn"),
    cookieNoteText: document.getElementById("cookieNoteText"),
    storeFacetList: document.getElementById("storeFacetList"),
    criticFacetList: document.getElementById("criticFacetList"),
    onSaleToggle: document.getElementById("onSaleToggle"),
    onSaleCount: document.getElementById("onSaleCount"),
    inStoreToggle: document.getElementById("inStoreToggle"),
    inStoreCount: document.getElementById("inStoreCount"),
    categoryFacetList: document.getElementById("categoryFacetList"),
    wineStyleFacetList: document.getElementById("wineStyleFacetList"),
    subcatSearch: document.getElementById("subcatSearch"),
    subcategoryFacetList: document.getElementById("subcategoryFacetList"),
    sizeTierFacetList: document.getElementById("sizeTierFacetList"),
    pricePresets: document.getElementById("pricePresets"),
    minPriceInput: document.getElementById("minPriceInput"),
    maxPriceInput: document.getElementById("maxPriceInput"),
    priceError: document.getElementById("priceError"),
    statusFacetList: document.getElementById("statusFacetList"),
    searchInput: document.getElementById("searchInput"),
    clearSearchBtn: document.getElementById("clearSearchBtn"),
    activeChips: document.getElementById("activeChips"),
    resultsSummary: document.getElementById("resultsSummary"),
    sortSelect: document.getElementById("sortSelect"),
    sortDirBtn: document.getElementById("sortDirBtn"),
    shareViewBtn: document.getElementById("shareViewBtn"),
    viewCardsBtn: document.getElementById("viewCardsBtn"),
    viewTableBtn: document.getElementById("viewTableBtn"),
    resultsContainer: document.getElementById("resultsContainer"),
    pagination: document.getElementById("pagination"),
    drawerBackdrop: document.getElementById("drawerBackdrop"),
    detailDrawer: document.getElementById("detailDrawer"),
    drawerTitleWrap: document.getElementById("drawerTitleWrap"),
    drawerBody: document.getElementById("drawerBody"),
    closeDrawerBtn: document.getElementById("closeDrawerBtn"),
    toastContainer: document.getElementById("toastContainer"),
  };

  function escapeHtml(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showToast(msg) {
    const t = document.createElement("div");
    t.className = "toast";
    t.textContent = msg;
    el.toastContainer.appendChild(t);
    requestAnimationFrame(() => t.classList.add("show"));
    setTimeout(() => {
      t.classList.remove("show");
      setTimeout(() => t.remove(), 220);
    }, 2200);
  }

  function fmtMoney(n) {
    if (!Number.isFinite(Number(n))) return "—";
    return "$" + Number(n).toLocaleString(undefined, {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }

  function fmtDate(iso) {
    if (!iso) return "unknown";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  }

  function median(nums) {
    if (!nums.length) return null;
    const s = nums.slice().sort((a, b) => a - b);
    const mid = Math.floor(s.length / 2);
    return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
  }

  function safeCssEscape(str) {
    return typeof CSS !== "undefined" && CSS.escape ? CSS.escape(str) : String(str).replace(/["\\]/g, "\\$&");
  }

  // --- Resilient preference storage (cookie -> localStorage -> session) ---
  function readSavedPrefs() {
    try {
      const cookies = document.cookie ? document.cookie.split("; ") : [];
      const prefix = `${COOKIE_NAME}=`;
      const hit = cookies.find((c) => c.startsWith(prefix));
      if (hit) {
        const parsed = JSON.parse(decodeURIComponent(hit.slice(prefix.length)));
        if (parsed && typeof parsed === "object") {
          persistenceMode = "cookie";
          return parsed;
        }
      }
    } catch {
      // Fall through to localStorage
    }
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object") {
          persistenceMode = "localStorage";
          return parsed;
        }
      }
    } catch {
      // Session only
    }
    return {};
  }

  function updateCookieNote(customText) {
    if (customText) {
      el.cookieNoteText.textContent = customText;
      return;
    }
    if (persistenceMode === "cookie") {
      el.cookieNoteText.textContent = "Preferences saved in cookie.";
    } else if (persistenceMode === "localStorage") {
      el.cookieNoteText.textContent = "Preferences saved locally (cookies blocked).";
    } else {
      el.cookieNoteText.textContent = "Session only (storage unavailable).";
    }
  }

  function savePrefs() {
    const serialized = JSON.stringify({
      home: state.home,
      store: state.store,
      criticMin: state.criticMin,
      inStoreOnly: state.inStoreOnly,
      onSaleOnly: state.onSaleOnly,
      categories: [...state.categories],
      wineStyles: [...state.wineStyles],
      subcategories: [...state.subcategories],
      sizeTiers: [...state.sizeTiers],
      statuses: [...state.statuses],
      minPrice: state.minPrice,
      maxPrice: state.maxPrice,
      sort: state.sort,
      dir: state.dir,
      view: state.view,
    });
    const encoded = encodeURIComponent(serialized);
    if (encoded.length <= 3600) {
      try {
        document.cookie =
          `${COOKIE_NAME}=${encoded}` +
          `; max-age=${COOKIE_MAX_AGE}; path=/; SameSite=Lax`;
        if (document.cookie && document.cookie.includes(`${COOKIE_NAME}=`)) {
          persistenceMode = "cookie";
          updateCookieNote();
          return;
        }
      } catch {
        // Try localStorage fallback
      }
    }
    try {
      localStorage.setItem(STORAGE_KEY, serialized);
      persistenceMode = "localStorage";
      if (encoded.length > 3600) {
        updateCookieNote("Preferences saved locally (selection exceeds cookie size limit).");
        return;
      }
    } catch {
      persistenceMode = "session";
    }
    updateCookieNote();
  }

  function clearAllSavedPrefs() {
    try {
      document.cookie = `${COOKIE_NAME}=; max-age=0; path=/; SameSite=Lax`;
    } catch {
      // ignore
    }
    try {
      localStorage.removeItem(STORAGE_KEY);
    } catch {
      // ignore
    }
    updateCookieNote("Saved preferences cleared (Salt Lake default).");
  }

  function parseNullablePrice(raw) {
    if (raw === null || raw === undefined || raw === "") return null;
    const n = Number(raw);
    if (!Number.isFinite(n) || n < 0) return null;
    return n;
  }

  function applyPrefsObject(prefs) {
    if (!prefs || typeof prefs !== "object") return;
    if (typeof prefs.home === "string" && prefs.home) state.home = prefs.home;
    if (typeof prefs.store === "string" && ALLOWED_STORES.has(prefs.store)) state.store = prefs.store;
    if (typeof prefs.criticMin === "string" && CRITIC_OPTIONS.some((o) => o.value === prefs.criticMin)) state.criticMin = prefs.criticMin;
    if (typeof prefs.inStoreOnly === "boolean") state.inStoreOnly = prefs.inStoreOnly;
    if (typeof prefs.onSaleOnly === "boolean") state.onSaleOnly = prefs.onSaleOnly;
    if (Array.isArray(prefs.categories)) state.categories = new Set(prefs.categories.filter((v) => typeof v === "string"));
    if (Array.isArray(prefs.wineStyles)) state.wineStyles = new Set(prefs.wineStyles.filter((v) => typeof v === "string"));
    if (Array.isArray(prefs.subcategories)) state.subcategories = new Set(prefs.subcategories.filter((v) => typeof v === "string"));
    if (Array.isArray(prefs.sizeTiers)) state.sizeTiers = new Set(prefs.sizeTiers.filter((v) => typeof v === "string"));
    if (Array.isArray(prefs.statuses)) state.statuses = new Set(prefs.statuses.filter((v) => typeof v === "string"));
    state.minPrice = parseNullablePrice(prefs.minPrice);
    state.maxPrice = parseNullablePrice(prefs.maxPrice);
    if (typeof prefs.sort === "string" && ALLOWED_SORTS.has(prefs.sort)) state.sort = prefs.sort;
    if (prefs.dir === "asc" || prefs.dir === "desc") state.dir = prefs.dir;
    if (prefs.view === "cards" || prefs.view === "table") state.view = prefs.view;
  }

  function sanitizeStateAgainstCatalog() {
    const validCats = new Set(allItems.map((it) => it.category));
    const validWStyles = new Set(allItems.map((it) => it.wine_style).filter(Boolean));
    const validSubs = new Set(allItems.map((it) => it.subcategory));
    const validSizes = new Set(allItems.map((it) => it.size_tier));
    const validStatuses = new Set(allItems.map((it) => it.status));
    const validStores = new Set(allStoresList.map((s) => `store:${s.store}`));

    const prune = (setObj, valid) => {
      for (const v of [...setObj]) {
        if (!valid.has(v)) setObj.delete(v);
      }
    };
    prune(state.categories, validCats);
    prune(state.wineStyles, validWStyles);
    prune(state.subcategories, validSubs);
    prune(state.sizeTiers, validSizes);
    prune(state.statuses, validStatuses);

    if (!ALLOWED_STORES.has(state.store)) state.store = "All";
    if (!ALLOWED_SORTS.has(state.sort)) state.sort = "price_per_unit";
    if (!regionById.has(state.home) && !validStores.has(state.home)) state.home = DEFAULT_HOME;
  }

  function validatePriceRange() {
    const inverted =
      state.minPrice !== null && state.maxPrice !== null && state.minPrice > state.maxPrice;
    el.minPriceInput.classList.toggle("invalid", inverted);
    el.maxPriceInput.classList.toggle("invalid", inverted);
    if (inverted) {
      el.priceError.hidden = false;
      el.priceError.innerHTML =
        `<span>Min ($${state.minPrice}) exceeds Max ($${state.maxPrice}).</span>` +
        `<button type="button" id="swapPriceBtn">Swap</button>`;
      const swapBtn = document.getElementById("swapPriceBtn");
      if (swapBtn) {
        swapBtn.addEventListener("click", () => {
          const tmp = state.minPrice;
          state.minPrice = state.maxPrice;
          state.maxPrice = tmp;
          el.minPriceInput.value = state.minPrice ?? "";
          el.maxPriceInput.value = state.maxPrice ?? "";
          state.page = 1;
          render();
        });
      }
      return false;
    }
    el.priceError.hidden = true;
    el.priceError.innerHTML = "";
    return true;
  }

  function syncControlsFromState() {
    el.searchInput.value = state.q;
    el.clearSearchBtn.hidden = !state.q;
    el.inStoreToggle.checked = state.inStoreOnly;
    el.onSaleToggle.checked = state.onSaleOnly;
    el.minPriceInput.value = state.minPrice !== null ? state.minPrice : "";
    el.maxPriceInput.value = state.maxPrice !== null ? state.maxPrice : "";
    el.sortSelect.value = state.sort;
    el.sortDirBtn.textContent = state.dir === "asc" ? "↑ Asc" : "↓ Desc";
    el.viewCardsBtn.classList.toggle("active", state.view === "cards");
    el.viewTableBtn.classList.toggle("active", state.view === "table");
    if (el.homeSelect.querySelector(`option[value="${safeCssEscape(state.home)}"]`)) {
      el.homeSelect.value = state.home;
    }
  }

  // --- Home Region / Store helpers ---
  function getHomeInfo(homeKey = state.home) {
    if (homeKey.startsWith("store:")) {
      const sid = homeKey.slice(6);
      const st = allStoresList.find((s) => s.store === sid);
      if (st) {
        const num = sid.replace(/^0+/, "") || sid;
        return { id: homeKey, label: `${st.city} (#${num})`, short: `Store #${num}` };
      }
    }
    return regionById.get(homeKey) || regionById.get(DEFAULT_HOME) || FALLBACK_REGIONS[0];
  }

  function storeMatchesHome(storeRow, homeKey = state.home) {
    if (homeKey.startsWith("store:")) return storeRow.store === homeKey.slice(6);
    const reg = regionById.get(homeKey) || regionById.get(DEFAULT_HOME);
    if (!reg) return false;
    const cityLow = String(storeRow.city || "").trim().toLowerCase();
    return (reg.cities || []).includes(cityLow) || (reg.store_ids || []).includes(storeRow.store);
  }

  function titleCaseCity(s) {
    return String(s || "")
      .trim()
      .toLowerCase()
      .split("-")
      .map((part) => part.split(/\s+/).map((w) => (w ? w[0].toUpperCase() + w.slice(1) : "")).join(" "))
      .join("-");
  }

  function formatOtherLocations(otherRows) {
    const totals = new Map();
    for (const r of otherRows) {
      const city = titleCaseCity(r.city);
      totals.set(city, (totals.get(city) || 0) + r.qty);
    }
    const ranked = [...totals.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    const top = ranked.slice(0, 4).map(([c, q]) => `${c} (${q})`);
    if (ranked.length > 4) top.push(`+${ranked.length - 4} more`);
    return top.join(", ");
  }

  function getStoreRowsForDetail(det) {
    if (!det || typeof det !== "object") return null;
    if (det.qty_by_store && typeof det.qty_by_store === "object") {
      const rows = [];
      for (const [sidRaw, qty] of Object.entries(det.qty_by_store)) {
        if (typeof qty !== "number" || qty <= 0) continue;
        const sid = String(sidRaw).trim();
        const meta = storeDirectoryById.get(sid);
        rows.push({
          store: sid,
          name: meta ? meta.name : `STATE STORE #${sid.replace(/^0+/, "") || sid}`,
          address: meta ? meta.address : "",
          city: meta ? meta.city : "",
          qty,
        });
      }
      return rows;
    }
    if (Array.isArray(det.stores)) {
      return det.stores.filter((s) => s && typeof s.qty === "number" && s.qty > 0);
    }
    return null;
  }

  function recomputeHomeMetrics() {
    const info = getHomeInfo(state.home);
    el.brandKicker.textContent = `Utah DABS · ${info.label}`;
    el.quickLocalBtn.textContent = info.short;
    el.kpiLocalLabel.textContent = `${info.short} In Stock`;

    for (const item of allItems) {
      const det = storeDetails[item.sku];
      const stores = getStoreRowsForDetail(det);
      if (stores === null) {
        item.availability = "Not Checked";
        item.local_qty = null;
        item.local_stores = null;
        item.other_stores = null;
        item.other_qty = null;
        item.other_locations = "";
        continue;
      }
      const localRows = stores.filter((s) => storeMatchesHome(s, state.home));
      const otherRows = stores.filter((s) => !storeMatchesHome(s, state.home));
      const lQty = localRows.reduce((acc, s) => acc + s.qty, 0);
      const oQty = otherRows.reduce((acc, s) => acc + s.qty, 0);
      item.local_qty = lQty;
      item.local_stores = localRows.length;
      item.other_stores = otherRows.length;
      item.other_qty = oQty;
      item.other_locations = formatOtherLocations(otherRows);
      if (lQty > 0) item.availability = "In Stock Locally";
      else if (otherRows.length > 0) item.availability = "Other Stores Only";
      else item.availability = "Warehouse / None";
    }
  }

  function populateHomeSelect() {
    const regionOpts = regions
      .map((r) => `<option value="${escapeHtml(r.id)}">${escapeHtml(r.label)}</option>`)
      .join("");
    const storeOpts = allStoresList
      .map((s) => {
        const num = s.store.replace(/^0+/, "") || s.store;
        return `<option value="store:${escapeHtml(s.store)}">${escapeHtml(s.city)} — #${escapeHtml(num)} (${escapeHtml(s.address)})</option>`;
      })
      .join("");
    el.homeSelect.innerHTML =
      `<optgroup label="Regions">${regionOpts}</optgroup>` +
      (storeOpts ? `<optgroup label="Individual Stores">${storeOpts}</optgroup>` : "");
    if (!el.homeSelect.querySelector(`option[value="${safeCssEscape(state.home)}"]`)) {
      state.home = DEFAULT_HOME;
    }
    el.homeSelect.value = state.home;
  }

  function cleanQueryForExternal(name) {
    return String(name || "")
      .replace(/\bW\/\s*.*$/i, "")
      .replace(/\b(GIFT\s*SET|GIFT\s*BOX|GIFTBOX|HOLIDAY\s*GIFT|KEG|BBL|VDP|BOX)\b/gi, "")
      .replace(/'(\d{2})\b/g, (_, yy) => (Number(yy) <= 30 ? `20${yy}` : `19${yy}`))
      .replace(/\s+/g, " ")
      .trim();
  }

  function buildExternalLinks(item) {
    const q = encodeURIComponent(cleanQueryForExternal(item.name));
    const sub = (item.subcategory || "").toLowerCase();
    const cat = item.category || "";
    const links = [
      {
        name: "Utah DABS Locator",
        desc: `Official live page · SKU ${item.sku}`,
        url: `https://webapps2.abc.utah.gov/ProdApps/ProductLocatorCore?Filter.ItemCode=${encodeURIComponent(item.sku)}`,
      },
      {
        name: "Wine-Searcher",
        desc: "Critic scores & US avg price",
        url: `https://www.wine-searcher.com/find/${q}`,
      },
    ];
    if (cat === "Wine" || cat === "Dessert & Fortified Wine" || cat === "Sake") {
      links.push(
        { name: "Vivino", desc: "Crowd ratings & tasting notes", url: `https://www.vivino.com/search/wines?q=${q}` },
        { name: "CellarTracker", desc: "Collector scores & drinking windows", url: `https://www.cellartracker.com/list.asp?Table=List&szSearch=${q}` }
      );
    } else if (cat === "Beer" || cat === "Cider & Fruit Wine" || cat === "Premixed / FMB") {
      links.push(
        { name: "Untappd", desc: "Check-ins, styles & ABV", url: `https://untappd.com/search?q=${q}` },
        { name: "BeerAdvocate", desc: "Community & Bros' scores", url: `https://www.beeradvocate.com/search/?q=${q}` }
      );
    } else {
      links.push({ name: "Distiller", desc: "Expert scores & flavor profile", url: `https://distiller.com/search?term=${q}` });
      if (/whisk|bourbon|scotch|rye/.test(sub)) {
        links.push({ name: "Whiskybase", desc: "Database ratings & cask details", url: `https://www.whiskybase.com/search?q=${q}` });
      } else if (/tequila|mezcal/.test(sub)) {
        links.push({ name: "Tequila Matchmaker", desc: "Panel & additive-free ratings", url: `https://www.tequilamatchmaker.com/search?q=${q}` });
      } else if (/rum/.test(sub)) {
        links.push({ name: "RumRatings", desc: "Community spirit ratings", url: `https://rumratings.com/brands?term=${q}` });
      }
    }
    return links;
  }

  function matchesCritic(item, criticMin) {
    if (!criticMin) return true;
    if (criticMin === "any_review") {
      return item.critic_score !== null || Boolean(item.web_rating) || Boolean(item.web_url);
    }
    if (criticMin === "abv_verified") return Boolean(item.abv_verified);
    if (criticMin === "cal_verified") return Boolean(item.cal_verified);
    if (item.critic_score === null || item.critic_score === undefined) return false;
    if (criticMin === "any") return true;
    return item.critic_score >= Number(criticMin);
  }

  function safeHttpUrl(raw) {
    const s = String(raw || "").trim();
    return /^https?:\/\//i.test(s) ? s : "";
  }

  function formatAbvHtml(item) {
    return item.abv_verified
      ? `<span class="abv-verified" title="Verified ABV — ${escapeHtml(item.abv_source || "Verified")}">${item.abv}% ✓</span>`
      : `<span class="val-est" title="Estimate from category-default ABV (Utah DABS omits per-SKU ABV)">~${item.abv}%</span>`;
  }

  function formatCalHtml(item) {
    return item.cal_verified
      ? `<span class="abv-verified" title="Verified calories (exact zero-carb spirit math or grounded nutrition label)">${item.cal_per_unit} ✓</span>`
      : `<span class="val-est" title="Estimate from USDA SR Legacy subcategory carb/sugar baseline">~${item.cal_per_unit}</span>`;
  }

  function formatPpuHtml(item) {
    return item.abv_verified
      ? `${fmtMoney(item.price_per_unit)}`
      : `<span class="val-est" title="Estimate based on category-default ABV">~${fmtMoney(item.price_per_unit)}</span>`;
  }

  function formatUnitsHtml(item) {
    return item.abv_verified
      ? `${item.units}`
      : `<span class="val-est" title="Estimate based on category-default ABV">~${item.units}</span>`;
  }

  function matchesItem(item, excludeFacet) {
    if (excludeFacet !== "inStoreOnly" && state.inStoreOnly && !IN_STORE_STATUSES.has(item.status)) return false;
    if (excludeFacet !== "onSaleOnly" && state.onSaleOnly && !item.on_sale) return false;
    if (excludeFacet !== "store" && state.store !== "All" && item.availability !== state.store) return false;
    if (excludeFacet !== "critic" && !matchesCritic(item, state.criticMin)) return false;
    if (excludeFacet !== "categories" && state.categories.size > 0 && !state.categories.has(item.category)) return false;
    if (excludeFacet !== "wineStyles" && state.wineStyles.size > 0 && !state.wineStyles.has(item.wine_style)) return false;
    if (excludeFacet !== "subcategories" && state.subcategories.size > 0 && !state.subcategories.has(item.subcategory)) return false;
    if (excludeFacet !== "sizeTiers" && state.sizeTiers.size > 0 && !state.sizeTiers.has(item.size_tier)) return false;
    if (excludeFacet !== "statuses" && state.statuses.size > 0 && !state.statuses.has(item.status)) return false;
    if (excludeFacet !== "price") {
      if (state.minPrice !== null && item.price < state.minPrice) return false;
      if (state.maxPrice !== null && item.price > state.maxPrice) return false;
    }
    if (state.q && !item._search.includes(state.q.toLowerCase())) return false;
    return true;
  }

  function countBy(items, keyFn) {
    const counts = new Map();
    for (const it of items) {
      const k = keyFn(it);
      counts.set(k, (counts.get(k) || 0) + 1);
    }
    return counts;
  }

  function sortItems(items) {
    const field = state.sort;
    const mult = state.dir === "asc" ? 1 : -1;
    return items.slice().sort((a, b) => {
      const va = field === "critic_score" ? a._norm_score : a[field];
      const vb = field === "critic_score" ? b._norm_score : b[field];
      const aNull = va === null || va === undefined || va === "";
      const bNull = vb === null || vb === undefined || vb === "";
      if (aNull && bNull) return a.name.localeCompare(b.name);
      if (aNull) return 1;
      if (bNull) return -1;
      if (field === "critic_score" && va === vb) {
        const aWe = a.critic_score !== null ? 1 : 0;
        const bWe = b.critic_score !== null ? 1 : 0;
        if (aWe !== bWe) return bWe - aWe;
      }
      if (typeof va === "string") return va.localeCompare(vb) * mult;
      return (va - vb) * mult;
    });
  }

  function syncUrlFromState() {
    try {
      const params = new URLSearchParams();
      if (state.home !== DEFAULT_HOME) params.set("home", state.home);
      if (state.q) params.set("q", state.q);
      if (state.store !== "All") params.set("store", state.store);
      if (state.criticMin) params.set("critic", state.criticMin);
      if (!state.inStoreOnly) params.set("all_status", "1");
      if (state.onSaleOnly) params.set("sale", "1");
      if (state.categories.size) params.set("cat", [...state.categories].join("|"));
      if (state.wineStyles.size) params.set("wstyle", [...state.wineStyles].join("|"));
      if (state.subcategories.size) params.set("sub", [...state.subcategories].join("|"));
      if (state.sizeTiers.size) params.set("size", [...state.sizeTiers].join("|"));
      if (state.statuses.size) params.set("status", [...state.statuses].join("|"));
      if (state.minPrice !== null) params.set("min", String(state.minPrice));
      if (state.maxPrice !== null) params.set("max", String(state.maxPrice));
      if (state.sort !== "price_per_unit") params.set("sort", state.sort);
      if (state.dir !== "asc") params.set("dir", state.dir);
      if (state.view !== "cards") params.set("view", state.view);
      const qs = params.toString();
      history.replaceState(null, "", qs ? `${location.pathname}?${qs}` : location.pathname);
    } catch {
      // Ignore history API restrictions (e.g., sandboxed iframe)
    }
  }

  function loadUrlOverrides() {
    const params = new URLSearchParams(location.search);
    if (params.get("home")) state.home = params.get("home");
    if (params.get("q")) state.q = params.get("q");
    if (params.get("store") && ALLOWED_STORES.has(params.get("store"))) state.store = params.get("store");
    if (params.get("critic") && CRITIC_OPTIONS.some((o) => o.value === params.get("critic"))) state.criticMin = params.get("critic");
    if (params.get("all_status") === "1") state.inStoreOnly = false;
    if (params.get("sale") === "1") state.onSaleOnly = true;
    const splitPipe = (k) => (params.get(k) ? params.get(k).split("|").filter(Boolean) : []);
    if (params.has("cat")) state.categories = new Set(splitPipe("cat"));
    if (params.has("wstyle")) state.wineStyles = new Set(splitPipe("wstyle"));
    if (params.has("sub")) state.subcategories = new Set(splitPipe("sub"));
    if (params.has("size")) state.sizeTiers = new Set(splitPipe("size"));
    if (params.has("status")) state.statuses = new Set(splitPipe("status"));
    if (params.has("min")) state.minPrice = parseNullablePrice(params.get("min"));
    if (params.has("max")) state.maxPrice = parseNullablePrice(params.get("max"));
    if (params.get("sort") && ALLOWED_SORTS.has(params.get("sort"))) state.sort = params.get("sort");
    if (params.get("dir") === "asc" || params.get("dir") === "desc") state.dir = params.get("dir");
    if (params.get("view") === "cards" || params.get("view") === "table") state.view = params.get("view");
  }

  function availabilityBadge(item) {
    const info = getHomeInfo(state.home);
    if (item.availability === "In Stock Locally") {
      return `<span class="badge badge-local"><span class="dot"></span>${escapeHtml(info.short)}: ${item.local_qty}</span>`;
    }
    if (item.availability === "Other Stores Only") {
      return `<span class="badge badge-other"><span class="dot"></span>Other Only (${item.other_stores})</span>`;
    }
    if (item.availability === "Warehouse / None") {
      return `<span class="badge badge-muted">Warehouse / None</span>`;
    }
    return `<span class="badge badge-muted">Unchecked</span>`;
  }

  function renderStoreFacets() {
    const info = getHomeInfo(state.home);
    const base = allItems.filter((it) => matchesItem(it, "store"));
    const availCounts = countBy(base, (it) => it.availability);
    const options = [
      { value: "All", label: "All Products" },
      { value: "In Stock Locally", label: `In Stock: ${info.short}`, cls: "local" },
      { value: "Other Stores Only", label: "Other Stores Only" },
      { value: "Warehouse / None", label: "Warehouse / None" },
      { value: "Not Checked", label: "Not Yet Checked" },
    ];
    el.storeFacetList.innerHTML = options
      .map((opt) => {
        const count = opt.value === "All" ? base.length : availCounts.get(opt.value) || 0;
        const active = state.store === opt.value ? "active" : "";
        const cls = opt.cls ? ` ${opt.cls}` : "";
        return `
          <button type="button" class="store-pill-row${cls} ${active}" data-store="${escapeHtml(opt.value)}">
            <span>${escapeHtml(opt.label)}</span>
            <span class="facet-count">${count.toLocaleString()}</span>
          </button>`;
      })
      .join("");
    document.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.quickStore === state.store);
    });
  }

  function renderCheckboxFacet(container, values, counts, selectedSet, attr) {
    container.innerHTML = values
      .map((val) => {
        const count = counts.get(val) || 0;
        const checked = selectedSet.has(val) ? "checked" : "";
        const zeroCls = count === 0 && !checked ? " is-zero" : "";
        return `
          <label class="facet-row${zeroCls}">
            <input type="checkbox" data-${attr}="${escapeHtml(val)}" ${checked}>
            <span class="facet-label" title="${escapeHtml(val)}">${escapeHtml(val)}</span>
            <span class="facet-count">${count.toLocaleString()}</span>
          </label>`;
      })
      .join("");
  }

  function renderCriticFacets() {
    const base = allItems.filter((it) => matchesItem(it, "critic"));
    el.criticFacetList.innerHTML = CRITIC_OPTIONS.map((opt) => {
      const count = opt.value ? base.filter((it) => matchesCritic(it, opt.value)).length : base.length;
      const active = state.criticMin === opt.value ? "active" : "";
      return `
        <button type="button" class="store-pill-row ${active}" data-critic="${escapeHtml(opt.value)}">
          <span>${escapeHtml(opt.label)}</span>
          <span class="facet-count">${count.toLocaleString()}</span>
        </button>`;
    }).join("");
  }

  function renderFacets() {
    renderStoreFacets();
    renderCriticFacets();
    const saleBase = allItems.filter((it) => matchesItem(it, "onSaleOnly"));
    el.onSaleCount.textContent = saleBase.filter((it) => it.on_sale).length.toLocaleString();
    const inStoreBase = allItems.filter((it) => matchesItem(it, "inStoreOnly"));
    el.inStoreCount.textContent = inStoreBase.filter((it) => IN_STORE_STATUSES.has(it.status)).length.toLocaleString();

    const catBase = allItems.filter((it) => matchesItem(it, "categories"));
    const catCounts = countBy(catBase, (it) => it.category);
    const allCats = [...new Set(allItems.map((it) => it.category))].sort();
    renderCheckboxFacet(el.categoryFacetList, allCats, catCounts, state.categories, "cat");

    const wsBase = allItems.filter((it) => it.wine_style && matchesItem(it, "wineStyles"));
    const wsCounts = countBy(wsBase, (it) => it.wine_style);
    const wsOptions = [...new Set([...WINE_STYLE_ORDER, ...allItems.map((it) => it.wine_style).filter(Boolean)])];
    renderCheckboxFacet(el.wineStyleFacetList, wsOptions, wsCounts, state.wineStyles, "wstyle");

    const subBase = allItems.filter((it) => matchesItem(it, "subcategories"));
    const subCounts = countBy(subBase, (it) => it.subcategory);
    let subOptions = [
      ...new Set(
        allItems
          .filter((it) => state.categories.size === 0 || state.categories.has(it.category))
          .map((it) => it.subcategory)
      ),
    ];
    if (state.subcatFilter) {
      const sf = state.subcatFilter.toLowerCase();
      subOptions = subOptions.filter((s) => s.toLowerCase().includes(sf));
    }
    subOptions.sort((a, b) => (subCounts.get(b) || 0) - (subCounts.get(a) || 0) || a.localeCompare(b));
    renderCheckboxFacet(el.subcategoryFacetList, subOptions.slice(0, 60), subCounts, state.subcategories, "sub");

    const sizeBase = allItems.filter((it) => matchesItem(it, "sizeTiers"));
    const sizeCounts = countBy(sizeBase, (it) => it.size_tier);
    renderCheckboxFacet(
      el.sizeTierFacetList,
      ["Single / Mini (<=500ml)", "Standard (700–750ml)", "Large (1L–1.75L)", "Box / Keg (>1.75L)"],
      sizeCounts,
      state.sizeTiers,
      "size"
    );

    const statusBase = allItems.filter((it) => matchesItem(it, "statuses"));
    const statusCounts = countBy(statusBase, (it) => it.status);
    const statusOrder = [...new Set(["Regular", "Limited", "Seasonal/LTO", "Special Order", "Discontinued", "Closeout", ...allItems.map((it) => it.status)])];
    renderCheckboxFacet(el.statusFacetList, statusOrder, statusCounts, state.statuses, "status");

    el.pricePresets.querySelectorAll(".preset-chip").forEach((chip) => {
      const cMin = chip.dataset.min === "" ? null : Number(chip.dataset.min);
      const cMax = chip.dataset.max === "" ? null : Number(chip.dataset.max);
      chip.classList.toggle("active", state.minPrice === cMin && state.maxPrice === cMax);
    });
  }

  function renderActiveChips() {
    const info = getHomeInfo(state.home);
    const chips = [];
    const add = (label, key, val = "") => {
      chips.push(
        `<span class="active-chip">${escapeHtml(label)} <button type="button" data-clear-chip="${key}" data-clear-val="${escapeHtml(val)}" aria-label="Remove ${escapeHtml(label)}">✕</button></span>`
      );
    };
    if (state.home !== DEFAULT_HOME) add(`Home: ${info.label}`, "home");
    if (state.q) add(`Search: "${state.q}"`, "q");
    if (state.store !== "All") {
      add(`Store: ${state.store === "In Stock Locally" ? `In Stock (${info.short})` : state.store}`, "store");
    }
    if (state.criticMin) {
      const criticLabel =
        state.criticMin === "any_review"
          ? "Has Score / Grounding"
          : state.criticMin === "any"
            ? "Has WE Score"
            : state.criticMin === "abv_verified"
              ? "Verified ABV"
              : state.criticMin === "cal_verified"
                ? "Verified Calories"
                : `${state.criticMin}+ pts`;
      add(criticLabel, "critic");
    }
    if (state.onSaleOnly) add("On Sale (SPA)", "onSaleOnly");
    if (!state.inStoreOnly) add("Including non-in-store", "inStoreOnly");
    state.categories.forEach((v) => add(v, "cat", v));
    state.wineStyles.forEach((v) => add(v, "wstyle", v));
    state.subcategories.forEach((v) => add(v, "sub", v));
    state.sizeTiers.forEach((v) => add(v, "size", v));
    state.statuses.forEach((v) => add(`Status: ${v}`, "status", v));
    if (state.minPrice !== null || state.maxPrice !== null) {
      add(`$${state.minPrice ?? 0} – ${state.maxPrice !== null ? "$" + state.maxPrice : "Any"}`, "price");
    }
    el.activeChips.innerHTML = chips.join("");
  }

  function renderKpis(filtered) {
    const localCount = filtered.filter((it) => it.availability === "In Stock Locally").length;
    const saleCount = filtered.filter((it) => it.on_sale).length;
    const medPrice = median(filtered.map((it) => it.price));
    const bestPpu = filtered.length ? Math.min(...filtered.map((it) => it.price_per_unit)) : null;

    el.kpiTotal.textContent = filtered.length.toLocaleString();
    el.kpiLocal.textContent = localCount.toLocaleString();
    el.kpiSale.textContent = saleCount.toLocaleString();
    el.kpiValue.textContent = medPrice !== null ? `${fmtMoney(medPrice)} / ${fmtMoney(bestPpu)}` : "—";
    el.kpiLocalBtn.classList.toggle("active", state.store === "In Stock Locally");
    el.kpiSaleBtn.classList.toggle("active", state.onSaleOnly);
  }

  function renderEmptyState() {
    const tips = [];
    const actions = [];
    if (state.minPrice !== null && state.maxPrice !== null && state.minPrice > state.maxPrice) {
      tips.push("Your minimum price is higher than your maximum price.");
      actions.push(`<button type="button" class="btn-secondary" data-empty-action="swapPrice">Swap min &amp; max</button>`);
    } else if (state.store !== "All" && state.store !== "Not Checked") {
      tips.push(`Live store inventory is checked for ${Object.keys(storeDetails).length} SKUs so far.`);
      actions.push(`<button type="button" class="btn-secondary" data-empty-action="allStores">Show all products</button>`);
    }
    if (state.q) {
      actions.push(`<button type="button" class="btn-secondary" data-empty-action="clearSearch">Clear search</button>`);
    }
    if (state.onSaleOnly) {
      actions.push(`<button type="button" class="btn-secondary" data-empty-action="clearSale">Include regular price</button>`);
    }
    actions.push(`<button type="button" class="btn-secondary" data-empty-action="reset">Reset all facets</button>`);

    el.resultsContainer.className = "results-grid";
    el.resultsContainer.innerHTML = `
      <div class="empty-state">
        <h3>No products match these filters</h3>
        <p>${escapeHtml(tips.join(" ") || "Try widening your price range, clearing a category, or searching a broader term.")}</p>
        <div class="empty-actions">${actions.join("")}</div>
      </div>`;
    el.pagination.innerHTML = "";
  }

  function renderResults(filtered) {
    const info = getHomeInfo(state.home);
    const total = filtered.length;
    const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
    if (state.page > totalPages) state.page = totalPages;
    const start = (state.page - 1) * PAGE_SIZE;
    const pageItems = filtered.slice(start, start + PAGE_SIZE);

    const localCount = filtered.filter((it) => it.availability === "In Stock Locally").length;
    const otherOnly = filtered.filter((it) => it.availability === "Other Stores Only").length;
    el.resultsSummary.innerHTML =
      `<strong>${total.toLocaleString()}</strong> matches` +
      ` · <span style="color:var(--local);font-weight:600">${localCount} ${escapeHtml(info.short)}</span>` +
      ` · <span style="color:var(--other);font-weight:600">${otherOnly} Other Only</span>`;

    renderKpis(filtered);

    if (total === 0) {
      renderEmptyState();
      return;
    }

    if (state.view === "table") {
      el.resultsContainer.className = "results-table-wrap";
      el.resultsContainer.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>SKU</th>
              <th>Product</th>
              <th>Category</th>
              <th>Size</th>
              <th class="num">Price</th>
              <th>Score</th>
              <th>Availability</th>
              <th class="num">${escapeHtml(info.short)} Qty</th>
              <th class="num">Other Stores</th>
              <th class="num">$/Unit</th>
              <th class="num">Cal/Unit</th>
              <th class="num">ABV</th>
            </tr>
          </thead>
          <tbody>
            ${pageItems
              .map(
                (it) => `
              <tr data-sku="${escapeHtml(it.sku)}" tabindex="0">
                <td><code>${escapeHtml(it.sku)}</code></td>
                <td>
                  <strong>${escapeHtml(it.name)}</strong>
                  ${it.on_sale ? '<span class="badge badge-sale">Sale</span>' : ""}
                  <div class="card-sub">${escapeHtml(it.subcategory)}</div>
                </td>
                <td>${escapeHtml(it.category)}</td>
                <td class="num">${it.size_ml} ml</td>
                <td class="num"><strong>${fmtMoney(it.price)}</strong></td>
                <td>
                  ${it.critic_score !== null ? `<span class="badge badge-critic">WE ${it.critic_score.toFixed(1)}</span>` : ""}
                  ${it.web_rating ? `<span class="badge badge-web">${escapeHtml(it.web_source ? `${it.web_source} ${it.web_rating}` : it.web_rating)}</span>` : ""}
                  ${it.critic_score === null && !it.web_rating ? "—" : ""}
                </td>
                <td>${availabilityBadge(it)}</td>
                <td class="num">${it.local_qty !== null ? it.local_qty : "—"}</td>
                <td class="num">${it.other_stores !== null ? it.other_stores : "—"}</td>
                <td class="num">${formatPpuHtml(it)}</td>
                <td class="num">${formatCalHtml(it)}</td>
                <td class="num">${formatAbvHtml(it)}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`;
    } else {
      el.resultsContainer.className = "results-grid";
      el.resultsContainer.innerHTML = pageItems
        .map(
          (it) => `
        <button type="button" class="product-card" data-sku="${escapeHtml(it.sku)}">
          <div class="card-top">
            <span class="card-cat">${escapeHtml(it.category)}</span>
            <span class="card-price">${fmtMoney(it.price)}</span>
          </div>
          <div>
            <h3 class="card-name">${escapeHtml(it.name)}</h3>
            <div class="card-sub">${escapeHtml(it.subcategory)} · ${it.size_ml} ml · ${escapeHtml(it.sku)}</div>
          </div>
          <div class="card-badges">
            ${availabilityBadge(it)}
            ${it.wine_style ? `<span class="badge badge-style">${escapeHtml(it.wine_style)}</span>` : ""}
            ${it.critic_score !== null ? `<span class="badge badge-critic">WE ${it.critic_score.toFixed(1)}</span>` : ""}
            ${it.web_rating ? `<span class="badge badge-web">${escapeHtml(it.web_source ? `${it.web_source} ${it.web_rating}` : it.web_rating)}</span>` : ""}
            ${it.on_sale ? '<span class="badge badge-sale">On Sale</span>' : ""}
            <span class="badge badge-muted">${escapeHtml(it.status)}</span>
          </div>
          ${it.tasting_notes ? `<p class="card-note">${escapeHtml(it.tasting_notes)}</p>` : ""}
          ${it.other_locations ? `<div class="card-locations">Elsewhere: ${escapeHtml(it.other_locations)}</div>` : ""}
          <div class="card-metrics">
            <div class="metric"><span class="metric-label">${it.abv_verified ? "$/Unit" : "Est $/Unit"}</span><span class="metric-val">${formatPpuHtml(it)}</span></div>
            <div class="metric"><span class="metric-label">${it.cal_verified ? "Cal/Unit" : "Est Cal/Unit"}</span><span class="metric-val">${formatCalHtml(it)}</span></div>
            <div class="metric"><span class="metric-label">${it.abv_verified ? "Verified ABV" : "Est ABV"}</span><span class="metric-val">${formatAbvHtml(it)}</span></div>
          </div>
        </button>`
        )
        .join("");
    }

    el.pagination.innerHTML = `
      <button type="button" class="btn-secondary" data-page="${state.page - 1}" ${state.page <= 1 ? "disabled" : ""}>← Prev</button>
      <span class="page-info">Page ${state.page} of ${totalPages}</span>
      <button type="button" class="btn-secondary" data-page="${state.page + 1}" ${state.page >= totalPages ? "disabled" : ""}>Next →</button>`;
  }

  function render({ persist = true } = {}) {
    validatePriceRange();
    renderFacets();
    renderActiveChips();
    const filtered = sortItems(allItems.filter((it) => matchesItem(it, null)));
    renderResults(filtered);
    syncUrlFromState();
    if (persist) savePrefs();
  }

  function resetFilters({ persist = true } = {}) {
    state.home = DEFAULT_HOME;
    state.q = "";
    state.store = "All";
    state.criticMin = "";
    state.inStoreOnly = true;
    state.onSaleOnly = false;
    state.categories.clear();
    state.wineStyles.clear();
    state.subcategories.clear();
    state.sizeTiers.clear();
    state.statuses.clear();
    state.minPrice = null;
    state.maxPrice = null;
    state.sort = "price_per_unit";
    state.dir = "asc";
    state.page = 1;
    state.subcatFilter = "";
    el.subcatSearch.value = "";
    syncControlsFromState();
    recomputeHomeMetrics();
    render({ persist });
  }

  function openDrawer(sku, triggerEl) {
    const item = allItems.find((it) => it.sku === sku);
    if (!item) return;
    lastTriggerEl = triggerEl || document.activeElement;
    const info = getHomeInfo(state.home);

    el.drawerTitleWrap.innerHTML = `
      <div class="drawer-kicker">
        <span>${escapeHtml(item.category)} › ${escapeHtml(item.subcategory)}</span>
        <button type="button" class="copy-sku-btn" id="copySkuBtn" data-copy-sku="${escapeHtml(item.sku)}">SKU ${escapeHtml(item.sku)} ⧉</button>
      </div>
      <h2 class="drawer-title" id="drawerTitle">${escapeHtml(item.name)}</h2>
      <div class="card-badges">
        ${availabilityBadge(item)}
        ${item.wine_style ? `<span class="badge badge-style">${escapeHtml(item.wine_style)}</span>` : ""}
        ${item.on_sale ? '<span class="badge badge-sale">On Sale (SPA)</span>' : ""}
        <span class="badge badge-muted">${escapeHtml(item.status)}</span>
        <span class="badge badge-muted">${item.size_ml} ml</span>
      </div>`;

    const detail = storeDetails[sku];
    const stores = getStoreRowsForDetail(detail);
    let storeSectionHtml = "";
    if (stores === null) {
      storeSectionHtml = `
        <div class="local-box">
          <div>
            <strong>${escapeHtml(info.label)} — Not Yet Cached</strong>
            <div class="card-sub">Run the updater or open the official DABS page below for live stock.</div>
          </div>
          <span class="badge badge-muted">Unchecked</span>
        </div>`;
    } else {
      const localRows = stores.filter((s) => storeMatchesHome(s, state.home)).sort((a, b) => b.qty - a.qty);
      const otherRows = stores.filter((s) => !storeMatchesHome(s, state.home)).sort((a, b) => b.qty - a.qty);
      const localQty = localRows.reduce((acc, s) => acc + s.qty, 0);

      const renderStoreTable = (rows) => {
        if (!rows.length) return `<p class="card-sub">None in stock.</p>`;
        return `
          <table class="store-table">
            <thead><tr><th>Store</th><th>City</th><th>Address</th><th class="num">Qty</th></tr></thead>
            <tbody>
              ${rows
                .map(
                  (r) =>
                    `<tr><td>${escapeHtml(r.name)}</td><td>${escapeHtml(r.city)}</td><td>${escapeHtml(r.address)}</td><td class="num"><strong>${r.qty}</strong></td></tr>`
                )
                .join("")}
            </tbody>
          </table>`;
      };

      storeSectionHtml = `
        <div class="local-box ${localQty > 0 ? "in-stock" : "out-of-stock"}">
          <div>
            <strong>${escapeHtml(info.label)}</strong>
            <div class="card-sub">${localQty > 0 ? `${localRows.length} store${localRows.length === 1 ? "" : "s"} in stock` : "Out of stock locally"} · Checked ${escapeHtml(fmtDate(detail.fetched_at))}</div>
          </div>
          <span class="local-qty-big">${localQty}</span>
        </div>
        <div class="card-sub" style="margin-top:8px">
          Warehouse: <strong>${detail.warehouse_qty ?? 0}</strong> · On Order: <strong>${detail.on_order_qty ?? 0}</strong>
        </div>
        <div style="margin-top:12px">
          <h4>${escapeHtml(info.label)} Stores (${localRows.length})</h4>
          ${renderStoreTable(localRows)}
        </div>
        <div style="margin-top:12px">
          <h4>Other Utah Stores (${otherRows.length})</h4>
          ${renderStoreTable(otherRows)}
        </div>`;
    }

    const extLinks = buildExternalLinks(item);
    el.drawerBody.innerHTML = `
      <div class="drawer-price-row">
        <span class="drawer-price">${fmtMoney(item.price)}</span>
        <span class="card-sub">Vendor: ${escapeHtml(item.vendor)}</span>
      </div>
      <div class="metric-strip">
        <div class="metric-box"><span class="metric-label">${item.abv_verified ? "Verified ABV" : "Est ABV"}</span><span class="metric-val">${formatAbvHtml(item)}</span></div>
        <div class="metric-box"><span class="metric-label">${item.abv_verified ? "Units" : "Est Units"}</span><span class="metric-val">${formatUnitsHtml(item)}</span></div>
        <div class="metric-box"><span class="metric-label">${item.cal_verified ? "Cal/Unit" : "Est Cal/Unit"}</span><span class="metric-val">${formatCalHtml(item)}</span></div>
        <div class="metric-box"><span class="metric-label">${item.abv_verified ? "$/Unit" : "Est $/Unit"}</span><span class="metric-val">${formatPpuHtml(item)}</span></div>
      </div>
      ${
        item.abv_verified && item.cal_verified
          ? `<div class="estimate-callout is-verified"><strong>✓ Verified ABV</strong> (${escapeHtml(item.abv_source === "Iowa ABD" ? "Iowa ABD · NABCA CSC" : item.abv_source)}) &amp; <strong>✓ Verified calories</strong> (exact zero-carb spirit math or grounded nutrition label). Units and $/Unit are calculated from verified ABV.</div>`
          : item.abv_verified
            ? `<div class="estimate-callout"><strong>✓ Verified ABV</strong> (${escapeHtml(item.abv_source === "Iowa ABD" ? "Iowa ABD · NABCA CSC" : item.abv_source)}) — Units &amp; $/Unit are calculated from verified ABV. <strong>~ Estimate:</strong> Calories use a USDA SR Legacy subcategory carb/sugar baseline (Utah DABS does not publish nutrition facts).</div>`
            : `<div class="estimate-callout"><strong>~ Estimate:</strong> ABV, Units, Cal/Unit, and $/Unit are estimates from category ABV defaults and USDA SR Legacy subcategory baselines — Utah DABS does not publish per-SKU ABV or calorie facts.</div>`
      }
      ${
        item.web_rating || item.web_note || item.web_url || item.abv_verified
          ? `<div class="drawer-section">
              <h4>Web Grounding (Keenable)</h4>
              <div class="web-grounding-card">
                <div class="web-grounding-top">
                  <div class="web-rating-big">${escapeHtml(item.web_rating || (item.abv_verified ? `${item.abv}% ABV ✓` : "Grounded"))}</div>
                  ${item.web_source ? `<span class="badge badge-web">${escapeHtml(item.web_source)}</span>` : ""}
                </div>
                ${item.web_note ? `<p class="web-grounding-note">${escapeHtml(item.web_note)}</p>` : ""}
                ${item.web_url ? `<a class="web-grounding-link" href="${escapeHtml(item.web_url)}" target="_blank" rel="noopener noreferrer">Open source review ↗</a>` : ""}
              </div>
            </div>`
          : ""
      }
      ${
        item.critic_score !== null
          ? `<div class="drawer-section">
              <h4>Wine Enthusiast Critic Score</h4>
              <div class="critic-card">
                <div class="critic-card-top">
                  <div class="critic-score-big">${item.critic_score.toFixed(1)} <span>/ 100</span></div>
                  <span class="critic-meta">Avg across ${item.critic_reviews ?? 1} historic review${item.critic_reviews === 1 ? "" : "s"}</span>
                </div>
                <div class="critic-meta"><strong>${escapeHtml(item.critic_match)}</strong>${item.critic_region ? ` · ${escapeHtml(item.critic_region)}` : ""}</div>
                ${item.critic_note ? `<p class="critic-note">“${escapeHtml(item.critic_note)}${item.critic_note.length >= 255 ? "…" : ""}”</p>` : ""}
              </div>
            </div>`
          : ""
      }
      ${
        item.tasting_notes
          ? `<div class="drawer-section"><h4>Official DABS Tasting Notes</h4><blockquote class="tasting-quote">${escapeHtml(item.tasting_notes)}</blockquote></div>`
          : ""
      }
      <div class="drawer-section">
        <h4>${escapeHtml(info.label)} vs. Other Utah Stores</h4>
        ${storeSectionHtml}
      </div>
      <div class="drawer-section">
        <h4>External Scores &amp; Reviews</h4>
        <div class="ext-links">
          ${extLinks
            .map(
              (l) => `
            <a class="ext-link-card" href="${escapeHtml(l.url)}" target="_blank" rel="noopener noreferrer">
              <span class="ext-link-name">${escapeHtml(l.name)} ↗</span>
              <span class="ext-link-desc">${escapeHtml(l.desc)}</span>
            </a>`
            )
            .join("")}
        </div>
      </div>`;

    const copyBtn = document.getElementById("copySkuBtn");
    if (copyBtn) {
      copyBtn.addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(item.sku);
          showToast(`Copied SKU ${item.sku}`);
        } catch {
          showToast(`SKU: ${item.sku}`);
        }
      });
    }

    el.drawerBackdrop.hidden = false;
    el.detailDrawer.classList.add("open");
    el.detailDrawer.setAttribute("aria-hidden", "false");
    el.closeDrawerBtn.focus();
  }

  function closeDrawer() {
    if (!el.detailDrawer.classList.contains("open")) return;
    el.detailDrawer.classList.remove("open");
    el.detailDrawer.setAttribute("aria-hidden", "true");
    el.drawerBackdrop.hidden = true;
    if (lastTriggerEl && typeof lastTriggerEl.focus === "function") {
      lastTriggerEl.focus();
    }
  }

  // --- Resilient network fetch & schema validation ---
  async function fetchCatalogWithRetry(url, retries = 2, timeoutMs = 15000) {
    let lastErr = null;
    for (let attempt = 0; attempt <= retries; attempt++) {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), timeoutMs);
      try {
        const res = await fetch(url, { signal: controller.signal, cache: "no-cache" });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return await res.json();
      } catch (err) {
        lastErr = err.name === "AbortError" ? new Error("Request timed out") : err;
        if (attempt < retries) {
          await new Promise((r) => setTimeout(r, 600 * (attempt + 1)));
        }
      } finally {
        clearTimeout(timer);
      }
    }
    throw lastErr;
  }

  function validateAndUnpackCatalog(raw) {
    if (!raw || typeof raw !== "object" || !Array.isArray(raw.columns) || !Array.isArray(raw.rows)) {
      throw new Error("Invalid catalog.json structure (missing columns/rows).");
    }
    const cols = raw.columns;
    const items = [];
    let skipped = 0;
    for (const row of raw.rows) {
      if (!Array.isArray(row) || row.length !== cols.length) {
        skipped++;
        continue;
      }
      const obj = {};
      for (let i = 0; i < cols.length; i++) obj[cols[i]] = row[i];
      const price = Number(obj.price);
      const sizeMl = Number(obj.size_ml);
      if (!obj.sku || !obj.name || !Number.isFinite(price) || !Number.isFinite(sizeMl) || sizeMl <= 0) {
        skipped++;
        continue;
      }
      obj.sku = String(obj.sku);
      obj.name = String(obj.name);
      obj.category = String(obj.category || "Other");
      obj.subcategory = String(obj.subcategory || "");
      obj.vendor = String(obj.vendor || "");
      obj.status = String(obj.status || "Unknown");
      obj.size_tier = String(obj.size_tier || "Standard (700–750ml)");
      obj.on_sale = Boolean(obj.on_sale);
      obj.price = price;
      obj.size_ml = sizeMl;
      obj.abv = Number.isFinite(Number(obj.abv)) ? Number(obj.abv) : 0;
      obj.units = Number.isFinite(Number(obj.units)) ? Number(obj.units) : 0;
      obj.cal_per_unit = Number.isFinite(Number(obj.cal_per_unit)) ? Number(obj.cal_per_unit) : 0;
      obj.price_per_unit = Number.isFinite(Number(obj.price_per_unit)) ? Number(obj.price_per_unit) : 0;
      obj.tasting_notes = String(obj.tasting_notes || "");
      obj.other_locations = String(obj.other_locations || "");
      obj.critic_score = obj.critic_score !== null && obj.critic_score !== undefined && Number.isFinite(Number(obj.critic_score)) ? Number(obj.critic_score) : null;
      obj.critic_reviews = obj.critic_reviews !== null && obj.critic_reviews !== undefined && Number.isFinite(Number(obj.critic_reviews)) ? Number(obj.critic_reviews) : null;
      obj.critic_match = String(obj.critic_match || "");
      obj.critic_region = String(obj.critic_region || "");
      obj.critic_note = String(obj.critic_note || "");
      obj.abv_verified = Boolean(obj.abv_verified);
      obj.abv_source = String(obj.abv_source || "");
      obj.cal_verified = Boolean(obj.cal_verified);
      obj.wine_style = String(obj.wine_style || "");
      obj.web_rating = String(obj.web_rating || "");
      obj.web_source = String(obj.web_source || "");
      obj.web_url = safeHttpUrl(obj.web_url);
      obj.web_note = String(obj.web_note || "");
      let normScore = obj.critic_score;
      if (normScore === null && obj.web_rating) {
        const m = String(obj.web_rating).match(/^(\d+(?:\.\d+)?)\s*\/\s*(100|10|5)$/);
        if (m) {
          const val = Number(m[1]);
          const denom = Number(m[2]);
          if (Number.isFinite(val) && denom > 0) normScore = Math.round((val / denom) * 1000) / 10;
        }
      }
      obj._norm_score = normScore;
      obj._search = `${obj.name} ${obj.sku} ${obj.subcategory} ${obj.vendor} ${obj.tasting_notes} ${obj.critic_match} ${obj.critic_region} ${obj.abv_source} ${obj.wine_style} ${obj.web_source} ${obj.web_note}`.toLowerCase();
      items.push(obj);
    }
    if (items.length === 0) {
      throw new Error("Catalog loaded with 0 valid product rows.");
    }
    return { items, skipped };
  }

  function showFatalRuntimeError(label, err) {
    const detail = err && err.message ? err.message : String(err || "Unexpected runtime error");
    console.error(`[Utah DABS Explorer] ${label}:`, err);
    if (!el.dataWarningBanner) return;
    el.metaPill.classList.add("has-warning");
    el.dataWarningBanner.classList.add("is-error");
    el.dataWarningBanner.hidden = false;
    el.dataWarningBanner.innerHTML =
      `<strong>${escapeHtml(label)}:</strong> ${escapeHtml(detail)} — check browser console for details.`;
  }

  function renderWarnings() {
    if (!loadWarnings.length) {
      el.dataWarningBanner.classList.remove("is-error");
      el.dataWarningBanner.hidden = true;
      el.metaPill.classList.remove("has-warning");
      return;
    }
    el.metaPill.classList.add("has-warning");
    el.dataWarningBanner.classList.remove("is-error");
    el.dataWarningBanner.hidden = false;
    el.dataWarningBanner.innerHTML =
      `<strong>Data notice (${loadWarnings.length}):</strong> ` +
      loadWarnings.map((w) => escapeHtml(w)).join(" · ");
  }

  function bindEvents() {
    el.homeSelect.addEventListener("change", () => {
      state.home = el.homeSelect.value;
      state.page = 1;
      recomputeHomeMetrics();
      render();
      showToast(`Home set to ${getHomeInfo(state.home).label}`);
    });

    el.kpiLocalBtn.addEventListener("click", () => {
      state.store = state.store === "In Stock Locally" ? "All" : "In Stock Locally";
      state.page = 1;
      render();
    });

    el.kpiSaleBtn.addEventListener("click", () => {
      state.onSaleOnly = !state.onSaleOnly;
      el.onSaleToggle.checked = state.onSaleOnly;
      state.page = 1;
      render();
    });

    el.shareViewBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(location.href);
        showToast("Shareable view link copied!");
      } catch {
        showToast("Copy URL from your browser address bar");
      }
    });

    let searchTimer = null;
    el.searchInput.addEventListener("input", () => {
      el.clearSearchBtn.hidden = !el.searchInput.value;
      clearTimeout(searchTimer);
      searchTimer = setTimeout(() => {
        state.q = el.searchInput.value.trim();
        state.page = 1;
        render({ persist: false });
      }, 120);
    });

    el.clearSearchBtn.addEventListener("click", () => {
      el.searchInput.value = "";
      el.clearSearchBtn.hidden = true;
      state.q = "";
      state.page = 1;
      render({ persist: false });
      el.searchInput.focus();
    });

    document.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.store = btn.dataset.quickStore;
        state.page = 1;
        render();
      });
    });

    el.storeFacetList.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-store]");
      if (!btn) return;
      state.store = btn.dataset.store;
      state.page = 1;
      render();
    });

    el.criticFacetList.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-critic]");
      if (!btn) return;
      state.criticMin = btn.dataset.critic;
      state.page = 1;
      render();
    });

    el.onSaleToggle.addEventListener("change", () => {
      state.onSaleOnly = el.onSaleToggle.checked;
      state.page = 1;
      render();
    });

    el.inStoreToggle.addEventListener("change", () => {
      state.inStoreOnly = el.inStoreToggle.checked;
      state.page = 1;
      render();
    });

    const wireMulti = (container, attr, setObj, clearSubs) => {
      container.addEventListener("change", (e) => {
        const input = e.target.closest(`input[data-${attr}]`);
        if (!input) return;
        const val = input.getAttribute(`data-${attr}`);
        if (input.checked) setObj.add(val);
        else setObj.delete(val);
        if (clearSubs) state.subcategories.clear();
        state.page = 1;
        render();
      });
    };
    wireMulti(el.categoryFacetList, "cat", state.categories, true);
    wireMulti(el.wineStyleFacetList, "wstyle", state.wineStyles, false);
    wireMulti(el.subcategoryFacetList, "sub", state.subcategories, false);
    wireMulti(el.sizeTierFacetList, "size", state.sizeTiers, false);
    wireMulti(el.statusFacetList, "status", state.statuses, false);

    el.subcatSearch.addEventListener("input", () => {
      state.subcatFilter = el.subcatSearch.value.trim();
      renderFacets();
    });

    el.pricePresets.addEventListener("click", (e) => {
      const chip = e.target.closest(".preset-chip");
      if (!chip) return;
      const cMin = chip.dataset.min === "" ? null : Number(chip.dataset.min);
      const cMax = chip.dataset.max === "" ? null : Number(chip.dataset.max);
      if (state.minPrice === cMin && state.maxPrice === cMax) {
        state.minPrice = null;
        state.maxPrice = null;
      } else {
        state.minPrice = cMin;
        state.maxPrice = cMax;
      }
      el.minPriceInput.value = state.minPrice ?? "";
      el.maxPriceInput.value = state.maxPrice ?? "";
      state.page = 1;
      render();
    });

    const onRangeInput = () => {
      state.minPrice = parseNullablePrice(el.minPriceInput.value);
      state.maxPrice = parseNullablePrice(el.maxPriceInput.value);
      if (el.minPriceInput.value !== "" && state.minPrice === null) el.minPriceInput.value = "";
      if (el.maxPriceInput.value !== "" && state.maxPrice === null) el.maxPriceInput.value = "";
      state.page = 1;
      render();
    };
    el.minPriceInput.addEventListener("change", onRangeInput);
    el.maxPriceInput.addEventListener("change", onRangeInput);

    el.activeChips.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-clear-chip]");
      if (!btn) return;
      const key = btn.dataset.clearChip;
      const val = btn.dataset.clearVal;
      if (key === "home") {
        state.home = DEFAULT_HOME;
        el.homeSelect.value = DEFAULT_HOME;
        recomputeHomeMetrics();
      } else if (key === "q") {
        state.q = "";
        el.searchInput.value = "";
        el.clearSearchBtn.hidden = true;
      } else if (key === "store") state.store = "All";
      else if (key === "critic") state.criticMin = "";
      else if (key === "onSaleOnly") {
        state.onSaleOnly = false;
        el.onSaleToggle.checked = false;
      } else if (key === "inStoreOnly") {
        state.inStoreOnly = true;
        el.inStoreToggle.checked = true;
      } else if (key === "cat") state.categories.delete(val);
      else if (key === "wstyle") state.wineStyles.delete(val);
      else if (key === "sub") state.subcategories.delete(val);
      else if (key === "size") state.sizeTiers.delete(val);
      else if (key === "status") state.statuses.delete(val);
      else if (key === "price") {
        state.minPrice = null;
        state.maxPrice = null;
        el.minPriceInput.value = "";
        el.maxPriceInput.value = "";
      }
      state.page = 1;
      render();
    });

    el.sortSelect.addEventListener("change", () => {
      state.sort = el.sortSelect.value;
      state.dir = state.sort === "local_qty" || state.sort === "other_stores" || state.sort === "critic_score" ? "desc" : "asc";
      el.sortDirBtn.textContent = state.dir === "asc" ? "↑ Asc" : "↓ Desc";
      state.page = 1;
      render();
    });

    el.sortDirBtn.addEventListener("click", () => {
      state.dir = state.dir === "asc" ? "desc" : "asc";
      el.sortDirBtn.textContent = state.dir === "asc" ? "↑ Asc" : "↓ Desc";
      state.page = 1;
      render();
    });

    const setView = (v) => {
      state.view = v;
      el.viewCardsBtn.classList.toggle("active", v === "cards");
      el.viewTableBtn.classList.toggle("active", v === "table");
      render();
    };
    el.viewCardsBtn.addEventListener("click", () => setView("cards"));
    el.viewTableBtn.addEventListener("click", () => setView("table"));

    el.resultsContainer.addEventListener("click", (e) => {
      const actionBtn = e.target.closest("[data-empty-action]");
      if (actionBtn) {
        const act = actionBtn.dataset.emptyAction;
        if (act === "swapPrice") {
          const tmp = state.minPrice;
          state.minPrice = state.maxPrice;
          state.maxPrice = tmp;
          el.minPriceInput.value = state.minPrice ?? "";
          el.maxPriceInput.value = state.maxPrice ?? "";
        } else if (act === "allStores") state.store = "All";
        else if (act === "clearSearch") {
          state.q = "";
          el.searchInput.value = "";
          el.clearSearchBtn.hidden = true;
        } else if (act === "clearSale") {
          state.onSaleOnly = false;
          el.onSaleToggle.checked = false;
        } else if (act === "reset") {
          resetFilters();
          return;
        }
        state.page = 1;
        render();
        return;
      }
      if (e.target.closest("#retryLoadBtn")) {
        loadCatalog();
        return;
      }
      const target = e.target.closest("[data-sku]");
      if (target) openDrawer(target.dataset.sku, target);
    });

    el.resultsContainer.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        const tr = e.target.closest("tr[data-sku]");
        if (tr) {
          e.preventDefault();
          openDrawer(tr.dataset.sku, tr);
        }
      }
    });

    el.pagination.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-page]");
      if (!btn || btn.disabled) return;
      state.page = Number(btn.dataset.page);
      render({ persist: false });
      window.scrollTo({ top: 0, behavior: "smooth" });
    });

    el.resetFiltersBtn.addEventListener("click", () => {
      resetFilters();
      showToast("Filters reset to Salt Lake default");
    });

    el.clearCookieBtn.addEventListener("click", () => {
      resetFilters({ persist: false });
      clearAllSavedPrefs();
      showToast("Saved preferences cleared");
    });

    el.closeDrawerBtn.addEventListener("click", closeDrawer);
    el.drawerBackdrop.addEventListener("click", closeDrawer);

    el.openSidebarBtn.addEventListener("click", () => {
      el.sidebar.classList.add("open");
      el.sidebarBackdrop.classList.add("open");
    });
    const closeSidebar = () => {
      el.sidebar.classList.remove("open");
      el.sidebarBackdrop.classList.remove("open");
    };
    el.closeSidebarBtn.addEventListener("click", closeSidebar);
    el.sidebarBackdrop.addEventListener("click", closeSidebar);

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        closeDrawer();
        closeSidebar();
      } else if (e.key === "Tab" && el.detailDrawer.classList.contains("open")) {
        const focusables = [...el.detailDrawer.querySelectorAll('a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])')];
        if (!focusables.length) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      } else if (
        e.key === "/" &&
        document.activeElement.tagName !== "INPUT" &&
        document.activeElement.tagName !== "TEXTAREA" &&
        document.activeElement.tagName !== "SELECT"
      ) {
        e.preventDefault();
        el.searchInput.focus();
      }
    });
  }

  async function loadCatalog() {
    el.metaPill.textContent = "Loading catalog…";
    el.resultsSummary.textContent = "Loading catalog…";
    el.resultsContainer.className = "results-grid";
    el.resultsContainer.innerHTML = `<div class="skeleton-card"></div>`.repeat(6);

    try {
      const raw = await fetchCatalogWithRetry("./data/catalog.json");
      const { items, skipped } = validateAndUnpackCatalog(raw);
      allItems = items;
      storeDetails = raw.store_details && typeof raw.store_details === "object" ? raw.store_details : {};
      const meta = raw.meta && typeof raw.meta === "object" ? raw.meta : {};

      loadWarnings = Array.isArray(meta.warnings) ? meta.warnings.slice() : [];
      if (skipped > 0) loadWarnings.push(`Skipped ${skipped} malformed product row(s).`);

      regions = Array.isArray(meta.regions) && meta.regions.length ? meta.regions : FALLBACK_REGIONS;
      regionById = new Map(regions.map((r) => [r.id, r]));

      const storeMap = new Map();
      const registerStore = (s) => {
        if (!s || !s.store) return;
        const sid = String(s.store).trim();
        if (!storeMap.has(sid)) {
          storeMap.set(sid, {
            store: sid,
            name: String(s.name || "").trim(),
            address: String(s.address || "").trim(),
            city: titleCaseCity(s.city || ""),
          });
        }
      };
      if (Array.isArray(meta.stores)) meta.stores.forEach(registerStore);
      for (const det of Object.values(storeDetails)) {
        for (const s of det?.stores || []) registerStore(s);
      }
      allStoresList = [...storeMap.values()].sort(
        (a, b) =>
          a.city.localeCompare(b.city) ||
          (parseInt(a.store, 10) || 999999) - (parseInt(b.store, 10) || 999999) ||
          a.store.localeCompare(b.store)
      );
      storeDirectoryById = new Map(allStoresList.map((s) => [s.store, s]));

      sanitizeStateAgainstCatalog();
      populateHomeSelect();
      syncControlsFromState();
      recomputeHomeMetrics();
      updateCookieNote();
      renderWarnings();

      const verifiedAbvCount = Number(meta.verified_abv_skus) || allItems.filter((it) => it.abv_verified).length;
      el.metaPill.textContent =
        `${meta.source_filename || "Utah DABS"} · ` +
        `${allItems.length.toLocaleString()} items · ` +
        `${Object.keys(storeDetails).length} checked` +
        (verifiedAbvCount > 0 ? ` · ${verifiedAbvCount.toLocaleString()} ABV✓` : "");
      el.metaPill.title = `Generated ${fmtDate(meta.generated_at)} (store cache TTL ${meta.cache_ttl_hours || 12}h)`;

      render({ persist: false });
    } catch (err) {
      el.metaPill.textContent = "Catalog unavailable";
      el.metaPill.classList.add("has-warning");
      el.resultsSummary.textContent = "Could not load catalog data";
      el.resultsContainer.className = "results-grid";
      el.resultsContainer.innerHTML = `
        <div class="empty-state error-state">
          <h3>Unable to load the Utah DABS catalog</h3>
          <p>${escapeHtml(err.message || "Network or parsing error")} — please check your connection and try again.</p>
          <div class="empty-actions">
            <button type="button" class="btn-secondary" id="retryLoadBtn">Retry</button>
          </div>
        </div>`;
      el.pagination.innerHTML = "";
    }
  }

  function init() {
    window.addEventListener("error", (ev) => {
      showFatalRuntimeError("Runtime error", ev.error || ev.message);
    });
    window.addEventListener("unhandledrejection", (ev) => {
      showFatalRuntimeError("Unexpected error", ev.reason);
    });
    applyPrefsObject(readSavedPrefs());
    loadUrlOverrides();
    bindEvents();
    loadCatalog();
  }

  init();
})();
