"""The world pack's land borders, corrected by the countries' own published lines.

Natural Earth draws countries for maps at 1:10,000,000: its land borders lie one or two kilometres
from the real ones, and in places more. A country answer is a point in those polygons, so Bad
Säckingen (Germany, on the Rhine) answered Switzerland and Gamboru (Nigeria) answered Cameroon in every
release up to 2026.12.1. This package moves the strips between the two lines to the other country, and
to its first-level unit, before the world pack is written:

    countries, admin1, report = correct(countries, admin1, worldviews, cities, official)

- `lines` reads the evidence: each country's own published extent (rules.ORIGIN_LINES, COD-AB's files
  before OCHA matches neighbours' edges) or the admin units placewise already ships for it;
- `strips` finds, per border, the ground Natural Earth gives to the wrong side;
- `review` holds back what this evidence can't settle, and says why;
- `outlines` moves the rest, in `countries` and `admin1` alike;
- `repack` does the same to a published world pack, for a trial without the raw sources.

It never decides who a place belongs to. Which countries exist, who holds a disputed area and every
worldview stay as Natural Earth and the decision register have them: only the line between two
countries that agree where it runs is drawn finer. It leaves today's answer (a) within
rules.DISPUTED_KM of Natural Earth's disputed areas, (b) at the pairs and places of rules.HELD_PAIRS and
HELD_PLACES, (c) where the two countries' own lines are more than rules.AGREE_KM apart, or neither
covers the ground. packbuild/docs/packs.md ("Land borders") says how.

Needs the `borders` dependency group (shapely, pinned: its version decides the vertices written).
"""

from .outlines import correct

__all__ = ["correct"]
