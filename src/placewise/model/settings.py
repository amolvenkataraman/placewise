"""Settings: everything a user can set in placewise.toml. Defaults live in placewise.constants.defaults."""

from dataclasses import dataclass, field

from placewise.constants import defaults
from placewise.constants import store as store_const
from placewise.constants.worldviews import DROPPED_VIEWS

from ._base import Model, set_field

_SPECIAL_VIEWS = {"de_facto", "disputed"}


def _check_choice(name, value, choices):
    if value not in choices:
        raise ValueError(f"{name} must be one of {', '.join(sorted(choices))}, not {value!r}")


def _is_country_code(code):
    """ISO 3166-1 alpha-2 ("IN") or a 3166-2 subdivision ("UA-43")."""
    country, _, sub = code.partition("-")
    return len(country) == 2 and country.isalpha() and country.isupper() and (not sub or sub.isalnum())


@dataclass(frozen=True, slots=True)
class WorldviewSettings(Model):
    order: tuple[str, ...] = defaults.WORLDVIEW  # first party with a view on an area decides
    lock: bool = False  # operator-only: ignore per-call and per-request orders
    conflict: str = "ignore"  # with a lock, what to do with a request asking for another order

    def __post_init__(self):
        set_field(self, "order", tuple(self.order))
        if not self.order:
            raise ValueError("worldview order can't be empty")
        for view in self.order:
            if view in DROPPED_VIEWS:
                raise ValueError(
                    f"worldview {view!r} is not offered: Natural Earth's UN and WB columns are empty "
                    "(docs/worldviews.md); use de_facto"
                )
            if view not in _SPECIAL_VIEWS and not (len(view) == 2 and _is_country_code(view)):
                raise ValueError(
                    f"worldview entries are ISO country codes or one of {sorted(_SPECIAL_VIEWS)}: {view!r}"
                )
        _check_choice("worldview conflict", self.conflict, {"ignore", "reject"})


def _language_list(what, tags):
    """Tags as canonical BCP-47 (or `local`), checked by the compiled engine's rule."""
    from placewise import _core

    tags = tags.split(",") if isinstance(tags, str) else tags
    try:
        return tuple(_core.language_tag(str(t)) for t in tags if str(t).strip())
    except ValueError as e:
        raise ValueError(f"{what}: {e}") from None


@dataclass(frozen=True, slots=True)
class NameSettings(Model):
    """How places are named. `languages`: the order in which a place's `name` is chosen, `local`
    (the languages people there use, by the language policy) or BCP-47 tags (default ["local"]);
    a query's own `languages=` replaces it. `regions`: the operator's per-region overrides of
    `local`, {"IN-TN": ["ta", "en"]} (ISO 3166-1 or 3166-2 codes; `local` inside means the
    policy's list). docs/naming.md, "Names in local languages"."""

    prefer: str = defaults.NAMES_PREFER
    languages: tuple[str, ...] = defaults.NAMES_LANGUAGES
    regions: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def __post_init__(self):
        _check_choice("names.prefer", self.prefer, {"official", "colloquial"})
        set_field(self, "languages", _language_list("names.languages", self.languages) or ("local",))
        regions = {}
        for region, tags in dict(self.regions).items():
            code = str(region).strip().upper()
            if not _is_country_code(code):
                raise ValueError(f"names.regions: {region!r} is not an ISO 3166-1 or 3166-2 code")
            regions[code] = _language_list(f"names.regions.{code}", tags)
        set_field(self, "regions", regions)


@dataclass(frozen=True, slots=True)
class LabelSettings(Model):
    style: str = defaults.LABEL_STYLE
    # e.g. "{within}, {city}"; overrides style. Only {field} placeholders and {{, }}: Python's
    # format conversions, specs, attributes and indexes ({city!r}, {city:>9}) are refused
    template: str | None = None
    parks: bool = defaults.LABEL_PARKS  # in a national or state park: "<locality>, <park>"

    def __post_init__(self):
        _check_choice("label.style", self.style, {"locality", "city"})
        if self.template:
            from placewise import _core  # the compiled engine composes labels

            try:
                _core.compose_label(
                    self.style, self.template, False, [None] * 9, None, [], None, None
                )  # PLACE_FIELDS
            except ValueError as e:
                raise ValueError(f"label.template: {e}") from None


@dataclass(frozen=True, slots=True)
class NearSettings(Model):
    """How far counts as "near", km, per layer and tier; and which airports Result.airport may name
    when the point is not AT one (docs/naming.md, "Airports")."""

    park_tier1: float = defaults.NEAR_KM["park_tier1"]
    park_tier2: float = defaults.NEAR_KM["park_tier2"]
    park_tier3: float = defaults.NEAR_KM["park_tier3"]
    lake_large: float = defaults.NEAR_KM["lake_large"]
    lake: float = defaults.NEAR_KM["lake"]
    river: float = defaults.NEAR_KM["river"]
    coast: float = defaults.NEAR_KM["coast"]
    airport: float = defaults.NEAR_KM["airport"]  # medium and small airports
    airport_large: float = defaults.NEAR_KM["airport_large"]
    notable_urban: float = defaults.NEAR_KM["notable_urban"]
    notable_rural: float = defaults.NEAR_KM["notable_rural"]
    max_near: int = defaults.MAX_NEAR
    # NEAR names only airports with scheduled service (OurAirports); False: any airport in the pack
    airport_scheduled: bool = defaults.AIRPORT_SCHEDULED

    def __post_init__(self):
        for name in self.__dataclass_fields__:
            if getattr(self, name) < 0:
                raise ValueError(f"near.{name} can't be negative")


