//! The Results of a batch (crates/placewise-engine, results/) as plain Python data: the Places
//! to make as (layer key, row, make), and per point the indexes of its fields' Places, its
//! nearby entries, time zone, disputed facts, sources, label and matches. placewise.engine.
//! _results.build makes the Places and Results from them. Also the label composer, for the
//! overrides' relabel, and the small rules the tests read.

use std::borrow::Cow;
use std::collections::BTreeMap;

use numpy::PyReadonlyArray1;
use placewise_engine::area::Area;
use placewise_engine::catalog::LayerId;
use placewise_engine::pack::probe::Limits;
use placewise_engine::parks::Names;
use placewise_engine::results::label::{self, Fields, Label, Named, OnWater, PLACE_FIELDS, Park, Template};
use placewise_engine::results::places::{PlaceRef, Seen};
use placewise_engine::results::{AirportReach, Nearby, Point, Settings};
use placewise_engine::worldview::Order;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyString, PyTuple};

use crate::engine::Inner;
use crate::pack::{py_err, same_length, values};

type F64s<'py> = PyReadonlyArray1<'py, f64>;
type I64s<'py> = PyReadonlyArray1<'py, i64>;
type Bools<'py> = PyReadonlyArray1<'py, bool>;

fn label_settings(style: &str, template: Option<&str>, parks: bool) -> PyResult<Label> {
    let by_locality = match style {
        "locality" => true,
        "city" => false,
        _ => return Err(PyValueError::new_err(format!("label style {style:?}"))),
    };
    let template = template
        .filter(|t| !t.is_empty())
        .map(Template::parse)
        .transpose()
        .map_err(PyValueError::new_err)?;
    Ok(Label {
        by_locality,
        parks,
        template,
    })
}

/// The Geocoder's settings for its lookups (placewise.model.Settings and the overrides' Tune
/// rules), read once: the label, how far `near` looks, the airports' reach, the parks' distances.
#[pyclass(frozen, module = "placewise._core")]
pub struct LookupSettings {
    pub(crate) inner: Settings,
}

#[pymethods]
impl LookupSettings {
    /// `airport`: (reach_km, large_km, scheduled_only); `park_tier_km`: per park tier, how
    /// near counts. A template only of `{field}` placeholders and `{{`, `}}` (else ValueError).
    #[new]
    #[pyo3(signature = (*, label_style, label_template, label_parks, near_km, k_notable, max_near, airport, park_tier_km))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        label_style: &str,
        label_template: Option<&str>,
        label_parks: bool,
        near_km: f64,
        k_notable: usize,
        max_near: usize,
        airport: (f64, f64, bool),
        park_tier_km: Vec<f64>,
    ) -> PyResult<Self> {
        Ok(Self {
            inner: Settings {
                near: true,
                everything: true,
                near_km,
                k_notable,
                max_near,
                airports: Some(AirportReach {
                    reach_km: airport.0,
                    large_km: airport.1,
                    scheduled_only: airport.2,
                }),
                parks: true,
                park_tier_km,
                label: label_settings(label_style, label_template, label_parks)?,
            },
        })
    }
}

/// The park layers' names as parks.rs reads them, checked against its layers.
pub(crate) struct ParkNames<'a> {
    named: Vec<Cow<'a, [bool]>>,
    rows: Vec<Cow<'a, [i64]>>,
    ids: Vec<Cow<'a, [i64]>>,
}

impl<'a> ParkNames<'a> {
    pub(crate) fn read(
        e: &Inner,
        named: &'a [Bools<'_>],
        key_rows: &'a [I64s<'_>],
        key_ids: &'a [I64s<'_>],
    ) -> PyResult<Option<Self>> {
        let Some(p) = e.parks().map_err(py_err)? else {
            return Ok(None);
        };
        let out = Self {
            named: named.iter().map(values).collect(),
            rows: key_rows.iter().map(values).collect(),
            ids: key_ids.iter().map(values).collect(),
        };
        let n = p.layers.len();
        if out.named.len() != n || out.rows.len() != n || out.ids.len() != n {
            return Err(PyValueError::new_err(
                "names for every park layer, in park_layers() order",
            ));
        }
        for (l, pl) in p.layers.iter().enumerate() {
            let rows = &out.rows[l];
            let count = e.catalog.count(pl.layer);
            if out.named[l].len() != count
                || rows.len() != out.ids[l].len()
                || rows.windows(2).any(|w| w[0] > w[1])
                || rows.iter().any(|&r| r < 0 || r as usize >= count)
            {
                return Err(PyValueError::new_err(format!(
                    "park layer {}'s names: one flag per row, keys sorted by row",
                    e.catalog.key(pl.layer)
                )));
            }
        }
        Ok(Some(out))
    }

    pub(crate) fn names(&self) -> Names<'_> {
        Names {
            named: self.named.iter().map(|v| &v[..]).collect(),
            keys: self
                .rows
                .iter()
                .zip(&self.ids)
                .map(|(r, i)| (&r[..], &i[..]))
                .collect(),
        }
    }
}

