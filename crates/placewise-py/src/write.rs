//! `placewise._core.write_pw`: the schema-3 writer (crates/placewise-packwrite) for packbuild.

use std::path::PathBuf;

use placewise_pack::pw::format::SectionType;
use placewise_packwrite::{Input, Options, write};
use pyo3::exceptions::{PyOSError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::PyBytes;

/// Write a schema-3 pack to `out` (created new): `manifest` is its JSON text, `sections` every
/// other section as (name, dtype code, shape, data). Returns the writer's report as JSON text.
#[pyfunction]
#[pyo3(signature = (manifest, sections, out, level=19, frame_hash_bytes=16, compress=true, dictionaries=true, threads=1))]
#[allow(clippy::too_many_arguments)]
pub fn write_pw(
    py: Python<'_>,
    manifest: &str,
    sections: Vec<(String, u8, Vec<u64>, Bound<'_, PyBytes>)>,
    out: PathBuf,
    level: i32,
    frame_hash_bytes: usize,
    compress: bool,
    dictionaries: bool,
    threads: usize,
) -> PyResult<String> {
    let manifest: serde_json::Value =
        serde_json::from_str(manifest).map_err(|e| PyValueError::new_err(format!("manifest: {e}")))?;
    let mut inputs = Vec::with_capacity(sections.len());
    for (name, code, shape, data) in sections {
        let ty = SectionType::from_code(code)
            .ok_or_else(|| PyValueError::new_err(format!("{name}: dtype code {code}")))?;
        inputs.push(Input {
            name,
            ty,
            shape,
            data: data.as_bytes().to_vec(),
        });
    }
    let options = Options {
        level,
        frame_hash_bytes,
        compress,
        dictionaries,
        threads: threads.max(1),
        ..Options::default()
    };
    let report = py.detach(|| -> PyResult<_> {
        let file = std::fs::File::create_new(&out)
            .map_err(|e| PyOSError::new_err(format!("{}: {e}", out.display())))?;
        let mut w = std::io::BufWriter::with_capacity(1 << 20, file);
        let report =
            write(&manifest, inputs, &options, &mut w).map_err(|e| PyValueError::new_err(e.to_string()))?;
        use std::io::Write;
        w.flush().map_err(|e| PyOSError::new_err(e.to_string()))?;
        Ok(report)
    })?;
    Ok(report_json(&report))
}

/// Write pack `src` (a `.pw` file) again to `out` (created new) with its prebuilt indexes
/// (docs/pack-format.md, "Prebuilt indexes"), computed from its own points and vertices: the
/// layers' trees, and with `per_feature` every feature's border tree and bands too; every other
/// section keeps its bytes. Returns the writer's report as JSON text, as `write_pw`.
#[pyfunction]
#[pyo3(signature = (src, out, level=19, compress=true, dictionaries=true, threads=1, per_feature=false))]
#[allow(clippy::too_many_arguments)]
pub fn add_prebuilt(
    py: Python<'_>,
    src: PathBuf,
    out: PathBuf,
    level: i32,
    compress: bool,
    dictionaries: bool,
    threads: usize,
    per_feature: bool,
) -> PyResult<String> {
    use placewise_pack::pw::{Options as PwOptions, Pw};
    let options = Options {
        level,
        compress,
        dictionaries,
        threads: threads.max(1),
        ..Options::default()
    };
    let report = py.detach(|| -> PyResult<_> {
        let open = || -> Result<Pw<placewise_files::Mapped>, placewise_pack::Error> {
            Pw::open_with(placewise_files::map_file(&src)?, PwOptions::default())
        };
        let pack =
            placewise_pack::Pack::open(open().map_err(crate::pack::py_err)?).map_err(crate::pack::py_err)?;
        let which = placewise_pack::prebuilt::Which {
            per_feature,
            ..placewise_pack::prebuilt::Which::LAYER_TREES
        };
        let prebuilt = placewise_pack::prebuilt::sections(&pack, which).map_err(crate::pack::py_err)?;
        drop(pack);
        let pw = open().map_err(crate::pack::py_err)?;
        let (manifest, inputs) = placewise_packwrite::inputs_with_prebuilt(&pw, prebuilt)
            .map_err(|e| PyValueError::new_err(e.to_string()))?;
        let file = std::fs::File::create_new(&out)
            .map_err(|e| PyOSError::new_err(format!("{}: {e}", out.display())))?;
        let mut w = std::io::BufWriter::with_capacity(1 << 20, file);
        let report =
            write(&manifest, inputs, &options, &mut w).map_err(|e| PyValueError::new_err(e.to_string()))?;
        use std::io::Write;
        w.flush().map_err(|e| PyOSError::new_err(e.to_string()))?;
        Ok(report)
    })?;
    Ok(report_json(&report))
}

/// The writer's report as JSON text.
fn report_json(report: &placewise_packwrite::Report) -> String {
    let sections: Vec<serde_json::Value> = report
        .sections
        .iter()
        .map(|s| {
            serde_json::json!({
                "name": s.name, "role": s.role, "raw_bytes": s.raw_bytes, "stored_bytes": s.stored_bytes,
                "codec": s.codec, "frames": s.frames,
                "tried": s.tried.iter().map(|(c, b)| serde_json::json!([c, b])).collect::<Vec<_>>(),
            })
        })
        .collect();
    let doc = serde_json::json!({
        "file_bytes": report.file_bytes,
        "head_bytes": report.head_bytes,
        "dir_bytes": report.dir_bytes,
        "dir_sha256": report.dir_sha256,
        "sha256": report.sha256,
        "raw_bytes": report.raw_bytes,
        "dictionaries": report.dictionaries.iter().map(|(n, b)| serde_json::json!([n, b])).collect::<Vec<_>>(),
        "sections": sections,
    });
    doc.to_string()
}
