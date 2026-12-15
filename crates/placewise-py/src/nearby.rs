//! The Engine's nearby answers (crates/placewise-engine: postal.rs, airports.rs, parks.rs,
//! water.rs, notable.rs) as NumPy arrays and layer keys; `engine.rs`'s methods call these.

use numpy::PyReadonlyArray1;
use placewise_engine::catalog::LayerId;
use placewise_engine::parks::Names;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList, PyTuple};

use crate::engine::{Inner, arr, rules};
use crate::pack::{py_err, same_length, values};

type F64s<'py> = PyReadonlyArray1<'py, f64>;
type I64s<'py> = PyReadonlyArray1<'py, i64>;
type Bools<'py> = PyReadonlyArray1<'py, bool>;

fn key(e: &Inner, id: LayerId) -> &str {
    e.catalog.key(id)
}

pub fn postal_layer(e: &Inner) -> PyResult<Option<String>> {
    Ok(e.postal().map_err(py_err)?.map(|p| key(e, p.layer).to_string()))
}

pub fn postal<'py>(
    py: Python<'py>,
    e: &Inner,
    lat: F64s<'py>,
    lon: F64s<'py>,
    iso2: Vec<String>,
    todo: Bools<'py>,
) -> PyResult<Option<Bound<'py, PyTuple>>> {
    let (lat, lon, todo) = (values(&lat), values(&lon), values(&todo));
    for n in [lon.len(), iso2.len(), todo.len()] {
        same_length(lat.len(), n)?;
    }
    let iso2: Vec<&str> = iso2.iter().map(String::as_str).collect();
    let found = py
        .detach(|| -> Result<_, placewise_pack::Error> {
            let Some(p) = e.postal()? else { return Ok(None) };
            p.answer(&e.catalog, &lat, &lon, &iso2, &todo).map(Some)
        })
        .map_err(py_err)?;
    let Some((rows, km)) = found else { return Ok(None) };
    Ok(Some((arr(py, rows), arr(py, km)).into_pyobject(py)?))
}

pub fn airports<'py>(
    py: Python<'py>,
    e: &Inner,
    lat: F64s<'py>,
    lon: F64s<'py>,
    reach_km: f64,
    large_km: f64,
    scheduled_only: bool,
) -> PyResult<Option<Bound<'py, PyTuple>>> {
    let (lat, lon) = (values(&lat), values(&lon));
    same_length(lat.len(), lon.len())?;
    let found = py
        .detach(|| -> Result<_, placewise_pack::Error> {
            let Some(a) = e.airports()? else { return Ok(None) };
            a.answer(&e.catalog, &lat, &lon, reach_km, large_km, scheduled_only)
                .map(Some)
        })
        .map_err(py_err)?;
    let Some(a) = found else { return Ok(None) };
    Ok(Some(
        (arr(py, a.row), arr(py, a.km), arr(py, a.at)).into_pyobject(py)?,
    ))
}

pub fn park_layers(e: &Inner) -> PyResult<Vec<(String, bool)>> {
    Ok(match e.parks().map_err(py_err)? {
        Some(p) => p
            .layers
            .iter()
            .map(|l| (key(e, l.layer).to_string(), l.point))
            .collect(),
        None => Vec::new(),
    })
}

/// Parks per point: ((count, layer, row) within, (count, layer, row, km) near), flat; `layer`
/// indexes park_layers().
#[allow(clippy::too_many_arguments)]
pub fn parks<'py>(
    py: Python<'py>,
    e: &Inner,
    lat: F64s<'py>,
    lon: F64s<'py>,
    near: bool,
    tier_km: Vec<f64>,
    named: Vec<Bools<'py>>,
    key_rows: Vec<I64s<'py>>,
    key_ids: Vec<I64s<'py>>,
) -> PyResult<Option<Bound<'py, PyTuple>>> {
    let (lat, lon) = (values(&lat), values(&lon));
    same_length(lat.len(), lon.len())?;
    let named: Vec<_> = named.iter().map(values).collect();
    let key_rows: Vec<_> = key_rows.iter().map(values).collect();
    let key_ids: Vec<_> = key_ids.iter().map(values).collect();
    let Some(p) = py.detach(|| e.parks()).map_err(py_err)? else {
        return Ok(None);
    };
    let n = p.layers.len();
    if named.len() != n || key_rows.len() != n || key_ids.len() != n {
        return Err(PyValueError::new_err(
            "names for every park layer, in park_layers() order",
        ));
    }
    for (l, pl) in p.layers.iter().enumerate() {
        let rows = &key_rows[l];
        let count = e.catalog.count(pl.layer);
        if named[l].len() != count
            || rows.len() != key_ids[l].len()
            || rows.windows(2).any(|w| w[0] > w[1])
            || rows.iter().any(|&r| r < 0 || r as usize >= count)
        {
            return Err(PyValueError::new_err(format!(
                "park layer {}'s names: one flag per row, keys sorted by row",
                key(e, pl.layer)
            )));
        }
    }
    let names = Names {
        named: named.iter().map(|v| &v[..]).collect(),
        keys: key_rows
            .iter()
            .zip(&key_ids)
            .map(|(r, i)| (&r[..], &i[..]))
            .collect(),
    };
    let a = py
        .detach(|| p.answer(&e.catalog, &lat, &lon, near, &tier_km, &names))
        .map_err(py_err)?;
    let (mut wn, mut wl, mut wr) = (Vec::new(), Vec::new(), Vec::new());
    for w in &a.within {
        wn.push(w.len() as i64);
        wl.extend(w.iter().map(|f| f.layer as i64));
        wr.extend(w.iter().map(|f| f.row as i64));
    }
    let (mut nn, mut nl, mut nr, mut nk) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    for v in &a.near {
        nn.push(v.len() as i64);
        nl.extend(v.iter().map(|f| f.layer as i64));
        nr.extend(v.iter().map(|f| f.row as i64));
        nk.extend(v.iter().map(|f| f.km));
    }
    let within = (arr(py, wn), arr(py, wl), arr(py, wr));
    let near = (arr(py, nn), arr(py, nl), arr(py, nr), arr(py, nk));
    Ok(Some((within, near).into_pyobject(py)?))
}

