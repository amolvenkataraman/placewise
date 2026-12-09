"""France's regions (ISO 3166-2:FR "metropolitan region", "metropolitan collectivity with special
status" and the overseas regions), and the departments in each.

Source: ISO 3166-2:FR, https://www.iso.org/obp/ui/#iso:code:3166:FR (region codes ARA ... PAC, 20R
for Corsica, 971-976 for the overseas regions), with the 2016 regions and the departments they
group (Loi n° 2015-29). Names are English, as placewise's are elsewhere. The data packs hold
departments as France's admin1 (Paris is FR-75); postings name regions ("Paris, IDF", "Nantes,
Pays de la Loire"), so location search reads regions and maps a department to its region.
"""

from dataclasses import dataclass

from ..._keys import key


@dataclass(frozen=True, slots=True)
class Region:
    name: str
    code: str  # ISO 3166-2:FR suffix
    kind: str  # ISO 3166-2:FR category
    departments: tuple[str, ...]
    aliases: tuple[str, ...] = ()

    @property
    def iso(self):
        return f"FR-{self.code}"


_METRO = "metropolitan region"
_OVERSEAS = "overseas region"

SUBREGIONS = (
    Region("Auvergne-Rhône-Alpes", "ARA", _METRO,
           ("01", "03", "07", "15", "26", "38", "42", "43", "63", "69", "69M", "73", "74"),
           ("Auvergne-Rhone-Alpes", "Auvergne Rhône Alpes")),
    Region("Bourgogne-Franche-Comté", "BFC", _METRO, ("21", "25", "39", "58", "70", "71", "89", "90"),
           ("Bourgogne-Franche-Comte", "Burgundy-Franche-Comté")),
    Region("Brittany", "BRE", _METRO, ("22", "29", "35", "56"), ("Bretagne",)),
    Region("Centre-Val de Loire", "CVL", _METRO, ("18", "28", "36", "37", "41", "45"),
           ("Centre Val de Loire",)),
    Region("Corsica", "20R", "metropolitan collectivity with special status", ("2A", "2B"), ("Corse",)),
    Region("Grand Est", "GES", _METRO,
           ("08", "10", "51", "52", "54", "55", "57", "67", "68", "6AE", "88")),
    Region("Hauts-de-France", "HDF", _METRO, ("02", "59", "60", "62", "80"), ("Hauts de France",)),
    Region("Île-de-France", "IDF", _METRO, ("75", "75C", "77", "78", "91", "92", "93", "94", "95"),
           ("Ile-de-France", "Ile de France", "Île de France", "Paris Region")),
    Region("Normandy", "NOR", _METRO, ("14", "27", "50", "61", "76"), ("Normandie",)),
    Region("Nouvelle-Aquitaine", "NAQ", _METRO,
           ("16", "17", "19", "23", "24", "33", "40", "47", "64", "79", "86", "87"), ("Nouvelle Aquitaine",)),
    Region("Occitania", "OCC", _METRO,
           ("09", "11", "12", "30", "31", "32", "34", "46", "48", "65", "66", "81", "82"), ("Occitanie",)),
    Region("Pays de la Loire", "PDL", _METRO, ("44", "49", "53", "72", "85")),
    Region("Provence-Alpes-Côte d'Azur", "PAC", _METRO, ("04", "05", "06", "13", "83", "84"),
           ("Provence-Alpes-Cote d'Azur", "PACA", "Région Sud", "Region Sud")),
    # overseas: each is also its own ISO 3166-1 country (GP, MQ, GF, RE, YT), so only codes read
    Region("Guadeloupe", "971", _OVERSEAS, ("971",)),
    Region("Martinique", "972", _OVERSEAS, ("972",)),
    Region("French Guiana", "973", _OVERSEAS, ("973",)),
    Region("Réunion", "974", _OVERSEAS, ("974",)),
    Region("Mayotte", "976", _OVERSEAS, ("976",)),
)  # fmt: skip

BY_CODE = {r.code: r for r in SUBREGIONS}
BY_NAME = {key(a): r.code for r in SUBREGIONS if r.kind != _OVERSEAS for a in (r.name, *r.aliases)}
# the data packs' admin1 code (a department) -> the region here
PACK_CODES = {d: r.code for r in SUBREGIONS for d in r.departments}


def lookup(text):
    """ISO suffix for a code or name ("IDF", "Île-de-France", "Brittany"), or None."""
    k = key(text)
    if k.upper() in BY_CODE:
        return k.upper()
    return BY_NAME.get(k)
