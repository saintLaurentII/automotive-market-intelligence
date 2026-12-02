import statistics


def build_listing_context_str(
    listing_price: int,
    stats: dict
) -> str:
    """
    Construit le texte market_context per-listing : comparaison prix vs médiane uniquement.

    Ex: "💎 Marché : 34 annonces. Médiane : 52 500€. Ce prix est 4% en dessous ⤵️"
    """
    nb_comps = stats.get("nb_comps", 0)
    median_price = stats.get("median_price")

    if nb_comps < 2 or median_price is None:
        return "Marché : données insuffisantes (pas d'annonces similaires disponibles)."

    pct_vs_median = round((listing_price - median_price) / median_price * 100, 1)

    lvl = ""
    if pct_vs_median <= -30:
        lvl = "💎💎💎 PERLE RARE! -> "
    elif pct_vs_median <= -20:
        lvl = "🍀 Bonne affaire -> "
    elif pct_vs_median <= -10:
        lvl = "📊 Prix compétitif -> "

    position = "au-dessus ⤴️" if pct_vs_median >= 0 else "en dessous ⤵️"

    return (
        f"{lvl}Marché : {nb_comps} annonces similaires. Médiane : {median_price:,}€. "
        f"Ce prix est {abs(pct_vs_median)}% {position} de la médiane."
    )


def build_market_tension_str(stats: dict) -> str:
    """
    Construit le texte de tension marché global pour une search_request.

    Ex: "📈 34 annonces actives | Médiane : 52 500€ | ~12j en ligne en moyenne"
    """
    nb_comps = stats.get("nb_comps", 0)
    median_price = stats.get("median_price")
    avg_days = stats.get("avg_days_online")

    if nb_comps < 2 or median_price is None:
        return "📈 Tension marché : données insuffisantes (moins de 2 annonces similaires actives)."

    tension_part = f"~{avg_days}j en ligne en moyenne" if avg_days is not None else "durée en ligne inconnue"

    return (
        f"📈 {nb_comps} annonces actives | Médiane : {median_price:,}€ | {tension_part}"
    )


# Rétrocompatibilité — à supprimer une fois tous les appels migrés
def build_market_context_str(listing_price: int, stats: dict) -> str:
    return build_listing_context_str(listing_price, stats)
