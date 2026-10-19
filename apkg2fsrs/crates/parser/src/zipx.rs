//! ZIP extraction + collection format detection (design 03 §3.2 Extraction).
//!
//! `.apkg` is a zip archive. The collection database is detected by name
//! priority: `collection.anki21b` > `collection.anki21` > `collection.anki2`.
//! `collection.anki21b` is a zstd-compressed SQLite file and is decompressed
//! here; the legacy two formats are plain SQLite bytes.

use std::fs::File;
use std::io::Read;
use std::path::Path;

use crate::error::ParserError;

/// Collection format generations, in detection priority order.
#[derive(Debug, Clone, Copy, PartialEq, Eq, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CollectionFormat {
    /// v18+: zstd-compressed SQLite (Anki 23.10+).
    Anki21b,
    /// v11–v18: plain SQLite.
    Anki21,
    /// v11 legacy: plain SQLite.
    Anki2,
}

impl CollectionFormat {
    pub fn name(&self) -> &'static str {
        match self {
            CollectionFormat::Anki21b => "collection.anki21b",
            CollectionFormat::Anki21 => "collection.anki21",
            CollectionFormat::Anki2 => "collection.anki2",
        }
    }

    pub fn is_zstd(&self) -> bool {
        matches!(self, CollectionFormat::Anki21b)
    }
}

/// Detection priority (design 03 §3.2): anki21b > anki21 > anki2.
pub const DETECTION_PRIORITY: [CollectionFormat; 3] = [
    CollectionFormat::Anki21b,
    CollectionFormat::Anki21,
    CollectionFormat::Anki2,
];

/// Detect the collection entry name inside an in-memory zip, by priority.
/// Pure: operates on the raw bytes, no filesystem access.
pub fn detect_collection(apkg_bytes: &[u8]) -> Result<CollectionFormat, ParserError> {
    let cursor = std::io::Cursor::new(apkg_bytes);
    let archive = zip::ZipArchive::new(cursor).map_err(ParserError::NotZip)?;
    for format in DETECTION_PRIORITY {
        let wanted = format.name();
        for name in archive.file_names() {
            if name == wanted || name.ends_with(&format!("/{wanted}")) {
                return Ok(format);
            }
        }
    }
    Err(ParserError::NoCollectionFile)
}

/// Read a zip entry's full contents by detected format. Pure over bytes.
pub fn extract_collection_bytes(
    apkg_bytes: &[u8],
) -> Result<(CollectionFormat, Vec<u8>), ParserError> {
    let format = detect_collection(apkg_bytes)?;
    let cursor = std::io::Cursor::new(apkg_bytes);
    let mut archive = zip::ZipArchive::new(cursor).map_err(ParserError::NotZip)?;

    let wanted = format.name();
    let entry_name = {
        let names: Vec<&str> = archive.file_names().collect();
        if names.contains(&wanted) {
            wanted.to_string()
        } else {
            format!("/{wanted}")
        }
    };

    let mut entry = archive
        .by_name(&entry_name)
        .map_err(|_| ParserError::NoCollectionFile)?;

    let mut raw = Vec::new();
    entry
        .read_to_end(&mut raw)
        .map_err(|source| ParserError::Io {
            path: Path::new(wanted).to_path_buf(),
            source,
        })?;
    drop(entry);

    if format.is_zstd() {
        let decoded = zstd::decode_all(std::io::Cursor::new(&raw)).map_err(|source| {
            ParserError::Zstd {
                name: wanted,
                source,
            }
        })?;
        Ok((format, decoded))
    } else {
        Ok((format, raw))
    }
}

/// Filesystem convenience wrapper around [`extract_collection_bytes`].
pub fn extract_collection_file(path: &Path) -> Result<(CollectionFormat, Vec<u8>), ParserError> {
    let mut file = File::open(path).map_err(|source| ParserError::Io {
        path: path.to_path_buf(),
        source,
    })?;
    let mut bytes = Vec::new();
    file.read_to_end(&mut bytes)
        .map_err(|source| ParserError::Io {
            path: path.to_path_buf(),
            source,
        })?;
    extract_collection_bytes(&bytes)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn corrupt_zip_rejected() {
        let err = detect_collection(b"this is definitely not a zip file").unwrap_err();
        assert_eq!(err.code(), "not_zip");
    }

    #[test]
    fn empty_zip_has_no_collection() {
        let mut cursor = std::io::Cursor::new(Vec::new());
        {
            let mut zw = zip::ZipWriter::new(&mut cursor);
            zw.start_file::<_, ()>("media", Default::default()).unwrap();
            use std::io::Write;
            zw.write_all(b"{}").unwrap();
            zw.finish().unwrap();
        }
        let bytes = cursor.into_inner();
        let err = detect_collection(&bytes).unwrap_err();
        assert_eq!(err.code(), "no_collection_file");
    }
}
