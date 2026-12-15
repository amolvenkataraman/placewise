//! `placewise._core.Engine`: the reverse-lookup engine (`placewise-engine`) over memory-mapped
//! packs, NumPy arrays in and out, the GIL released while it runs.

use std::sync::Arc;

use numpy::{PyArray1, PyReadonlyArray1};
use placewise_engine::answer::{Admin as AdminAnswer, Rule};
use placewise_engine::timezones::Work;
use placewise_engine::worldview::{Curated, Order};
use placewise_pack::DirContainer;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyTuple};

use crate::files::DirFiles;
use crate::pack::{Pack, py_err, same_length, values};

type Inner = placewise_engine::Engine<DirContainer<DirFiles>>;
type I64s<'py> = PyReadonlyArray1<'py, i64>;
type F64s<'py> = PyReadonlyArray1<'py, f64>;

/// The engine over a set of packs (in the Geocoder's order).
#[pyclass(frozen, module = "placewise._core")]
pub struct Engine {
    inner: Arc<Inner>,
}

/// A dict's items as (key, value) pairs, in its order.
fn items<'py>(obj: &Bound<'py, PyAny>) -> PyResult<Vec<(Bound<'py, PyAny>, Bound<'py, PyAny>)>> {
    obj.call_method0("items")?
        .try_iter()?
        .map(|kv| kv?.extract())
        .collect()
}

fn pairs(obj: &Bound<'_, PyAny>) -> PyResult<Vec<(String, String)>> {
    items(obj)?
        .into_iter()
        .map(|(k, v)| Ok((k.extract()?, v.extract()?)))
        .collect()
}

type Tables = Vec<(String, Vec<(String, String)>)>;

fn tables(obj: &Bound<'_, PyAny>) -> PyResult<Tables> {
    items(obj)?
        .into_iter()
        .map(|(k, v)| Ok((k.extract()?, pairs(&v)?)))
        .collect()
}

fn curated(obj: &Bound<'_, PyAny>) -> PyResult<Curated> {
    let mut holders: Vec<String> = obj
        .get_item("unflagged_holders")?
        .try_iter()?
        .map(|v| v?.extract())
        .collect::<PyResult<_>>()?;
    holders.sort();
    Ok(Curated {
        de_facto_units: pairs(&obj.get_item("de_facto_units")?)?,
        unflagged_holders: holders,
        view_units: tables(&obj.get_item("view_units")?)?,
        view_admin1: tables(&obj.get_item("view_admin1")?)?,
        view_area_names: tables(&obj.get_item("view_area_names")?)?,
    })
}

fn rules(list: &Bound<'_, PyAny>) -> PyResult<Vec<Rule>> {
    list.try_iter()?
        .map(|v| {
            let s: String = v?.extract()?;
            Rule::parse(&s).ok_or_else(|| PyValueError::new_err(format!("unknown rule {s:?}")))
        })
        .collect()
}

fn rule_names(rules: &[Rule]) -> Vec<&'static str> {
    rules.iter().map(|r| r.as_str()).collect()
}

fn arr<'py, T: numpy::Element>(py: Python<'py>, v: Vec<T>) -> Bound<'py, PyArray1<T>> {
    PyArray1::from_vec(py, v)
}

/// The engine's fixed values by name (`placewise_engine::consts`), for the test that keeps them
/// equal to `placewise.constants`.
#[pyfunction]
pub fn engine_constants(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    use placewise_engine::consts as c;
    let d = PyDict::new(py);
    for (k, v) in [
        ("lookup.COUNTRIES", c::COUNTRIES),
        ("lookup.ADMIN1", c::ADMIN1),
        ("lookup.CITIES", c::CITIES),
        ("lookup.AIRPORTS", c::AIRPORTS),
        ("worldviews.WORLDVIEWS", c::WORLDVIEWS),
        ("lookup.ISO_ID_PREFIX", c::ISO_ID_PREFIX),
        ("lookup.NO_VIEW", c::NO_VIEW),
        ("lookup.DE_FACTO", c::DE_FACTO),
        ("lookup.DISPUTED", c::DISPUTED),
    ] {
        d.set_item(k, v)?;
    }
    d.set_item("lookup.VIEW_COLUMN", format!("{}{{view}}", c::VIEW_COLUMN_PREFIX))?;
    for (k, v) in [
        ("lookup.TERRITORIAL_KM", c::TERRITORIAL_KM),
        ("lookup.WATER_SEARCH_KM", c::WATER_SEARCH_KM),
        ("lookup.BORDER_DEPTH_KM", c::BORDER_DEPTH_KM),
    ] {
        d.set_item(k, v)?;
    }
    Ok(d)
}

