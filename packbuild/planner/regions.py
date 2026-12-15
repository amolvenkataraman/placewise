"""The region tree the planner pools along (docs/pack-planning.md, "Regional groupings"): the world,
then UN M49 regions, then their smallest subregions, then countries, then ISO 3166-2 subdivisions.
Small units are pooled at the lowest node of this tree where they add up to enough."""

from dataclasses import dataclass

ROOT = "*"
_GROUP_PREFIX = "geo:"
_M49_PREFIX = "m49-"


@dataclass(frozen=True)
class RegionTree:
    """`parents`: group or country -> parent group (or ROOT). Codes it doesn't list hang off the
    root (a country) or off their country (a subdivision)."""

    parents: dict[str, str]

    def parent(self, node):
        if node == ROOT:
            return None
        if node in self.parents:
            return self.parents[node]
        if "-" in node and len(node.split("-", 1)[0]) == 2:  # ISO 3166-2 under its country
            return node.split("-", 1)[0]
        return ROOT

    def path(self, node):
        """node, its parent, ..., ROOT."""
        out = [node]
        while (up := self.parent(out[-1])) is not None:
            out.append(up)
        return out

    def depth(self, node):
        return len(self.path(node)) - 1

    def lca(self, nodes):
        """The deepest node that is `node` or an ancestor of every one of `nodes`."""
        nodes = list(nodes)
        common = self.path(nodes[0])
        for node in nodes[1:]:
            ancestors = set(self.path(node))
            common = [n for n in common if n in ancestors]
        return common[0]

    def contains(self, outer, inner):
        return outer in self.path(inner)


def scope_name(node):
    """A node as it appears in a pack name: "*" -> "world", "IN" -> "ind", "US-CA" -> "usa-ca",
    "geo:western-europe" -> "western-europe"."""
    from placewise.constants.countries import BY_ALPHA2

    if node == ROOT:
        return "world"
    if node.startswith(_GROUP_PREFIX):
        return node[len(_GROUP_PREFIX) :].removeprefix(_M49_PREFIX)
    country, _, sub = node.partition("-")
    record = BY_ALPHA2.get(country)
    head = record.alpha3.lower() if record else country.lower()
    return f"{head}-{sub.lower()}" if sub else head


def default_tree():
    """World -> M49 region -> smallest M49 subregion -> country, from
    placewise.constants.countries.groups (UN M49 membership)."""
    from placewise.constants.countries.groups import GEOGRAPHIC

    regions = {k: set(v["members"]) for k, v in GEOGRAPHIC.items() if v["kind"] == "un-m49-region"}
    subs = {k: set(v["members"]) for k, v in GEOGRAPHIC.items() if v["kind"] == "un-m49-subregion"}
    parents = {}
    for sub, members in subs.items():
        homes = sorted(r for r, m in regions.items() if members <= m)
        parents[sub] = homes[0] if homes else ROOT
    for region in regions:
        parents[region] = ROOT
    countries = set().union(*regions.values(), *subs.values())
    for country in sorted(countries):
        smallest = sorted((len(m), s) for s, m in subs.items() if country in m)
        if smallest:
            parents[country] = smallest[0][1]
        else:
            homes = sorted(r for r, m in regions.items() if country in m)
            parents[country] = homes[0] if homes else ROOT
    return RegionTree(parents)