/// Python strings made once per batch.
struct Interned<'py> {
    py: Python<'py>,
    seen: BTreeMap<String, Bound<'py, PyString>>,
}

impl<'py> Interned<'py> {
    fn get(&mut self, s: &str) -> Bound<'py, PyString> {
        if let Some(found) = self.seen.get(s) {
            return found.clone();
        }
        let made = PyString::new(self.py, s);
        self.seen.insert(s.to_string(), made.clone());
        made
    }
}

/// The Places of a batch, each once per point's languages: their index, in the order first seen.
#[derive(Default)]
struct Refs(BTreeMap<Seen, usize>, Vec<Seen>, Option<(LayerId, usize)>);

impl Refs {
    /// Name the Places that follow as seen from `at`.
    fn at(&mut self, at: Option<(LayerId, usize)>) {
        self.2 = at;
    }

    fn index(&mut self, p: PlaceRef) -> usize {
        let key = (p, self.2);
        *self.0.entry(key).or_insert_with(|| {
            self.1.push(key);
            self.1.len() - 1
        })
    }

    fn of(&mut self, p: Option<PlaceRef>) -> i64 {
        p.map_or(-1, |p| self.index(p) as i64)
    }
}

fn nearby<'py>(
    py: Python<'py>,
    refs: &mut Refs,
    s: &mut Interned<'py>,
    e: &Nearby,
) -> PyResult<Bound<'py, PyTuple>> {
    (
        refs.index(e.place),
        s.get(e.relation.as_str()),
        e.km,
        e.bearing,
        e.compass,
    )
        .into_pyobject(py)
}

/// The batch's answer as `results` returns it.
fn answer<'py>(py: Python<'py>, e: &Inner, points: Vec<Point>) -> PyResult<Bound<'py, PyTuple>> {
    let mut refs = Refs::default();
    let mut s = Interned {
        py,
        seen: BTreeMap::new(),
    };
    let n = points.len();
    let (fields, regions, within, near) = (
        PyList::empty(py),
        PyList::empty(py),
        PyList::empty(py),
        PyList::empty(py),
    );
    let (airport, water, tz, disputed) = (
        PyList::empty(py),
        PyList::empty(py),
        PyList::empty(py),
        PyList::empty(py),
    );
    let (sources, labels, matches) = (PyList::empty(py), PyList::empty(py), PyList::empty(py));
    let empty = PyTuple::empty(py);
    for p in points {
        refs.at(e.point_at(&p));
        let f: Vec<i64> = p.fields.iter().map(|&f| refs.of(f)).collect();
        fields.append(PyTuple::new(py, f)?)?;
        let tuple_of = |refs: &mut Refs, places: &[PlaceRef]| -> PyResult<Bound<'py, PyTuple>> {
            if places.is_empty() {
                return Ok(empty.clone());
            }
            PyTuple::new(py, places.iter().map(|&r| refs.index(r)))
        };
        regions.append(tuple_of(&mut refs, &p.regions)?)?;
        within.append(tuple_of(&mut refs, &p.within)?)?;
        if p.near.is_empty() {
            near.append(&empty)?;
        } else {
            let items = p
                .near
                .iter()
                .map(|x| nearby(py, &mut refs, &mut s, x))
                .collect::<PyResult<Vec<_>>>()?;
            near.append(PyTuple::new(py, items)?)?;
        }
        match &p.airport {
            Some(x) => airport.append(nearby(py, &mut refs, &mut s, x)?)?,
            None => airport.append(py.None())?,
        }
        match &p.water {
            Some(x) => water.append(nearby(py, &mut refs, &mut s, x)?)?,
            None => water.append(py.None())?,
        }
        match &p.tz {
            Some(z) => tz.append(s.get(z))?,
            None => tz.append(py.None())?,
        }
        match p.disputed {
            Some(d) => disputed.append((d.cidx, d.area, d.aidx, d.foreign, s.get(&d.applied), d.sub))?,
            None => disputed.append(py.None())?,
        }
        let d = PyDict::new(py);
        for (k, v) in &p.sources.0 {
            d.set_item(s.get(k), s.get(v))?;
        }
        sources.append(d)?;
        labels.append(p.label)?;
        let m = p
            .matches
            .iter()
            .map(|&(k, rel, km)| (s.get(PLACE_FIELDS[k]), s.get(rel.as_str()), km).into_pyobject(py))
            .collect::<PyResult<Vec<_>>>()?;
        matches.append(PyTuple::new(py, m)?)?;
    }
    let places = refs
        .1
        .iter()
        .map(|(r, at)| {
            let at = at.map(|(layer, row)| (e.catalog.key(layer), row));
            (e.catalog.key(r.layer), r.row, r.make.code(), at).into_pyobject(py)
        })
        .collect::<PyResult<Vec<_>>>()?;
    debug_assert_eq!(fields.len(), n);
    (
        PyList::new(py, places)?,
        fields,
        regions,
        within,
        near,
        airport,
        water,
        tz,
        disputed,
        sources,
        labels,
        matches,
    )
        .into_pyobject(py)
}

