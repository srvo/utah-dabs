import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import update_catalog as uc  # noqa: E402


def test_clean_product_name_and_truncated_sizes():
    assert uc.clean_product_name("BILLECART-SALMON BRUT RSV 750m", 750, "SPARKLING WINE") == (
        "Billecart-Salmon Brut Reserve"
    )
    assert uc.clean_product_name("DOM HUET VOUVRAY SEC 75", 750, "FRENCH WHITE") == (
        "Domaine Huet Vouvray Sec"
    )
    assert uc.clean_product_name("CHATEAU MARGAUX '22 7", 750, "FRENCH RED") == (
        "Chateau Margaux 2022"
    )
    # Must preserve 4-digit vintage years
    assert uc.clean_product_name("NICKEL & NICKEL CAB SAUV 2023", 750, "RED VARIETAL - CABERNET") == (
        "Nickel & Nickel Cabernet Sauvignon 2023"
    )
    # Context-aware reserve expansion
    assert "Reserva" in uc.clean_product_name("RIOJA RSV", 750, "SPANISH RED - RIOJA")
    assert "Riserva" in uc.clean_product_name("CHIANTI RSV", 750, "ITALIAN RED - CHIANTI")
    assert "Reserve" in uc.clean_product_name("NAPA RSV", 750, "DOMESTIC RED")
    # Acronyms & gift pack wording
    assert "IPA" in uc.clean_product_name("FOUNDERS ALL DAY IPA 355ml", 355, "ALE - PALE")
    assert "VSOP" in uc.clean_product_name("HENNESSY VSOP W/ GLSS 750ml", 750, "BRANDY - COGNAC")
    assert "w/ Glasses" in uc.clean_product_name("HENNESSY VSOP W/ GLSS 750ml", 750, "BRANDY - COGNAC")


def test_taxonomy_classification_covers_core_categories():
    unmapped = []
    assert uc.classify_taxonomy("SPIRITS", "WHISKEY", "WHISKEY - BOURBON", unmapped) == "Spirits"
    assert uc.classify_taxonomy("WINE - RED TABLE", "DOMESTIC", "RED VARIETAL - CABERNET", unmapped) == "Wine"
    assert uc.classify_taxonomy("WINE - DESSERT, APERITIF, & LATE HARVEST", "PORT", "PORT - TAWNY", unmapped) == "Dessert & Fortified Wine"
    assert uc.classify_taxonomy("WINE - FRUIT, CIDER, AND SAKE", "SAKE", "SAKE - IMPORTED", unmapped) == "Sake"
    assert uc.classify_taxonomy("WINE - FRUIT, CIDER, AND SAKE", "CIDER", "CIDER - BASIC", unmapped) == "Cider & Fruit Wine"
    assert uc.classify_taxonomy("BEER", "ALE", "ALE - PALE", unmapped) == "Beer"
    assert uc.classify_taxonomy("LIQUEURS - SCHNAPPS - PREMIXED", "LIQUEURS", "LIQUEURS - CREAM", unmapped) == "Cream Liqueurs"
    assert uc.classify_taxonomy("LIQUEURS - SCHNAPPS - PREMIXED", "LIQUEURS", "LIQUEURS - COFFEE", unmapped) == "Liqueurs & Schnapps"
    assert uc.classify_taxonomy("FLAVORED MALT BEVERAGES - R", "FMB", "FLAVORED MALT BEVERAGES", unmapped) == "Premixed / FMB"
    assert uc.classify_taxonomy("GIFT & SPECIAL ORDER - Y", "SPECIAL", "SPECIAL ORDERS - DSD", unmapped) == "Special Order DSD"
    assert unmapped == []
    assert uc.classify_taxonomy("UNKNOWN", "UNKNOWN", "UNKNOWN", unmapped) == "Other"
    assert len(unmapped) == 1


