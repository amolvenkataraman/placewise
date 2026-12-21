//! Retired ids (docs/pack-format.md, "Retired ids"): the ids a release no longer has, each with
//! its successor or none, carried by the pack that retired them for a bounded window of releases.
//!
//! [`resolve`] is the one resolver every client goes through: `get()` follows a retired id to its
//! successor and says it did, and override rules naming a retired id are rewritten to name the
//! successor.

use std::collections::BTreeMap;

use crate::container::{Container, ContainerExt};
use crate::error::Error;

const IDS: &str = "retired/id";
const TO: &str = "retired/to";
const NOTE: &str = "retired/note";
const STRINGS: &str = "retired/strings";

/// How many successors in a row [`resolve`] follows (an id retired twice within the window); a
/// longer chain, or a cycle, is cut there and answers the id reached.
pub const MAX_HOPS: usize = 8;

/// What a retired id is now.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Redirect {
    /// The retired id asked for.
    pub from: String,
    /// Its successor, an id of the release; None: it has none.
    pub to: Option<String>,
    /// The table's note on the last step ("" for none): why there is no successor, or how it was
    /// found.
    pub note: String,
}

/// One pack's table of retired ids.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Retired {
    entries: BTreeMap<String, (Option<String>, String)>,
}

impl Retired {
    /// The table of a pack's `retired/*` sections; None when it has none (every pack but the one
    /// that retired ids, and every pack past the table's window).
    pub fn read<C: Container + ?Sized>(c: &C) -> Result<Option<Self>, Error> {
        if c.array(IDS)?.is_none() {
            return Ok(None);
        }
        let ids = c.vector::<u32>(IDS, None)?;
        let n = ids.len() as u64;
        let to = c.vector::<u32>(TO, Some(n))?;
        let note = c.vector::<u32>(NOTE, Some(n))?;
        let blob = c
            .blob(STRINGS)?
            .ok_or_else(|| Error::Format(format!("{STRINGS}: missing")))?;
        let text = |at: u32| -> Result<String, Error> {
            let at = at as usize;
            let rest = blob
                .get(at..)
                .ok_or_else(|| Error::Format(format!("{STRINGS}: offset {at} out of range")))?;
            let end = rest
                .iter()
                .position(|&b| b == 0)
                .ok_or_else(|| Error::Format(format!("{STRINGS}: no NUL after {at}")))?;
            std::str::from_utf8(&rest[..end])
                .map(str::to_string)
                .map_err(|e| Error::Format(format!("{STRINGS}: {e}")))
        };
        let mut entries = BTreeMap::new();
        for i in 0..ids.len() {
            let id = text(ids[i])?;
            if id.is_empty() {
                return Err(Error::Format(format!("{IDS}: entry {i} has no id")));
            }
            let successor = text(to[i])?;
            let successor = (!successor.is_empty()).then_some(successor);
            if entries.insert(id, (successor, text(note[i])?)).is_some() {
                return Err(Error::Format(format!("{IDS}: entry {i} repeats an id")));
            }
        }
        Ok(Some(Self { entries }))
    }

    /// A table of `(id, successor, note)` entries (tests, and tables built in memory).
    pub fn from_entries<I, S>(entries: I) -> Self
    where
        I: IntoIterator<Item = (S, Option<S>, S)>,
        S: Into<String>,
    {
        let entries = entries
            .into_iter()
            .map(|(id, to, note)| (id.into(), (to.map(Into::into), note.into())))
            .collect();
        Self { entries }
    }

    /// The successor (None: none) and note of retired id `id`; None when this table doesn't
    /// retire it.
    pub fn get(&self, id: &str) -> Option<(Option<&str>, &str)> {
        self.entries
            .get(id)
            .map(|(to, note)| (to.as_deref(), note.as_str()))
    }

    /// How many ids the table retires.
    pub fn len(&self) -> usize {
        self.entries.len()
    }

    /// Whether it retires none.
    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    /// Every entry, in id order: (id, successor, note).
    pub fn iter(&self) -> impl Iterator<Item = (&str, Option<&str>, &str)> {
        self.entries
            .iter()
            .map(|(id, (to, note))| (id.as_str(), to.as_deref(), note.as_str()))
    }
}

/// `id` followed through `tables` (the open packs' tables, in pack order: the first that retires
/// an id answers for it): None when none retires it, else its successor, followed again while that
/// is retired too (at most [`MAX_HOPS`] steps), or none.
pub fn resolve<'a, I>(tables: I, id: &str) -> Option<Redirect>
where
    I: IntoIterator<Item = &'a Retired>,
{
    let tables: Vec<&Retired> = tables.into_iter().collect();
    let step = |id: &str| tables.iter().find_map(|t| t.get(id));
    let (mut to, mut note) = step(id)?;
    let mut hops = 1;
    while let Some(next) = to
        && hops < MAX_HOPS
        && next != id
        && let Some((then, why)) = step(next)
    {
        (to, note) = (then, why);
        hops += 1;
    }
    Some(Redirect {
        from: id.to_string(),
        to: to.map(str::to_string),
        note: note.to_string(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn table() -> Retired {
        Retired::from_entries([
            ("lgd:state:29", Some("iso:IN-KA"), ""),
            ("lgd:ulb:1", None, "ambiguous"),
            ("old:a", Some("old:b"), "first"),
            ("old:b", Some("new:c"), "second"),
            ("loop:a", Some("loop:b"), ""),
            ("loop:b", Some("loop:a"), ""),
        ])
    }

    #[test]
    fn resolves_a_retired_id_to_its_successor() {
        let t = table();
        let r = resolve([&t], "lgd:state:29").unwrap();
        assert_eq!(r.from, "lgd:state:29");
        assert_eq!(r.to.as_deref(), Some("iso:IN-KA"));
        assert_eq!(resolve([&t], "iso:IN-KA"), None);
    }

    #[test]
    fn an_id_with_no_successor_says_why() {
        let t = table();
        let r = resolve([&t], "lgd:ulb:1").unwrap();
        assert_eq!(r.to, None);
        assert_eq!(r.note, "ambiguous");
    }

    #[test]
    fn follows_a_chain_and_stops_at_a_cycle() {
        let t = table();
        assert_eq!(resolve([&t], "old:a").unwrap().to.as_deref(), Some("new:c"));
        let r = resolve([&t], "loop:a").unwrap();
        assert!(r.to.is_some(), "a cycle ends at an id, not nowhere");
    }

    #[test]
    fn the_first_table_that_retires_an_id_answers() {
        let a = Retired::from_entries([("x", Some("a"), "")]);
        let b = Retired::from_entries([("x", Some("b"), "")]);
        assert_eq!(resolve([&a, &b], "x").unwrap().to.as_deref(), Some("a"));
    }
}
