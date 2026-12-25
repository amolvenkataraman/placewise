//! A pack as an application holds it: a schema-1/2 directory, or a schema-3 file.

use placewise_pack::pw::Pw;
use placewise_pack::{ByteSource, Container, DirContainer, Error, PackFiles};
use serde_json::Value;

/// A pack as a session reads it: a schema-1/2 directory's files, or a schema-3 file.
// one per pack, held for the session: the size difference costs nothing
#[allow(clippy::large_enum_variant)]
pub enum AnyPack<F: PackFiles, S: ByteSource> {
    Dir(DirContainer<F>),
    Pw(Pw<S>),
}

macro_rules! each {
    ($self:ident, $c:ident => $e:expr) => {
        match $self {
            AnyPack::Dir($c) => $e,
            AnyPack::Pw($c) => $e,
        }
    };
}

impl<F: PackFiles, S: ByteSource> Container for AnyPack<F, S> {
    fn schema(&self) -> u32 {
        each!(self, c => c.schema())
    }

    fn json(&self, name: &str) -> Result<Option<Value>, Error> {
        each!(self, c => c.json(name))
    }

    fn array(&self, name: &str) -> Result<Option<placewise_pack::RawArray<'_>>, Error> {
        each!(self, c => c.array(name))
    }

    fn blob(&self, name: &str) -> Result<Option<std::borrow::Cow<'_, [u8]>>, Error> {
        each!(self, c => c.blob(name))
    }

    fn verify(&self) -> Result<(), Error> {
        each!(self, c => c.verify())
    }

    fn strings(&self, layer: &str) -> Result<Option<placewise_pack::StringTable<'_>>, Error> {
        each!(self, c => c.strings(layer))
    }

    fn framed(&self, name: &str) -> Result<bool, Error> {
        each!(self, c => c.framed(name))
    }

    fn in_place(&self, name: &str) -> Result<bool, Error> {
        each!(self, c => c.in_place(name))
    }

    fn array_frames(
        &self,
        name: &str,
        start: u64,
        end: u64,
    ) -> Result<Option<placewise_pack::Frames>, Error> {
        each!(self, c => c.array_frames(name, start, end))
    }

    fn array_info(&self, name: &str) -> Result<Option<placewise_pack::ArrayInfo>, Error> {
        each!(self, c => c.array_info(name))
    }

    fn section_sha256(&self, name: &str) -> Option<[u8; 32]> {
        each!(self, c => c.section_sha256(name))
    }

    fn lazy(&self, name: &str) -> Result<Option<placewise_pack::pw::Lazy>, Error> {
        each!(self, c => c.lazy(name))
    }

    fn take_read_error(&self) -> Option<Error> {
        each!(self, c => c.take_read_error())
    }
}

/// A pack on disk, memory-mapped ([`crate::Geocoder::open`]).
#[cfg(feature = "files")]
pub type DiskPack = AnyPack<placewise_files::DirFiles, placewise_files::Mapped>;

/// The pack at `path`: a `.pw` file, or a pack directory.
#[cfg(feature = "files")]
pub(crate) fn open_disk(path: &std::path::Path) -> Result<DiskPack, Error> {
    if path.is_file() {
        Pw::open(placewise_files::map_file(path)?).map(AnyPack::Pw)
    } else {
        DirContainer::open(placewise_files::DirFiles::new(path.to_path_buf())).map(AnyPack::Dir)
    }
}
