//! Fuzzy matching over a name index: padded character trigram postings (read from the pack, or
//! built in memory for packs written before they were stored), then a bounded
//! Damerau-Levenshtein distance (docs/pack-format-schema2.md, "Fuzzy matching").

use std::borrow::Cow;
use std::collections::{BTreeMap, VecDeque};
use std::sync::{Arc, Mutex};

use placewise_pack::KeyTable;

use crate::consts::{
    FUZZY_EDIT_POOL, FUZZY_MAX_EDIT_RATIO, FUZZY_MIN_SHARED, TRIGRAM_KEEP_MIN, TRIGRAM_KEEP_TOTAL,
};
use crate::index::Num;

/// Each key's length in characters.
pub fn char_lengths(table: &KeyTable<'_>) -> Vec<u32> {
    (0..table.len())
        .map(|k| table.key(k).chars().count() as u32)
        .collect()
}

fn code(a: char, b: char, c: char) -> u64 {
    (u64::from(a as u32) << 42) | (u64::from(b as u32) << 21) | u64::from(c as u32)
}

/// The distinct trigram codes of a key or query, ascending.
fn trigrams(text: &str) -> Vec<u64> {
    let mut padded = vec![' '];
    padded.extend(text.chars());
    padded.push(' ');
    let mut out: Vec<u64> = padded.windows(3).map(|w| code(w[0], w[1], w[2])).collect();
    out.sort_unstable();
    out.dedup();
    out
}

/// Postings built in memory from the keys.
pub struct Built {
    codes: Vec<u64>,
    start: Vec<usize>,
    postings: Vec<u32>,
    /// distinct trigrams per key
    pub sizes: Vec<u32>,
}

impl Built {
    pub fn new(table: &KeyTable<'_>, _lengths: &[u32]) -> Self {
        let mut pairs: Vec<(u64, u32)> = Vec::new();
        let mut sizes = Vec::with_capacity(table.len());
        for k in 0..table.len() {
            let mine = trigrams(table.key(k));
            sizes.push(mine.len() as u32);
            pairs.extend(mine.into_iter().map(|c| (c, k as u32)));
        }
        pairs.sort_unstable();
        let mut codes = Vec::new();
        let mut start = Vec::new();
        for (i, &(c, _)) in pairs.iter().enumerate() {
            if codes.last() != Some(&c) {
                codes.push(c);
                start.push(i);
            }
        }
        start.push(pairs.len());
        Self {
            codes,
            start,
            postings: pairs.into_iter().map(|(_, k)| k).collect(),
            sizes,
        }
    }
}

/// Decoded postings of common trigrams, kept: many queries read them, and decoding costs more
/// than finding them. At least TRIGRAM_KEEP_MIN keys each, TRIGRAM_KEEP_TOTAL in all, the oldest
/// dropped first.
#[derive(Default)]
pub struct Kept(Mutex<KeptInner>);

#[derive(Default)]
struct KeptInner {
    by_trigram: BTreeMap<usize, Arc<Vec<u32>>>,
    order: VecDeque<usize>,
    total: usize,
}

/// Where a pack's postings are.
pub enum Postings<'a> {
    Packed {
        codes: Cow<'a, [u64]>,
        counts: Cow<'a, [i32]>,
        start: Num<'a>,
        blob: Cow<'a, [u8]>,
        kept: &'a Kept,
    },
    Built(&'a Built),
}

impl Postings<'_> {
    fn codes(&self) -> &[u64] {
        match self {
            Self::Packed { codes, .. } => codes,
            Self::Built(b) => &b.codes,
        }
    }

    fn count(&self, t: usize) -> usize {
        match self {
            Self::Packed { counts, .. } => counts[t] as usize,
            Self::Built(b) => b.start[t + 1] - b.start[t],
        }
    }

    /// The keys holding trigram `t`, ascending.
    fn posting(&self, t: usize) -> Arc<Vec<u32>> {
        match self {
            Self::Built(b) => Arc::new(b.postings[b.start[t]..b.start[t + 1]].to_vec()),
            Self::Packed {
                start, blob, kept, ..
            } => {
                if let Some(found) = kept.0.lock().ok().and_then(|k| k.by_trigram.get(&t).cloned()) {
                    return found;
                }
                let (a, b) = (start.get(t) as usize, start.get(t + 1) as usize);
                let found = Arc::new(unvarint_deltas(blob.get(a..b).unwrap_or(&[])));
                if found.len() >= TRIGRAM_KEEP_MIN {
                    if let Ok(mut k) = kept.0.lock() {
                        if k.by_trigram.insert(t, Arc::clone(&found)).is_none() {
                            k.order.push_back(t);
                            k.total += found.len();
                        }
                        while k.total > TRIGRAM_KEEP_TOTAL {
                            let Some(old) = k.order.pop_front() else { break };
                            if let Some(v) = k.by_trigram.remove(&old) {
                                k.total -= v.len();
                            }
                        }
                    }
                }
                found
            }
        }
    }
}