def test_wine_style_mineral_precision():
    # Accepted mineral & saline classics
    mineral_cases = [
        ("WHITE - BURGUNDY", "WINE - WHITE TABLE", "William Fevre Chablis 2023", "", "Chablis, France", ""),
        ("FRENCH WHITE - BORDEAUX & LOIRE", "WINE - WHITE TABLE", "Pascal Jolivet Sancerre", "", "Sancerre, France", ""),
        ("GREEK WHITE", "WINE - WHITE TABLE", "Santo Assyrtiko White 2023", "", "Santorini, Greece", ""),
        ("ITALIAN WHITE - MISC DOC", "WINE - WHITE TABLE", "Pieropan Soave Classico", "", "Soave Classico, Italy", ""),
        ("SPANISH WHITE", "WINE - WHITE TABLE", "Burgans Albarino", "", "Rias Baixas, Spain", ""),
        ("FRENCH WHITE - VARIETAL", "WINE - WHITE TABLE", "Domaine Geraudrie Muscadet Granite", "", "", ""),
        ("FRENCH WHITE - MISC", "WINE - WHITE TABLE", "Pomerols Picpoul Pinet", "", "", ""),
        ("AUSTRIAN WHITE", "WINE - WHITE TABLE", "Schloss Gobelsburg Gruner Veltliner 2025", "", "Kamptal, Austria", ""),
        ("AUSTRALIAN WHITE", "WINE - WHITE TABLE", "Pewsey Vale Riesling", "", "", ""),
        ("FRENCH WHITE - ALSACE", "WINE - WHITE TABLE", "Trimbach Riesling", "", "Alsace, France", ""),
        ("FRENCH WHITE - BORDEAUX & LOIRE", "WINE - WHITE TABLE", "Domaine Huet Vouvray Sec Le Haut-Lieu", "", "Vouvray, France", ""),
        ("WHITE VARIETAL - SAUVIGNON BLANC", "WINE - WHITE TABLE", "Crisp Coastal Blanc", "", "", "Zippy saline finish and wet stone."),
    ]
    for sub, div, name, match, reg, note in mineral_cases:
        assert uc.classify_wine_style("Wine", sub, div, name, match, reg, note) == "White · Mineral & Saline", (
            f"Expected mineral white for {name}"
        )

    # Explicitly rejected from White · Mineral & Saline
    assert uc.classify_wine_style("Wine", "WHITE GENERIC - CHABLIS", "WINE - WHITE TABLE", "Livingston Cellars Chablis Blanc") != "White · Mineral & Saline"
    assert uc.classify_wine_style("Wine", "FRENCH WHITE - BORDEAUX & LOIRE", "WINE - WHITE TABLE", "Domaine Huet Vouvray Demi-Sec Le Mont", "", "Vouvray, France", "chalk terroir") == "White · Off-Dry & Sweet"
    assert uc.classify_wine_style("Wine", "WHITE VARIETAL - CHARDONNAY", "WINE - WHITE TABLE", "Shafer Chardonnay Carneros Reserve", "", "Carneros, US", "minerality") == "White · Rich & Oaked"
    assert uc.classify_wine_style("Wine", "RED VARIETAL - CABERNET", "WINE - RED TABLE", "Nickel & Nickel Cabernet Quicksilver") == "Red · Bold & Structured"
    assert uc.classify_wine_style("Wine", "ROSE WINE - IMPORTED", "WINE - BLUSH & ROSE", "Whispering Angel Rose") == "Rosé & Blush"
    assert uc.classify_wine_style("Wine", "SPARKLING WINE - PROSECCO", "WINE - CHAMPAGNE & SPARKLING", "La Marca Prosecco") == "Sparkling"
    assert uc.classify_wine_style("Dessert & Fortified Wine", "PORT - TAWNY", "WINE - DESSERT, APERITIF, & LATE HARVEST", "Taylor Fladgate 10yr Tawny") == "Dessert & Fortified"
    assert uc.classify_wine_style("Spirits", "WHISKEY - BOURBON", "SPIRITS", "Woodford Reserve") == ""


def test_we_color_separation():
    assert uc._infer_we_color("Champagne Blend", "Brut Reserve", "Billecart-Salmon Brut Reserve NV") == "Sparkling"
    assert uc._infer_we_color("Champagne Blend", "Brut Rosé", "Billecart-Salmon Brut Rosé NV") == "Sparkling Rosé"
    assert uc._dabs_hints("SPARKLING WINE - BLANC DE NOIRS & ROSE", "WINE - CHAMPAGNE & SPARKLING")[1] == "Sparkling Rosé"
    assert uc._dabs_hints("SPARKLING WINE - FRENCH & CHAMPAGNE", "WINE - CHAMPAGNE & SPARKLING")[1] == "Sparkling"