/// `Curated::default()` as a dict of the shape the Engine takes.
#[pyfunction]
pub fn engine_curated_defaults(py: Python<'_>) -> PyResult<Bound<'_, PyDict>> {
    let c = Curated::default();
    let d = PyDict::new(py);
    let table = |t: &Tables| -> PyResult<Bound<'_, PyDict>> {
        let out = PyDict::new(py);
        for (k, v) in t {
            let inner = PyDict::new(py);
            for (a, b) in v {
                inner.set_item(a, b)?;
            }
            out.set_item(k, inner)?;
        }
        Ok(out)
    };
    let units = PyDict::new(py);
    for (a, b) in &c.de_facto_units {
        units.set_item(a, b)?;
    }
    d.set_item("de_facto_units", units)?;
    d.set_item("unflagged_holders", &c.unflagged_holders)?;
    d.set_item("view_units", table(&c.view_units)?)?;
    d.set_item("view_admin1", table(&c.view_admin1)?)?;
    d.set_item("view_area_names", table(&c.view_area_names)?)?;
    Ok(d)
}

#[pymethods]
impl Engine {
    #[new]
    fn new(py: Python<'_>, packs: Vec<PyRef<'_, Pack>>, curated_tables: &Bound<'_, PyAny>) -> PyResult<Self> {
        let packs = packs.iter().map(|p| Arc::clone(&p.inner)).collect();
        let curated = curated(curated_tables)?;
        let inner = py.detach(|| Inner::new(packs, &curated)).map_err(py_err)?;
        Ok(Self {
            inner: Arc::new(inner),
        })
    }