/// (key, match_score) of the keys within the edit bound of `q`: they share at least
/// FUZZY_MIN_SHARED of its distinct trigrams, the best FUZZY_EDIT_POOL by overlap (Jaccard; ties
/// to the lower key) are measured, and match_score = 1 - edits / the longer length.
pub fn near(
    q: &str,
    table: &KeyTable<'_>,
    lengths: &[u32],
    sizes: &[u32],
    postings: &Postings<'_>,
) -> Vec<(usize, f64)> {
    let codes = postings.codes();
    if codes.is_empty() {
        return Vec::new();
    }
    let mine = trigrams(q);
    let mut at: Vec<usize> = mine.iter().filter_map(|c| codes.binary_search(c).ok()).collect();
    let need = ((FUZZY_MIN_SHARED * mine.len() as f64).ceil() as usize).max(1);
    if at.is_empty() || at.len() < need {
        return Vec::new();
    }
    // a key holding `need` of them holds one of the rarest len(at) - need + 1
    at.sort_by_key(|&t| postings.count(t));
    let (rare, common) = at.split_at(at.len() - need + 1);
    let mut gathered: Vec<u32> = Vec::new();
    for &t in rare {
        gathered.extend_from_slice(&postings.posting(t));
    }
    gathered.sort_unstable();
    let mut keys: Vec<(u32, usize)> = Vec::new();
    for k in gathered {
        match keys.last_mut() {
            Some((last, n)) if *last == k => *n += 1,
            _ => keys.push((k, 1)),
        }
    }
    for &t in common {
        let posting = postings.posting(t);
        for (k, n) in &mut keys {
            if posting.binary_search(k).is_ok() {
                *n += 1;
            }
        }
    }
    let qlen = q.chars().count();
    let mut pool: Vec<(u32, f64)> = keys
        .into_iter()
        .filter(|&(k, shared)| {
            let len = lengths[k as usize] as usize;
            let bound = (FUZZY_MAX_EDIT_RATIO * len.max(qlen) as f64) as usize;
            shared >= need && len.abs_diff(qlen) <= bound
        })
        .map(|(k, shared)| {
            let union = mine.len() + sizes[k as usize] as usize - shared;
            (k, shared as f64 / union as f64)
        })
        .collect();
    if pool.len() > FUZZY_EDIT_POOL {
        pool.sort_by(|a, b| b.1.total_cmp(&a.1).then(a.0.cmp(&b.0)));
        pool.truncate(FUZZY_EDIT_POOL);
        pool.sort_by_key(|p| p.0);
    }
    let qc: Vec<char> = q.chars().collect();
    let mut out = Vec::new();
    for (k, _) in pool {
        let other: Vec<char> = table.key(k as usize).chars().collect();
        let longer = qc.len().max(other.len());
        let limit = (FUZZY_MAX_EDIT_RATIO * longer as f64) as usize;
        let edits = edit_distance(&qc, &other, limit);
        if edits <= limit {
            out.push((k as usize, 1.0 - edits as f64 / longer as f64));
        }
    }
    out
}

/// A posting's varints (7 bits a byte, low first), each after the first a difference from the
/// one before.
fn unvarint_deltas(bytes: &[u8]) -> Vec<u32> {
    let mut out = Vec::new();
    let (mut value, mut shift, mut last) = (0u64, 0u32, 0u64);
    for &b in bytes {
        value |= u64::from(b & 0x7f) << shift;
        shift += 7;
        if b & 0x80 == 0 {
            last = if out.is_empty() { value } else { last + value };
            out.push(last as u32);
            value = 0;
            shift = 0;
        }
    }
    out
}

/// Damerau-Levenshtein distance (optimal string alignment) between a and b, or limit + 1 once it
/// must exceed `limit`; only the band |i - j| <= limit is filled.
pub fn edit_distance(a: &[char], b: &[char], limit: usize) -> usize {
    if a == b {
        return 0;
    }
    let (n, m) = (a.len(), b.len());
    if n.abs_diff(m) > limit {
        return limit + 1;
    }
    let big = limit + 1;
    let mut before: Vec<usize> = vec![big; m + 1];
    let mut prev: Vec<usize> = (0..=m).map(|j| if j <= limit { j } else { big }).collect();
    for i in 1..=n {
        let ca = a[i - 1];
        let mut cur = vec![big; m + 1];
        if i <= limit {
            cur[0] = i;
        }
        let mut low = cur[0];
        for j in i.saturating_sub(limit).max(1)..=m.min(i + limit) {
            let cb = b[j - 1];
            let mut v = (prev[j] + 1)
                .min(cur[j - 1] + 1)
                .min(prev[j - 1] + usize::from(ca != cb));
            if i > 1 && j > 1 && ca == b[j - 2] && a[i - 2] == cb {
                v = v.min(before[j - 2] + 1);
            }
            cur[j] = v;
            low = low.min(v);
        }
        if low > limit {
            return big;
        }
        before = std::mem::replace(&mut prev, cur);
    }
    if prev[m] <= limit { prev[m] } else { big }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn d(a: &str, b: &str, limit: usize) -> usize {
        let (a, b): (Vec<char>, Vec<char>) = (a.chars().collect(), b.chars().collect());
        edit_distance(&a, &b, limit)
    }

    #[test]
    fn distances() {
        assert_eq!(d("toronto", "torono", 2), 1);
        assert_eq!(d("toronto", "totonro", 3), 2);
        assert_eq!(d("ab", "ba", 1), 1);
        assert_eq!(d("kitten", "sitting", 2), 3);
        assert_eq!(d("kitten", "sitting", 3), 3);
        assert_eq!(d("same", "same", 0), 0);
    }

    #[test]
    fn trigram_codes() {
        assert_eq!(trigrams("ab").len(), 2);
        assert_eq!(trigrams("banana").len(), 5); // " ba", "ban", "ana", "nan", "na " ("ana" twice)
    }
}