def test_iowa_abd_three_guards():
    # Name token matching handles punctuation/initials/compounds while catching CSC reuse
    assert uc._iowa_names_match("Jefferson's Reserve Bourbon", "Jeffersons Reserve")
    assert uc._iowa_names_match("Grant's Family Reserve Scotch", "Grants Blended Scotch")
    assert uc._iowa_names_match("Tin Cup Bourbon", "Tincup Bourbon Whiskey")
    assert uc._iowa_names_match("Michter's Us 1 Whiskey Unblended", "Michters US*1 American Whiskey")
    assert uc._iowa_names_match("Dusse Cognac XO", "D'usse XO")
    assert uc._iowa_names_match("E&J Special Reserve VS", "E & J VS Round")
    assert uc._iowa_names_match("B & B Domaine Liqueur France", "B&B DOM")
    assert uc._iowa_names_match("Uv Silver Vodka", "UV Vodka PET")
    assert uc._iowa_names_match("99 Rootbeer", "99 Root Beer")
    assert not uc._iowa_names_match("Black Feather American Rye", "Soda Jerk Root Beer Shot Mini")
    # 2-letter prefix collision must be rejected
    assert not uc._iowa_names_match("Camarena Tequila", "Captain Morgan")
    assert not uc._iowa_names_match("Bacardi Superior", "Basil Hayden")

    # Straight-spirit guard catches regular classes AND gift sets/special orders
    assert uc._is_straight_unflavored_spirit("Spirits", "GIN - DRY", "Drumshanbo Gunpowder Gin")
    assert uc._is_straight_unflavored_spirit("Spirits", "GIFT SETS - SPIRITS", "Cazadores Reposado w/ Shot Glasses")
    assert uc._is_straight_unflavored_spirit("Spirits", "WHISKEY - SCOTCH SINGLE MALT", "Aberlour A'bunadh Single Malt")

    # Flavored/low-proof items remain allowed
    assert not uc._is_straight_unflavored_spirit("Spirits", "RUM - SPICED AND FLAVORED", "Malibu Coconut Rum")
    assert not uc._is_straight_unflavored_spirit("Spirits", "WHISKEY - MISC IMPORTED", "Soon Hari Peach Soju")
    assert not uc._is_straight_unflavored_spirit("Spirits", "BRANDY - BASIC", "Buzzballz Biggies Chocolate Tease")
    assert not uc._is_straight_unflavored_spirit("Spirits", "SPIRIT OFFER", "Christian Brothers Holiday Nog")


def test_usda_calorie_calibration():
    assert uc.estimate_non_alc_kcal_100ml("Spirits", "WHISKEY - BOURBON", "SPIRITS", "Woodford Reserve") == (0.0, True)
    assert uc.estimate_non_alc_kcal_100ml("Spirits", "RUM - SPICED AND FLAVORED", "SPIRITS", "Malibu Coconut Rum") == (35.0, False)
    assert uc.estimate_non_alc_kcal_100ml("Spirits", "WHISKEY - MISC IMPORTED", "SPIRITS", "Saero Zero Sugar Soju") == (0.0, False)

    light_beer, _ = uc.estimate_non_alc_kcal_100ml("Beer", "DOMESTIC BEER", "BEER", "Michelob Ultra")
    craft_beer, _ = uc.estimate_non_alc_kcal_100ml("Beer", "ALE - HEAVY, PORTER, STOUT", "BEER", "Founders Breakfast Stout")
    assert light_beer < craft_beer

    dry_white, _ = uc.estimate_non_alc_kcal_100ml("Wine", "WHITE VARIETAL - SAUVIGNON BLANC", "WINE - WHITE TABLE", "Gaspard Sauvignon Blanc")
    moscato, _ = uc.estimate_non_alc_kcal_100ml("Wine", "WHITE VARIETAL - MOSCATO", "WINE - WHITE TABLE", "Asti Moscato")
    assert dry_white < moscato

    seltzer, _ = uc.estimate_non_alc_kcal_100ml("Premixed / FMB", "FLAVORED MALT BEVERAGES", "FLAVORED MALT BEVERAGES - R", "High Noon Vodka Soda")
    cream, _ = uc.estimate_non_alc_kcal_100ml("Cream Liqueurs", "LIQUEURS - CREAM", "LIQUEURS - SCHNAPPS - PREMIXED", "Baileys Original Irish Cream")
    assert seltzer < 10.0
    assert cream > 180.0


