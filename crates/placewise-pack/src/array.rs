//! Typed arrays over a pack's bytes: element types, and viewing little-endian bytes as `&[T]`
//! without copying where the bytes are aligned (copying, never failing, where they aren't).

use std::borrow::Cow;

use crate::error::Error;

/// The element type of an array (the `.npy` dtypes a pack uses; schema 3's `dtype` codes).
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub enum Dtype {
    U1,
    I1,
    U2,
    I2,
    U4,
    I4,
    U8,
    I8,
    F4,
    F8,
    /// One byte, 0 or 1.
    Bool,
}

impl Dtype {
    /// Bytes per element.
    pub fn size(self) -> usize {
        match self {
            Self::U1 | Self::I1 | Self::Bool => 1,
            Self::U2 | Self::I2 => 2,
            Self::U4 | Self::I4 | Self::F4 => 4,
            Self::U8 | Self::I8 | Self::F8 => 8,
        }
    }

    /// The type of a `.npy` `descr` (`<i4`, `|u1`, `|b1` ...); None for anything else, including
    /// big-endian data.
    pub fn from_descr(descr: &str) -> Option<Self> {
        let (order, code) = descr.split_at(descr.len().min(1));
        let little = matches!(order, "<" | "|" | "=");
        Some(match (code, little) {
            ("u1", true) => Self::U1,
            ("i1", true) => Self::I1,
            ("b1", true) => Self::Bool,
            ("u2", true) => Self::U2,
            ("i2", true) => Self::I2,
            ("u4", true) => Self::U4,
            ("i4", true) => Self::I4,
            ("u8", true) => Self::U8,
            ("i8", true) => Self::I8,
            ("f4", true) => Self::F4,
            ("f8", true) => Self::F8,
            _ => return None,
        })
    }

    /// The pack field type of the same name (`layer.json` `fields.*.type`).
    pub fn from_field_type(ty: &str) -> Option<Self> {
        Some(match ty {
            "u1" => Self::U1,
            "i1" => Self::I1,
            "u2" => Self::U2,
            "i2" => Self::I2,
            "u4" => Self::U4,
            "i4" => Self::I4,
            "u8" => Self::U8,
            "i8" => Self::I8,
            "f4" => Self::F4,
            "f8" => Self::F8,
            "bool" => Self::Bool,
            _ => return None,
        })
    }
}

/// An element type arrays can be read as.
pub trait Element: bytemuck::Pod {
    /// The dtype whose bytes this type reads.
    const DTYPE: Dtype;
    /// One element from its little-endian bytes (`DTYPE.size()` of them).
    fn from_le(bytes: &[u8]) -> Self;
}

macro_rules! element {
    ($t:ty, $d:ident) => {
        impl Element for $t {
            const DTYPE: Dtype = Dtype::$d;
            fn from_le(bytes: &[u8]) -> Self {
                <$t>::from_le_bytes(bytes.try_into().expect("one element's bytes"))
            }
        }
    };
}

element!(u8, U1);
element!(i8, I1);
element!(u16, U2);
element!(i16, I2);
element!(u32, U4);
element!(i32, I4);
element!(u64, U8);
element!(i64, I8);
element!(f32, F4);
element!(f64, F8);

/// `bytes` (little-endian elements of `T`) as `[T]`: borrowed when aligned on a little-endian
/// target, else decoded into a copy.
pub fn cast<T: Element>(bytes: Cow<'_, [u8]>) -> Cow<'_, [T]> {
    if let Cow::Borrowed(b) = bytes {
        if cfg!(target_endian = "little") {
            if let Ok(s) = bytemuck::try_cast_slice::<u8, T>(b) {
                return Cow::Borrowed(s);
            }
        }
    }
    let size = core::mem::size_of::<T>();
    Cow::Owned(bytes.chunks_exact(size).map(T::from_le).collect())
}

/// An array's dtype and shape, and where its bytes are in its source.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ArrayInfo {
    pub dtype: Dtype,
    pub shape: Vec<u64>,
    /// Offset of the first element in the source.
    pub offset: u64,
}

impl ArrayInfo {
    /// Number of elements.
    pub fn len(&self) -> u64 {
        self.shape.iter().product()
    }

    /// Whether it has no elements.
    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    /// Bytes of data.
    pub fn byte_len(&self) -> Result<usize, Error> {
        self.len()
            .checked_mul(self.dtype.size() as u64)
            .and_then(|n| usize::try_from(n).ok())
            .ok_or_else(|| Error::Format(format!("array of shape {:?} is too large", self.shape)))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descrs() {
        assert_eq!(Dtype::from_descr("<i4"), Some(Dtype::I4));
        assert_eq!(Dtype::from_descr("|u1"), Some(Dtype::U1));
        assert_eq!(Dtype::from_descr("|b1"), Some(Dtype::Bool));
        assert_eq!(Dtype::from_descr(">i4"), None);
        assert_eq!(Dtype::from_descr("<U5"), None);
        assert_eq!(Dtype::from_descr(""), None);
    }

    #[test]
    fn casts_borrow_when_aligned_and_copy_when_not() {
        let words: Vec<u32> = vec![1, 0x0102_0304, u32::MAX];
        let bytes: &[u8] = bytemuck::cast_slice(&words);
        let typed = cast::<u32>(Cow::Borrowed(bytes));
        assert!(matches!(typed, Cow::Borrowed(_)));
        assert_eq!(&*typed, &words[..]);
        let mut shifted = vec![0u8];
        shifted.extend_from_slice(bytes);
        let typed = cast::<u32>(Cow::Borrowed(&shifted[1..]));
        assert_eq!(&*typed, &words[..]);
        let typed = cast::<i32>(Cow::Owned(vec![0xff, 0xff, 0xff, 0xff]));
        assert_eq!(&*typed, &[-1]);
    }
}
