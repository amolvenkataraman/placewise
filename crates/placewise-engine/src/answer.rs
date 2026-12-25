//! The steps' answer for a batch of points: one column per value, one row per point.

/// How a field's place was found: the rule `Result.sources` names after the layer
/// ("world/countries:offshore").
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Rule {
    /// No rule (the field is empty, or another step gave it with its own source).
    #[default]
    None,
    /// The point is inside the feature.
    Polygon,
    /// Outside every feature of the layer, within the territorial sea of this one.
    Offshore,
    /// The nearest feature (a sliver between layers, a shore gap, a nearest point).
    Nearest,
    /// The provisional city score.
    Score,
    /// A time-zone unit split along a line no pack draws: its nearest town's zone decided.
    Split,
    /// The worldview's table or country decided.
    Worldview,
    /// Admin1 from the state or province a country-pack feature belongs to.
    State,
    /// A name derived from the layer's own (a PIN area's post office, NYC's boroughs).
    Name,
    /// The metro area's principal or first city stands for the point.
    Metro,
    /// The ZIP Code's postal city stands for a CDP or unincorporated land.
    Postal,
    /// A named place inside the boundary names it.
    Inside,
    /// Within a reach around a point (a point park's circle, a notable place's fame).
    Radius,
    /// An outline drawn from other data (addresses, places, postcode points) where no official
    /// one is published.
    Derived,
}

impl Rule {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::None => "",
            Self::Polygon => "polygon",
            Self::Offshore => "offshore",
            Self::Nearest => "nearest",
            Self::Score => "score",
            Self::Split => "split",
            Self::Worldview => "worldview",
            Self::State => "state",
            Self::Name => "name",
            Self::Metro => "metro",
            Self::Postal => "postal",
            Self::Inside => "inside",
            Self::Radius => "radius",
            Self::Derived => "derived",
        }
    }

    /// The rule named `s` ("" for none).
    pub fn parse(s: &str) -> Option<Self> {
        Some(match s {
            "" => Self::None,
            "polygon" => Self::Polygon,
            "offshore" => Self::Offshore,
            "nearest" => Self::Nearest,
            "score" => Self::Score,
            "split" => Self::Split,
            "worldview" => Self::Worldview,
            "state" => Self::State,
            "name" => Self::Name,
            "metro" => Self::Metro,
            "postal" => Self::Postal,
            "inside" => Self::Inside,
            "radius" => Self::Radius,
            "derived" => Self::Derived,
            _ => return None,
        })
    }
}

/// Country and admin1 for a batch of points (placewise.engine._admin's arrays).
#[derive(Clone, Debug, Default)]
pub struct Admin {
    /// the countries row holding each point (-1: none)
    pub cidx: Vec<i64>,
    pub cmode: Vec<Rule>,
    /// the disputed area (row of the worldviews layer), -1 for none
    pub area: Vec<i64>,
    /// the country pack's unit layer that decided the country (placewise.engine._borders)
    pub csrc: Vec<Option<crate::catalog::LayerId>>,
    /// the countries row the worldview reports (-1: none)
    pub view: Vec<i64>,
    /// the order entry that decided the country ([`crate::worldview::Order::label`])
    pub applied: Vec<u16>,
    pub aidx: Vec<i64>,
    pub amode: Vec<Rule>,
    /// the official state unit that decided the admin1 ([`crate::states`]), where the worldview
    /// didn't
    pub state: Vec<Option<crate::states::Found>>,
    /// per point, the country an admin1 of another sovereign's ISO code names (Crimea), or -1
    pub foreign: Vec<i64>,
    /// the admin1 row under the point when the worldview tables have entries about it, or -1
    pub sub: Vec<i64>,
    /// the feature whose worldview entries decided (None: no entry applies)
    pub decider: Vec<Option<crate::worldview::Decider>>,
    /// the decision of those entries (an index into the tables' decisions), or -1
    pub decision: Vec<i32>,
    /// the view-only admin-1 unit reported as the admin1 (an index into the tables' units), or -1
    pub unit: Vec<i64>,
    /// the admin1 row reported as the admin2 (Hong Kong's districts under CN), or -1
    pub demoted: Vec<i64>,
    /// where the worldview reports the point's whole country as part of another (Hong Kong's
    /// under CN), the countries row that country is reported as by default, else -1: the city and
    /// the locality are that country's still (decision 0055)
    pub home: Vec<i64>,
    /// with `home`, the admin1 row under the point before the view renamed or replaced it, or -1
    pub home_admin1: Vec<i64>,
    /// on an island only a municipal unit draws ([`crate::islands`]), the admin1 row of that unit,
    /// else -1; empty: no such point
    pub island_admin1: Vec<i64>,
    /// outside every country polygon, the nearest country border at any distance, when the
    /// batch asked for it ([`crate::Engine::admin_answer_coast`]: the sea needs it); empty, or
    /// None for a point, where it was not measured
    pub coast: Vec<Option<Coast>>,
}