def test_keenable_extractors_and_calorie_physics():
    # Domain-aware ratings
    assert uc._extract_rating_from_result("untappd.com", "IPA - Imperial\n9% ABV\n68 IBU\n(3.75)\n2,225 Ratings") == ("3.75/5", "Untappd")
    assert uc._extract_rating_from_result("beeradvocate.com", "**3.80**/5\nrDev -2.8%") == ("3.80/5", "BeerAdvocate")
    assert uc._extract_rating_from_result("vinepair.com", "| **Rating** | **90** | Style | Gin |") == ("90/100", "VinePair")
    assert uc._extract_rating_from_result("flaviar.com", "average rating for Jack Daniel's is 8.3/10.") == ("8.3/10", "Flaviar")
    assert uc._extract_rating_from_result("beerandbrewing.com", "ABV: 8.3%IBU: 60\n98\nOverall") == ("98/100", "Beer & Brewing")
    assert uc._extract_rating_from_result("ozwinereview.com", "Score (out of 100): 94\nAlcohol %: 11.5") == ("94/100", "OzWineReview")
    assert uc._extract_rating_from_result("therealreview.com", "**Score: 92** Alcohol: 11.5%") == ("92/100", "The Real Review")
    assert uc._extract_rating_from_result("distiller.com", "Score 84") == ("84/100", "Distiller")
    assert uc._extract_rating_from_result("thedailypour.com", "Raided Score: 82") == ("82/100", "Daily Pour")
    assert uc._extract_rating_from_result("allendalewine.com", "Wine Spectator - ws93 Dense and grippy") == ("93/100", "Wine Spectator")
    # Big-box retail, Reddit & spam rating domains rejected by allowlist
    assert uc._extract_rating_from_result("target.com", "4.1 out of 5 stars with 8 reviews") == ("", "")
    assert uc._extract_rating_from_result("knowyourliquor.com", "Rated 5.00/5 by shoppers") == ("", "")
    assert uc._extract_rating_from_result("reddit.com", "Potters Crown 95/100 unbelievable") == ("", "")
    assert uc._extract_rating_from_result("sainsburys.co.uk", "4.90/5 customer rating") == ("", "")
    assert uc._extract_rating_from_result("samsclub.com", "5.00/5 stars") == ("", "")
    assert uc._extract_rating_from_result("harristeeter.com", "5/5 customer review") == ("", "")
    assert uc._extract_rating_from_result("empirewine.com", "4.00/5 rating") == ("", "")
    # Explicit named critic quotes remain allowed on merchant pages
    assert uc._extract_rating_from_result("brix26.com", "95 Points James Suckling") == ("95/100", "James Suckling")

    # Markdown cleanup in excerpts
    clean = uc._plain_excerpt("### Beefeater\n| **Rating** | **90** |\n|---|---|\n| ABV | 44% |")
    assert "#" not in clean and "**" not in clean and "---" not in clean and "|" not in clean

    # Serving-normalized calories + ethanol physics floor/ceiling
    # 95 cal per 12 oz (~354.88 ml) at 4.2% ABV -> ~26.8 kcal/100ml (above ~23 kcal ethanol floor)
    kcal_100 = uc._extract_kcal_per_100ml("Only 95 calories per 12 oz can", 4.2, "Beer", 355)
    assert kcal_100 is not None and 25.0 <= kcal_100 <= 29.0
    # Reject physically impossible calories (below ethanol floor)
    assert uc._extract_kcal_per_100ml("50 calories per 12 oz can", 9.0, "Beer", 355) is None
    # Per 5 oz wine
    w_kcal = uc._extract_kcal_per_100ml("125 calories per 5 oz serving", 13.5, "Wine", 750)
    assert w_kcal is not None and 80.0 <= w_kcal <= 90.0
    # Per 1.5 oz spirit
    s_kcal = uc._extract_kcal_per_100ml("97 calories per 1.5 fl oz", 40.0, "Spirits", 750)
    assert s_kcal is not None and 210.0 <= s_kcal <= 230.0