pub fn water_layers<'py>(py: Python<'py>, e: &Inner) -> PyResult<Bound<'py, PyDict>> {
    use placewise_engine::consts::{LAKES, MARINE, RESERVOIRS, RIVERS};
    let d = PyDict::new(py);
    if e.water().map_err(py_err)?.is_some() {
        for name in [MARINE, LAKES, RESERVOIRS, RIVERS] {
            if let Some(id) = e.catalog.first(name) {
                d.set_item(name, key(e, id))?;
            }
        }
    }
    Ok(d)
}

/// The water of each point: a dict of key (the layer of the water it is on, None: none), row,
/// km, at_lat, at_lon, snapped, surface, and near: [(key, rows, km)] per layer searched.
#[allow(clippy::too_many_arguments)]
pub fn water<'py>(
    py: Python<'py>,
    e: &Inner,
    lat: F64s<'py>,
    lon: F64s<'py>,
    cmode: &Bound<'py, PyAny>,
    water_km: F64s<'py>,
    at_lat: F64s<'py>,
    at_lon: F64s<'py>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    let (lat, lon, water_km) = (values(&lat), values(&lon), values(&water_km));
    let (at_lat, at_lon) = (values(&at_lat), values(&at_lon));
    let cmode = rules(cmode)?;
    for n in [lon.len(), cmode.len(), water_km.len(), at_lat.len(), at_lon.len()] {
        same_length(lat.len(), n)?;
    }
    let at: Vec<(f64, f64)> = at_lat.iter().copied().zip(at_lon.iter().copied()).collect();
    let found = py
        .detach(|| -> Result<_, placewise_pack::Error> {
            let Some(w) = e.water()? else { return Ok(None) };
            w.answer(&e.catalog, &lat, &lon, &cmode, &water_km, &at).map(Some)
        })
        .map_err(py_err)?;
    let Some(a) = found else { return Ok(None) };
    let d = PyDict::new(py);
    let keys: Vec<Option<&str>> = a.layer.iter().map(|l| l.map(|id| key(e, id))).collect();
    d.set_item("key", PyList::new(py, keys)?)?;
    d.set_item("row", arr(py, a.row))?;
    d.set_item("km", arr(py, a.km))?;
    let (at_lat, at_lon): (Vec<f64>, Vec<f64>) = a.at.into_iter().unzip();
    d.set_item("at_lat", arr(py, at_lat))?;
    d.set_item("at_lon", arr(py, at_lon))?;
    d.set_item("snapped", arr(py, a.snapped))?;
    d.set_item("surface", arr(py, a.surface))?;
    let near = PyList::empty(py);
    for (id, rows, km) in a.near {
        near.append((key(e, id), arr(py, rows), arr(py, km)))?;
    }
    d.set_item("near", near)?;
    Ok(Some(d))
}

/// Notable places per point: (count per point, key, row, km per place), flat, nearest first.
pub fn notable<'py>(
    py: Python<'py>,
    e: &Inner,
    lat: F64s<'py>,
    lon: F64s<'py>,
) -> PyResult<Option<Bound<'py, PyTuple>>> {
    let (lat, lon) = (values(&lat), values(&lon));
    same_length(lat.len(), lon.len())?;
    let found = py
        .detach(|| -> Result<_, placewise_pack::Error> { Ok(e.notable()?.map(|nb| nb.answer(&lat, &lon))) })
        .map_err(py_err)?;
    let Some(per_point) = found else { return Ok(None) };
    let (mut count, mut keys, mut rows, mut km) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    for found in &per_point {
        count.push(found.len() as i64);
        for f in found {
            keys.push(key(e, f.layer));
            rows.push(f.row as i64);
            km.push(f.km);
        }
    }
    let out = (arr(py, count), PyList::new(py, keys)?, arr(py, rows), arr(py, km));
    Ok(Some(out.into_pyobject(py)?))
}