/// The nearest country border of a point outside every country polygon, at any distance
/// ([`placewise_pack::PolygonLayer::nearest_boundary`] without a limit): one search that the
/// territorial sea, the offshore reference and the sea's coast all read, instead of one each.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Coast {
    /// the countries row
    pub feature: i64,
    pub km: f64,
    /// the nearest point of that border (degrees)
    pub at: (f64, f64),
}

impl Admin {
    pub fn new(n: usize) -> Self {
        Self {
            cidx: vec![-1; n],
            cmode: vec![Rule::None; n],
            area: vec![-1; n],
            csrc: vec![None; n],
            view: vec![-1; n],
            applied: vec![0; n],
            aidx: vec![-1; n],
            amode: vec![Rule::None; n],
            state: vec![None; n],
            foreign: vec![-1; n],
            sub: vec![-1; n],
            decider: vec![None; n],
            decision: vec![-1; n],
            unit: vec![-1; n],
            demoted: vec![-1; n],
            home: vec![-1; n],
            home_admin1: vec![-1; n],
            island_admin1: Vec::new(),
            coast: Vec::new(),
        }
    }

    pub fn len(&self) -> usize {
        self.cidx.len()
    }

    /// The countries row whose places name point i: `home` where a view merged its country into
    /// another, else the one the view reports.
    pub fn places_of(&self, i: usize) -> i64 {
        if self.home[i] >= 0 {
            self.home[i]
        } else {
            self.view[i]
        }
    }

    /// The admin1 row that goes with [`Self::places_of`].
    pub fn admin1_of_places(&self, i: usize) -> i64 {
        if self.home[i] >= 0 {
            self.home_admin1[i]
        } else {
            self.aidx[i]
        }
    }

    /// The unit that is point i's admin1 itself: a state the world pack doesn't have.
    pub fn own_state(&self, i: usize) -> Option<(crate::catalog::LayerId, usize)> {
        self.state[i].filter(|s| s.admin1 < 0).map(|s| (s.layer, s.row))
    }

    pub fn is_empty(&self) -> bool {
        self.cidx.is_empty()
    }
}

/// Far offshore, the nearest country's boundary (the label's reference, [`crate::results`]).
#[derive(Clone, Debug, Default)]
pub struct Offshore {
    /// the countries row (-1: none within WATER_SEARCH_KM, or the point is in a country)
    pub water: Vec<i64>,
    pub water_km: Vec<f64>,
    /// the nearest point of that boundary (NaN, NaN: none)
    pub water_at: Vec<(f64, f64)>,
}

/// Where a field's answer came from: a label (a layer key, or "world/timezones") and the rule.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Source {
    pub label: std::sync::Arc<str>,
    pub rule: Rule,
}

impl Source {
    pub fn new(label: &std::sync::Arc<str>, rule: Rule) -> Self {
        Self {
            label: label.clone(),
            rule,
        }
    }

    /// As `Result.sources` writes it: "world/timezones:polygon".
    pub fn text(&self) -> String {
        format!("{}:{}", self.label, self.rule.as_str())
    }
}

/// The time zone of each point the packs' zones answer ([`crate::timezones`]).
#[derive(Clone, Debug, Default)]
pub struct Zones {
    pub zone: Vec<Option<std::sync::Arc<str>>>,
    pub source: Vec<Option<Source>>,
}

/// GeoNames cities per point ([`crate::cities`]): the provisional city, the nearest-city
/// time zone, the notable cities and each land point's nearest cities.
#[derive(Clone, Debug, Default)]
pub struct Cities {
    pub city: Vec<i64>,
    pub city_km: Vec<f64>,
    /// the city row whose `timezone` answers where no zone polygon did (-1: none)
    pub tz: Vec<i64>,
    /// CITY_CANDIDATES per point, row-major: the nearest cities of land points
    pub local: Vec<i64>,
    pub local_km: Vec<f64>,
    /// `k_notable` per point, row-major
    pub notable: Vec<i64>,
    pub notable_km: Vec<f64>,
    pub k_notable: usize,
}