/// The Results of a batch of distinct points (see the Engine's `results`).
#[allow(clippy::too_many_arguments)]
pub fn results<'py>(
    py: Python<'py>,
    e: &Inner,
    lat: F64s<'py>,
    lon: F64s<'py>,
    altitude: Option<F64s<'py>>,
    order: Vec<String>,
    near: bool,
    everything: bool,
    parks: bool,
    settings: &LookupSettings,
    park_names: Option<(Vec<Bools<'py>>, Vec<I64s<'py>>, Vec<I64s<'py>>)>,
    prefs: &placewise_engine::names::Prefs,
) -> PyResult<Bound<'py, PyTuple>> {
    let (lat, lon) = (values(&lat), values(&lon));
    same_length(lat.len(), lon.len())?;
    let altitude = altitude.as_ref().map(values);
    if let Some(alt) = &altitude {
        same_length(lat.len(), alt.len())?;
    }
    let order = Order::new(&order);
    let mut s = settings.inner.clone();
    s.near = near;
    s.everything = everything;
    s.parks = parks;
    if !everything {
        s.airports = None;
    }
    let names = match &park_names {
        Some((named, rows, ids)) if parks => ParkNames::read(e, named, rows, ids)?,
        _ => None,
    };
    let points = py
        .detach(|| {
            let names = names.as_ref().map(ParkNames::names);
            e.results(&order, &lat, &lon, altitude.as_deref(), &s, names.as_ref(), prefs)
        })
        .map_err(py_err)?;
    answer(py, e, points)
}

/// An area as Python gives it: ("box", (south, west, north, east)) or ("polygons", [polygon:
/// [ring: [(lon, lat), ...], hole, ...], ...]).
pub(crate) fn area_of(kind: &str, value: &Bound<'_, PyAny>) -> PyResult<Area> {
    match kind {
        "box" => {
            let (s, w, n, e): (f64, f64, f64, f64) = value.extract()?;
            Area::rect(s, w, n, e)
        }
        "polygons" => {
            let polygons: Vec<Vec<Vec<(f64, f64)>>> = value.extract()?;
            Area::polygons(&polygons)
        }
        _ => return Err(PyValueError::new_err(format!("area kind {kind:?}"))),
    }
    .map_err(PyValueError::new_err)
}