    /// The worldviews read from the countries layer (None without one): n, code, iso2, names,
    /// claimant_rows, row_of_iso2, row_of_adm0, iso3_to_iso2, available, has_areas.
    fn worldviews<'py>(&self, py: Python<'py>) -> PyResult<Option<Bound<'py, PyDict>>> {
        let Some(wv) = &self.inner.admin.worldviews else {
            return Ok(None);
        };
        let d = PyDict::new(py);
        d.set_item("n", wv.n)?;
        d.set_item("code", &wv.code)?;
        d.set_item("iso2", &wv.iso2)?;
        d.set_item("names", &wv.names)?;
        d.set_item("claimant_rows", &wv.claimant_rows)?;
        d.set_item("row_of_iso2", &wv.row_of_iso2)?;
        d.set_item("row_of_adm0", &wv.row_of_adm0)?;
        d.set_item("iso3_to_iso2", &wv.iso3_to_iso2)?;
        d.set_item("available", &wv.available)?;
        d.set_item("has_areas", wv.areas.is_some())?;
        d.set_item("de_facto_row", arr(py, wv.de_facto_row.clone()))?;
        Ok(Some(d))
    }

    /// Per admin1 feature: its unit's countries row, the foreign country its ISO code names,
    /// whether it is never answered as it stands.
    fn admin1_tables<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyDict>> {
        let a = &self.inner.admin;
        let d = PyDict::new(py);
        d.set_item("country", arr(py, a.admin1_country.clone()))?;
        d.set_item("foreign", arr(py, a.admin1_foreign.clone()))?;
        d.set_item("unanswered", arr(py, a.admin1_unanswered.clone()))?;
        d.set_item("row_of_id", &a.admin1_row_of_id)?;
        Ok(d)
    }

    /// The country codes as integers: (vocab, claimants per countries row, own code per row).
    #[allow(clippy::type_complexity)]
    fn country_codes<'py>(
        &self,
        py: Python<'py>,
    ) -> PyResult<(Bound<'py, PyDict>, Vec<Vec<i64>>, Bound<'py, PyArray1<i64>>)> {
        let codes = py
            .detach(|| self.inner.admin.codes(&self.inner.catalog))
            .map_err(py_err)?;
        let vocab = PyDict::new(py);
        for (k, v) in &codes.vocab {
            vocab.set_item(k, v)?;
        }
        Ok((vocab, codes.claimants.clone(), arr(py, codes.country.clone())))
    }

    /// Country, disputed area, worldview and admin1 of each point: (cidx, cmode, area, csrc,
    /// view, applied, aidx, amode, foreign); csrc names the country pack's unit layer that
    /// decided the country (else None).
    fn admin_answer<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        order: Vec<String>,
    ) -> PyResult<Bound<'py, PyTuple>> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let order = Order::new(&order);
        let e = &self.inner;
        let a = py.detach(|| e.admin_answer(&order, &lat, &lon)).map_err(py_err)?;
        let csrc: Vec<Option<&str>> = a.csrc.iter().map(|s| s.map(|id| e.catalog.key(id))).collect();
        let applied: Vec<&str> = a.applied.iter().map(|&k| order.label(k)).collect();
        (
            arr(py, a.cidx),
            PyList::new(py, rule_names(&a.cmode))?,
            arr(py, a.area),
            PyList::new(py, csrc)?,
            arr(py, a.view),
            PyList::new(py, applied)?,
            arr(py, a.aidx),
            PyList::new(py, rule_names(&a.amode))?,
            arr(py, a.foreign),
        )
            .into_pyobject(py)
    }

    /// Whether any country pack's units can correct the country (crates/placewise-engine,
    /// borders.rs).
    fn has_borders(&self) -> bool {
        !self.inner.borders.is_empty()
    }

    /// The country packs' units applied to a handmade answer (cidx, cmode, area per point):
    /// (cidx, cmode, csrc). For tests of the rule's edges.
    #[allow(clippy::type_complexity)]
    fn borders_answer<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        cidx: I64s<'py>,
        cmode: &Bound<'py, PyAny>,
        area: I64s<'py>,
    ) -> PyResult<(Bound<'py, PyArray1<i64>>, Bound<'py, PyList>, Bound<'py, PyList>)> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let mut a = AdminAnswer::new(lat.len());
        a.cidx = values(&cidx).into_owned();
        a.cmode = rules(cmode)?;
        a.area = values(&area).into_owned();
        for n in [a.cidx.len(), a.cmode.len(), a.area.len()] {
            same_length(lat.len(), n)?;
        }
        let e = &self.inner;
        py.detach(|| e.borders.answer(&e.catalog, &e.admin, &mut a, &lat, &lon))
            .map_err(py_err)?;
        let csrc: Vec<Option<&str>> = a.csrc.iter().map(|s| s.map(|id| e.catalog.key(id))).collect();
        Ok((
            arr(py, a.cidx),
            PyList::new(py, rule_names(&a.cmode))?,
            PyList::new(py, csrc)?,
        ))
    }

    #[allow(clippy::type_complexity)]
    /// Per point (country polygon, disputed area or -1): the row the order reports it as (-1:
    /// none) and the order entry that decided.
    fn worldview_answer<'py>(
        &self,
        py: Python<'py>,
        order: Vec<String>,
        cidx: I64s<'py>,
        area: I64s<'py>,
    ) -> PyResult<Option<(Bound<'py, PyArray1<i64>>, Bound<'py, PyList>)>> {
        let Some(wv) = self.inner.admin.worldviews.as_ref() else {
            return Ok(None);
        };
        let (cidx, area) = (values(&cidx), values(&area));
        same_length(cidx.len(), area.len())?;
        let order = Order::new(&order);
        let (rows, applied) = wv.answer(&order, &cidx, &area);
        let applied: Vec<&str> = applied.iter().map(|&k| order.label(k)).collect();
        Ok(Some((arr(py, rows), PyList::new(py, applied)?)))
    }

    /// Whether any pack gives time zones (crates/placewise-engine, timezones.rs).
    fn has_timezones(&self) -> bool {
        self.inner.timezones.any()
    }

    /// The zone of each point the packs answer, and its source ("world/timezones:polygon"):
    /// None where none. `work`: the country packs' (country, points, finest unit per point).
    #[allow(clippy::too_many_arguments, clippy::type_complexity)]
    fn timezones<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        cidx: I64s<'py>,
        cmode: &Bound<'py, PyAny>,
        view: I64s<'py>,
        aidx: I64s<'py>,
        foreign: I64s<'py>,
        work: Vec<(String, I64s<'py>, I64s<'py>)>,
    ) -> PyResult<(Vec<Option<String>>, Vec<Option<String>>)> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let mut a = AdminAnswer::new(lat.len());
        a.cidx = values(&cidx).into_owned();
        a.cmode = rules(cmode)?;
        a.view = values(&view).into_owned();
        a.aidx = values(&aidx).into_owned();
        a.foreign = values(&foreign).into_owned();
        for n in [
            a.cidx.len(),
            a.cmode.len(),
            a.view.len(),
            a.aidx.len(),
            a.foreign.len(),
        ] {
            same_length(lat.len(), n)?;
        }
        if work.iter().any(|(_, pts, rows)| {
            values(pts).iter().any(|&p| p < 0 || p as usize >= lat.len())
                || values(pts).len() != values(rows).len()
        }) {
            return Err(PyValueError::new_err("work names points outside the batch"));
        }
        let work: Vec<Work> = work
            .iter()
            .filter_map(|(c, pts, rows)| {
                let country = match c.as_str() {
                    "US" => "US",
                    "CA" => "CA",
                    _ => return None,
                };
                Some(Work {
                    country,
                    pts: values(pts).iter().map(|&p| p as usize).collect(),
                    rows: values(rows).into_owned(),
                })
            })
            .collect();
        let e = &self.inner;
        let z = py
            .detach(|| e.timezones.answer(&e.catalog, &e.admin, &a, &lat, &lon, &work))
            .map_err(py_err)?;
        Ok((
            z.zone.into_iter().map(|z| z.map(|z| z.to_string())).collect(),
            z.source.into_iter().map(|s| s.map(|s| s.text())).collect(),
        ))
    }

    /// GeoNames cities per point: a dict of city, city_km, tz (rows), local and local_km
    /// (CITY_CANDIDATES per point), notable and notable_km (k_notable per point), flat.
    #[allow(clippy::too_many_arguments)]
    fn cities<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        near: bool,
        near_km: f64,
        k_notable: usize,
        cidx: I64s<'py>,
        view: I64s<'py>,
        aidx: I64s<'py>,
        foreign: I64s<'py>,
        tz_needed: PyReadonlyArray1<'py, bool>,
    ) -> PyResult<Option<Bound<'py, PyDict>>> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let mut a = AdminAnswer::new(lat.len());
        a.cidx = values(&cidx).into_owned();
        a.view = values(&view).into_owned();
        a.aidx = values(&aidx).into_owned();
        a.foreign = values(&foreign).into_owned();
        let tz_needed = values(&tz_needed).into_owned();
        for n in [
            a.cidx.len(),
            a.view.len(),
            a.aidx.len(),
            a.foreign.len(),
            tz_needed.len(),
        ] {
            same_length(lat.len(), n)?;
        }
        let e = &self.inner;
        let found = py
            .detach(|| -> Result<_, placewise_pack::Error> {
                let Some(c) = e.cities()? else { return Ok(None) };
                c.answer(
                    &e.catalog, &e.admin, &a, &lat, &lon, near, near_km, k_notable, &tz_needed,
                )
                .map(Some)
            })
            .map_err(py_err)?;
        let Some(c) = found else { return Ok(None) };
        let d = PyDict::new(py);
        d.set_item("city", arr(py, c.city))?;
        d.set_item("city_km", arr(py, c.city_km))?;
        d.set_item("tz", arr(py, c.tz))?;
        d.set_item("local", arr(py, c.local))?;
        d.set_item("local_km", arr(py, c.local_km))?;
        d.set_item("notable", arr(py, c.notable))?;
        d.set_item("notable_km", arr(py, c.notable_km))?;
        Ok(Some(d))
    }

    /// Per country polygon, the row the order reports it as (-1: none).
    fn resolve<'py>(&self, py: Python<'py>, order: Vec<String>) -> Option<Bound<'py, PyArray1<i64>>> {
        let wv = self.inner.admin.worldviews.as_ref()?;
        Some(arr(py, wv.resolve(&Order::new(&order))))
    }

    /// Far offshore, the nearest country's boundary: (row, km, lat, lon) per point.
    #[allow(clippy::type_complexity)]
    fn offshore<'py>(
        &self,
        py: Python<'py>,
        lat: F64s<'py>,
        lon: F64s<'py>,
        cidx: I64s<'py>,
    ) -> PyResult<(
        Bound<'py, PyArray1<i64>>,
        Bound<'py, PyArray1<f64>>,
        Bound<'py, PyArray1<f64>>,
        Bound<'py, PyArray1<f64>>,
    )> {
        let (lat, lon) = (values(&lat), values(&lon));
        same_length(lat.len(), lon.len())?;
        let mut a = AdminAnswer::new(lat.len());
        a.cidx = values(&cidx).into_owned();
        same_length(lat.len(), a.cidx.len())?;
        let e = &self.inner;
        let o = py
            .detach(|| e.admin.offshore(&e.catalog, &a, &lat, &lon))
            .map_err(py_err)?;
        let (at_lat, at_lon) = o.water_at.into_iter().unzip();
        Ok((
            arr(py, o.water),
            arr(py, o.water_km),
            arr(py, at_lat),
            arr(py, at_lon),
        ))
    }

    /// What a point's Disputed says: (name, claimants sorted, administered_by, [(view, code)]),
    /// or None. `admin1_name` names admin1 `ai` when the dispute is an admin1's foreign code.
    #[allow(clippy::type_complexity)]
    fn disputed(
        &self,
        ci: i64,
        area: i64,
        foreign: i64,
        applied: &str,
        admin1_name: String,
    ) -> Option<(String, Vec<String>, String, Vec<(String, String)>)> {
        let d = self
            .inner
            .admin
            .disputed(ci, area, foreign, applied, || admin1_name)?;
        Some((
            d.name,
            d.claimants.into_iter().collect(),
            d.administered_by,
            d.views,
        ))
    }
}