def test_regions_neutrality_and_statewide_coverage():
    assert uc.DEFAULT_HOME_REGION == "region:salt_lake"
    assert all(r["id"] != "region:provo" for r in uc.REGIONS)
    ut_county = next(r for r in uc.REGIONS if r["id"] == "region:utah_county")
    assert ut_county["cities"] == sorted(ut_county["cities"])
    assert ut_county["cities"][0] != "provo"

    covered_cities = {c for r in uc.REGIONS for c in r["cities"]}
    expected_sample = {"salt lake city", "logan", "brigham city", "tooele", "moab", "price", "vernal", "saint george", "park city", "provo", "ogden"}
    assert expected_sample.issubset(covered_cities)


def _make_valid_payload():
    ci = {c: i for i, c in enumerate(uc.EXPORT_COLUMNS)}
    base_row = [None] * len(uc.EXPORT_COLUMNS)
    base_row[ci["sku"]] = "004046"
    base_row[ci["name"]] = "Aberlour A'bunadh"
    base_row[ci["category"]] = "Spirits"
    base_row[ci["cal_per_unit"]] = 54.7
    base_row[ci["abv"]] = 61.5
    base_row[ci["abv_verified"]] = True
    base_row[ci["abv_source"]] = "Iowa ABD"
    base_row[ci["cal_verified"]] = True
    base_row[ci["wine_style"]] = ""
    rows = [list(base_row) for _ in range(uc.MIN_EXPECTED_ROWS)]
    return {
        "meta": {"total_stores": 52, "warnings": []},
        "columns": list(uc.EXPORT_COLUMNS),
        "rows": rows,
        "store_details": {"004046": {"qty_by_store": {"0001": 5}}},
    }


def test_validate_catalog_payload_fails_loudly():
    import pytest

    # Happy path passes
    uc.validate_catalog_payload(_make_valid_payload())

    # Wrong column count
    bad_cols = _make_valid_payload()
    bad_cols["columns"].pop()
    with pytest.raises(RuntimeError, match="Column count mismatch"):
        uc.validate_catalog_payload(bad_cols)

    # Too few rows
    bad_rows = _make_valid_payload()
    bad_rows["rows"] = bad_rows["rows"][:10]
    with pytest.raises(RuntimeError, match="Too few exported rows"):
        uc.validate_catalog_payload(bad_rows)

    # Below ethanol calorie floor
    ci = {c: i for i, c in enumerate(uc.EXPORT_COLUMNS)}
    bad_cal = _make_valid_payload()
    bad_cal["rows"][0][ci["cal_per_unit"]] = 30.0
    with pytest.raises(RuntimeError, match="ethanol calorie floor"):
        uc.validate_catalog_payload(bad_cal)

    # Invalid 9xxxxx Iowa ABD match
    bad_ia = _make_valid_payload()
    bad_ia["rows"][0][ci["sku"]] = "901954"
    bad_ia["rows"][0][ci["abv_source"]] = "Iowa ABD"
    with pytest.raises(RuntimeError, match="9xxxxx Iowa ABD"):
        uc.validate_catalog_payload(bad_ia)

    # Out-of-bounds verified ABV
    bad_abv = _make_valid_payload()
    bad_abv["rows"][0][ci["abv"]] = 5.0
    with pytest.raises(RuntimeError, match="outside category bounds"):
        uc.validate_catalog_payload(bad_abv)

    # Missing stores
    bad_stores = _make_valid_payload()
    bad_stores["meta"]["total_stores"] = 12
    with pytest.raises(RuntimeError, match=">= 50 Utah DABS stores"):
        uc.validate_catalog_payload(bad_stores)
