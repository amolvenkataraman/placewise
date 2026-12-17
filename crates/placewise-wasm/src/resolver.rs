//! The pack resolver (#21) for npm: `placewise-store`'s, the code `placewise data plan` runs, over
//! JSON text. Never throws: a refusal is `{"error": message, "mixed_version": bool}`, which the
//! TypeScript wrapper raises as a `ResolveError`.

use serde_json::{Value, json};

/// The resolution of `index` (index-v3.json) for `preferences`, with `installed` (`{name:
/// version}`, or empty), as JSON text.
pub fn resolve_packs(index: &str, preferences: &str, installed: &str, allow_replace: bool) -> String {
    let parse = |text: &str, what: &str| -> Result<Value, String> {
        if text.trim().is_empty() {
            return Ok(Value::Null);
        }
        serde_json::from_str(text).map_err(|e| format!("{what}: {e}"))
    };
    let parsed = parse(index, "index").and_then(|i| {
        Ok((
            i,
            parse(preferences, "preferences")?,
            parse(installed, "installed")?,
        ))
    });
    let out = match parsed {
        Err(message) => json!({"error": message, "mixed_version": false}),
        Ok((index, prefs, installed)) => {
            match placewise_store::resolver::resolve_json(&index, &prefs, &installed, allow_replace) {
                Ok(resolution) => resolution,
                Err(e) => json!({"error": e.message, "mixed_version": e.mixed_version}),
            }
        }
    };
    out.to_string()
}
