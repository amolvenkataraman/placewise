"""Places people know beside a border, each with the country it is in: `border` of packbuild.quality asks
them beside the world pack's cities, which are towns, so that a small country with one town, a border in
the mountains and a lake are looked at too. Until data 2026.12.1 St Peter's Basilica answered Italy, Pas
de la Casa France, Beausoleil Monaco and Everest Base Camp in Nepal China; a trial pack gave the southern
half of Lake Ontario to Canada. Points of ours, read off no map layer; none on ground anybody contests
(`areas` asks there)."""

# (alpha-2 of the country, place, lat, lon)
POINTS = (
    ("VA", "St Peter's Basilica", 41.9022, 12.4539),
    ("VA", "Vatican Gardens", 41.9035, 12.4500),
    ("VA", "Vatican Museums", 41.9065, 12.4536),
    ("IT", "Castel Sant'Angelo, Rome", 41.9031, 12.4663),
    ("IT", "Via della Conciliazione, Rome", 41.9023, 12.4608),
    ("IT", "Roma San Pietro station", 41.8964, 12.4543),
    ("SM", "City of San Marino", 43.9360, 12.4470),
    ("SM", "Dogana", 43.9811, 12.4892),
    ("IT", "San Leo", 43.8963, 12.3440),
    ("IT", "Verucchio", 43.9830, 12.4215),
    ("MC", "Monte Carlo Casino", 43.7392, 7.4274),
    ("MC", "Prince's Palace of Monaco", 43.7314, 7.4203),
    ("MC", "Larvotto", 43.7463, 7.4345),
    ("FR", "Beausoleil", 43.7435, 7.4240),
    ("FR", "Cap-d'Ail", 43.7236, 7.4045),
    ("LI", "Vaduz", 47.1410, 9.5215),
    ("LI", "Balzers", 47.0672, 9.5031),
    ("CH", "Buchs SG", 47.1674, 9.4778),
    ("AT", "Feldkirch", 47.2372, 9.5980),
    ("AD", "Andorra la Vella", 42.5063, 1.5218),
    ("AD", "Pas de la Casa", 42.5425, 1.7336),
    ("AD", "Sant Julià de Lòria", 42.4637, 1.4913),
    ("ES", "La Seu d'Urgell", 42.3582, 1.4563),
    ("ES", "La Línea de la Concepción", 36.1681, -5.3480),
    ("MO", "Senado Square", 22.1935, 113.5399),
    ("MO", "Cotai", 22.1480, 113.5630),
    ("CN", "Gongbei Port", 22.2195, 113.5480),
    ("HK", "Central", 22.2819, 114.1582),
    ("HK", "Sheung Shui", 22.5010, 114.1280),
    ("CN", "Luohu, Shenzhen", 22.5390, 114.1200),
    ("US", "Lake Ontario off Rochester", 43.5000, -77.5000),
    ("CA", "Lake Ontario off Oshawa", 43.7500, -78.8000),
    ("US", "Lake Superior off Marquette", 46.9000, -87.2000),
    ("CA", "Lake Superior off Marathon", 48.4000, -86.7000),
    ("US", "Lake Erie off Cleveland", 41.7000, -81.7000),
    ("CA", "Lake Erie off Port Stanley", 42.5000, -81.2000),
    ("US", "Lake Huron off Alpena", 45.0000, -83.0000),
    ("MW", "Lake Chilwa", -15.3000, 35.6500),
    ("MW", "Lake Malawi off Nkhotakota", -12.9000, 34.4000),
    ("UG", "Lake Victoria off Entebbe", -0.3000, 32.6000),
    ("KE", "Lake Victoria, Winam Gulf", -0.3000, 34.4000),
    ("TZ", "Lake Victoria off Mwanza", -2.0000, 32.9000),
    ("NP", "Everest Base Camp (south)", 28.0043, 86.8557),
    ("NP", "Gorak Shep", 27.9809, 86.8285),
    ("NP", "Kodari", 27.9720, 85.9610),
    ("CN", "Everest Base Camp (north)", 28.1410, 86.8520),
    ("CN", "Rongbuk Monastery", 28.1950, 86.8280),
    ("CN", "Zhangmu", 27.9900, 85.9820),
)


def check_points(geo, points=POINTS):
    """`border` findings: the points another country answers, keyed by the place's name."""
    from .quality import Finding  # quality runs this check

    out = []
    answers = geo.lookup_many([p[2] for p in points], [p[3] for p in points])
    for (code, name, *_), r in zip(points, answers, strict=True):
        got = r.country.codes.get("iso2") if r.country is not None else None
        if got != code:
            out.append(Finding("border", name, f"{name} ({code}) answers {got or 'no country'}"))
    return out