/// The answers of areas (see the Engine's `results_area`).
#[allow(clippy::too_many_arguments)]
pub fn results_area<'py>(
    py: Python<'py>,
    e: &Inner,
    areas: Vec<(String, Bound<'py, PyAny>)>,
    order: Vec<String>,
    near: bool,
    parks: bool,
    settings: &LookupSettings,
    park_names: Option<(Vec<Bools<'py>>, Vec<I64s<'py>>, Vec<I64s<'py>>)>,
    prefs: &placewise_engine::names::Prefs,
    overridden: bool,
) -> PyResult<Bound<'py, PyTuple>> {
    let areas = areas
        .iter()
        .map(|(k, v)| area_of(k, v))
        .collect::<PyResult<Vec<_>>>()?;
    let order = Order::new(&order);
    let mut s = settings.inner.clone();
    s.near = near;
    s.everything = true;
    s.parks = parks;
    let names = match &park_names {
        Some((named, rows, ids)) if parks => ParkNames::read(e, named, rows, ids)?,
        _ => None,
    };
    let found = py
        .detach(|| {
            let names = names.as_ref().map(ParkNames::names);
            e.results_area(
                &order,
                &areas,
                &s,
                names.as_ref(),
                prefs,
                Limits::default(),
                overridden,
            )
        })
        .map_err(py_err)?;
    let (straddles, distances, at, why) = (
        PyList::empty(py),
        PyList::empty(py),
        PyList::empty(py),
        PyList::empty(py),
    );
    let mut points = Vec::with_capacity(found.len());
    for a in found {
        straddles.append(PyTuple::new(py, &a.straddles)?)?;
        let d = PyDict::new(py);
        if let Some([lo, hi]) = a.airport_km {
            d.set_item("airport", (lo, hi))?;
        }
        if let Some([lo, hi]) = a.water_km {
            d.set_item("water", (lo, hi))?;
        }
        for (k, [lo, hi]) in a.near_km.iter().enumerate() {
            d.set_item(format!("near.{k}"), (lo, hi))?;
        }
        distances.append(d)?;
        at.append(PyList::new(py, &a.at)?)?;
        let reasons = a
            .why
            .iter()
            .map(|part| PyList::new(py, part.iter().map(|(k, w)| (*k, w.as_str()))))
            .collect::<PyResult<Vec<_>>>()?;
        why.append(PyList::new(py, reasons)?)?;
        points.push(a.point);
    }
    (answer(py, e, points)?, straddles, distances, at, why).into_pyobject(py)
}

type PlaceArg<'a> = Option<(String, Option<(f64, f64)>)>;
type ParkArg = (String, Option<i64>, Option<String>, Option<(f64, f64, f64, f64)>);

/// The label of a Result's fields by the label settings (crates/placewise-engine,
/// results/label.rs). `places`: per place field (country, admin1, admin2, city, locality,
/// sublocality, borough, postal) None or (name, point or None); `within`: per park (name, tier,
/// designation, bbox), most significant first.
#[pyfunction]
#[pyo3(signature = (style, template, parks, places, region, within, airport, water))]
#[allow(clippy::too_many_arguments)]
pub fn compose_label(
    style: &str,
    template: Option<&str>,
    parks: bool,
    places: Vec<PlaceArg<'_>>,
    region: Option<String>,
    within: Vec<ParkArg>,
    airport: Option<String>,
    water: Option<String>,
) -> PyResult<String> {
    if places.len() != PLACE_FIELDS.len() {
        return Err(PyValueError::new_err(format!(
            "{} place fields, not {}",
            PLACE_FIELDS.len(),
            places.len()
        )));
    }
    let settings = label_settings(style, template, parks)?;
    let mut f = Fields {
        region: region.as_deref(),
        airport: airport.as_deref(),
        water: water.as_deref(),
        within: within
            .iter()
            .map(|(name, tier, designation, bbox)| Park {
                name,
                tier: *tier,
                designation: designation.as_deref(),
                bbox: bbox.map(|(s, w, n, e)| [s, w, n, e]),
            })
            .collect(),
        ..Fields::default()
    };
    for (k, p) in places.iter().enumerate() {
        f.places[k] = p.as_ref().map(|(name, point)| Named { name, point: *point });
    }
    Ok(label::compose(&settings, &f))
}

/// The tzdb name of the nautical zone of a longitude ("Etc/GMT+10" at 150 W).
#[pyfunction]
pub fn nautical_zone(lon: f64) -> String {
    label::nautical_zone(lon)
}

/// "on" or "over" for a point `altitude_m` above mean sea level (NaN: not given) on water whose
/// surface is `surface_m` (NaN: unknown).
#[pyfunction]
pub fn water_relation(altitude_m: f64, surface_m: f64) -> &'static str {
    match label::on_water(altitude_m, surface_m) {
        OnWater::On => "on",
        OnWater::Over => "over",
    }
}

/// A water label: "On the North Atlantic Ocean"; `relation` "on" or "over", `kind` the water's
/// type.
#[pyfunction]
pub fn water_phrase(relation: &str, name: &str, kind: &str) -> PyResult<String> {
    let how = match relation {
        "on" => OnWater::On,
        "over" => OnWater::Over,
        _ => return Err(PyValueError::new_err(format!("relation {relation:?}"))),
    };
    Ok(label::phrase(how, name, kind))
}

pub fn register(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<LookupSettings>()?;
    m.add_function(wrap_pyfunction!(compose_label, m)?)?;
    m.add_function(wrap_pyfunction!(nautical_zone, m)?)?;
    m.add_function(wrap_pyfunction!(water_relation, m)?)?;
    m.add_function(wrap_pyfunction!(water_phrase, m)?)?;
    Ok(())
}