@dataclass(frozen=True, slots=True)
class DataSettings(Model):
    """Where packs come from and how they arrive. mode: "auto" fetches the packs a lookup or search
    needs (of the kinds in auto_packs), "manual" only installs with `placewise data install` (the
    world pack still installs on first use), "locked" never downloads anything. offline = true is
    the older spelling of mode = "locked" and wins over mode. share_alike = true opts in to the
    share-alike (-sa, ODbL) packs: without it they are never installed, fetched or opened."""

    mode: str = defaults.DATA_MODE
    auto_packs: tuple[str, ...] = defaults.DATA_AUTO_PACKS  # pack kinds auto mode may fetch
    offline: bool = False  # never download; a missing pack is an error that names it
    auto_update: str = defaults.AUTO_UPDATE
    pin: str | None = None  # hold a data release, e.g. "2026.11" (Store.pinned: each pack's version)
    mirrors: tuple[str, ...] = ()
    data_dir: str | None = None
    index_url: str | None = None  # where index.json lives; None means the published default
    # how schema-3 packs are kept once installed (docs/pack-format.md, "The storage policy"):
    # "compressed" as published, or "inflated" (about twice the size, nothing to decode);
    # storage_packs overrides it per pack, as "name:form" entries
    storage: str = store_const.STORAGE_COMPRESSED
    storage_packs: tuple[str, ...] = ()
    # share-alike (-sa) packs, OpenStreetMap under the ODbL (docs/share-alike.md): off by default,
    # so nothing ODbL is installed, fetched or answered from unless the user opts in
    share_alike: bool = False

    def __post_init__(self):
        _check_choice("data.auto_update", self.auto_update, {"never", "weekly"})
        _check_choice("data.mode", self.mode, set(store_const.MODES))
        set_field(self, "auto_packs", tuple(self.auto_packs))
        for kind in self.auto_packs:
            _check_choice("data.auto_packs entries", kind, set(store_const.AUTO_KINDS))
        set_field(self, "mirrors", tuple(self.mirrors))
        _check_choice("data.storage", self.storage, set(store_const.STORAGE_FORMS))
        set_field(self, "storage_packs", tuple(self.storage_packs))
        for item in self.storage_packs:
            name, _, form = str(item).partition(":")
            if not name:
                raise ValueError(f"data.storage_packs entry {item!r} must be name:form")
            _check_choice(f"data.storage_packs form for {name}", form, set(store_const.STORAGE_FORMS))

    def storage_overrides(self) -> list[tuple[str, str]]:
        """storage_packs as (pack name, form) pairs."""
        return [tuple(item.partition(":")[::2]) for item in self.storage_packs]

    @property
    def effective_mode(self) -> str:
        """The mode in force: "locked" whenever offline is set, else mode."""
        return store_const.MODE_LOCKED if self.offline else self.mode

    @property
    def locked(self) -> bool:
        """Nothing may be downloaded, not even the index."""
        return self.effective_mode == store_const.MODE_LOCKED


@dataclass(frozen=True, slots=True)
class ServerSettings(Model):
    host: str = defaults.SERVER_HOST
    port: int = defaults.SERVER_PORT
    require_keys: bool = True  # API keys for anything but localhost
    log_coordinates: bool = False  # coordinates reveal where people live
    max_batch: int = defaults.SERVER_MAX_BATCH
    cors_origins: tuple[str, ...] = ()

    def __post_init__(self):
        if not 1 <= self.port <= 65535:
            raise ValueError("server.port must be 1-65535")
        if self.max_batch < 1:
            raise ValueError("server.max_batch must be at least 1")
        set_field(self, "cors_origins", tuple(self.cors_origins))


@dataclass(frozen=True, slots=True)
class ComplianceSettings(Model):
    answer_countries_block: tuple[str, ...] = ()  # areas this instance won't describe
    clients_block: tuple[str, ...] = ()  # client regions this instance won't serve
    client_country_from: str | None = None  # "header:X-Client-Country" or "ipdb:/path/file.mmdb"

    def __post_init__(self):
        for name in ("answer_countries_block", "clients_block"):
            codes = tuple(getattr(self, name))
            if bad := [c for c in codes if not _is_country_code(c)]:
                raise ValueError(f"compliance.{name}: not ISO 3166 codes: {bad}")
            set_field(self, name, codes)


@dataclass(frozen=True, slots=True)
class Settings(Model):
    worldview: WorldviewSettings = field(default_factory=WorldviewSettings)
    names: NameSettings = field(default_factory=NameSettings)
    label: LabelSettings = field(default_factory=LabelSettings)
    near: NearSettings = field(default_factory=NearSettings)
    data: DataSettings = field(default_factory=DataSettings)
    server: ServerSettings = field(default_factory=ServerSettings)
    compliance: ComplianceSettings = field(default_factory=ComplianceSettings)
