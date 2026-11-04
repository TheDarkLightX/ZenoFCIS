//! Revision-bound read models. Cursors are storage observations, never authority.
use super::*;

/// Explicit budgets. Bytes count keys plus encoded records; HTTP also bounds its envelope.
#[derive(Clone, Copy, Debug)]
pub struct PageLimits {
    /// Maximum returned entries; must be positive and fit SQLite's signed LIMIT.
    pub items: u32,
    /// Maximum total key and record bytes; must be positive.
    pub bytes: usize,
}

/// Opaque, authenticated continuation. Its fixed 109 bytes are format/1, instance,
/// revision, map, last key and a SHA-256 HMAC. Clients must not interpret it.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct PageCursor([u8; 109]);
impl PageCursor {
    /// Read wire bytes; storage binding is checked by `page`.
    pub fn from_bytes(bytes: &[u8]) -> Result<Self, Error> {
        Ok(Self(bytes.try_into().map_err(|_| Error::Cursor)?))
    }
    /// Canonical transport bytes.
    pub fn as_bytes(&self) -> &[u8] {
        &self.0
    }
}

/// One complete bounded read from one SQLite snapshot.
#[derive(Debug)]
pub struct Page {
    /// Revision shared by every returned row.
    pub revision: u64,
    /// Strict ascending original keys and their owned encoded records.
    pub entries: Vec<(Key, Vec<u8>)>,
    /// Continuation only when there are more rows at this revision.
    pub next: Option<PageCursor>,
}

fn mac(secret: &Digest, bytes: &[u8]) -> Digest {
    // HMAC-SHA256, a 32-byte key padded to SHA-256's 64-byte block.
    let mut inner = [0x36; 64];
    let mut outer = [0x5c; 64];
    for i in 0..32 {
        inner[i] ^= secret[i];
        outer[i] ^= secret[i];
    }
    let value = RustCryptoSha256::hash_parts(&[&inner, b"ZFCIS-PAGE/1\0", bytes]);
    *RustCryptoSha256::hash_parts(&[&outer, value.as_bytes()]).as_bytes()
}

impl CollectionStore {
    /// Read a declared map in key order. Refuses a stale revision, foreign cursor,
    /// changed query or exhausted budget; never returns an unmarked partial page.
    /// All reads share a transaction. No state or decision input is mutated.
    pub fn page(
        &self,
        map: u32,
        expected: u64,
        cursor: Option<&PageCursor>,
        limits: PageLimits,
    ) -> Result<Page, Error> {
        if limits.items == 0 || limits.bytes == 0 {
            return Err(Error::PageLimit);
        }
        let tx = self.connection.unchecked_transaction()?;
        let revision: i64 = tx.query_row(
            "SELECT coalesce(max(sequence),0) FROM collection_commits",
            [],
            |r| r.get(0),
        )?;
        let revision =
            u64::try_from(revision).map_err(|_| Error::Corrupt("negative revision".into()))?;
        if revision != expected {
            return Err(Error::Conflict);
        }
        let declared: bool = tx.query_row(
            "SELECT EXISTS(SELECT 1 FROM collection_limits WHERE map=?1)",
            [map],
            |r| r.get(0),
        )?;
        if !declared {
            return Err(Error::Cursor);
        }
        let (instance, secret): (Vec<u8>, Vec<u8>) = tx.query_row(
            "SELECT identity,secret FROM collection_page_identity WHERE singleton=1",
            [],
            |r| Ok((r.get(0)?, r.get(1)?)),
        )?;
        let instance = key_of(&instance)?;
        let secret = key_of(&secret)?;
        let after = if let Some(cursor) = cursor {
            let b = &cursor.0;
            let tag = mac(&secret, &b[..77]);
            let differs = tag.iter().zip(&b[77..]).fold(0u8, |v, (a, b)| v | (a ^ b));
            if b[0] != 1
                || b[1..33] != instance
                || b[33..41] != expected.to_be_bytes()
                || b[41..45] != map.to_be_bytes()
                || differs != 0
            {
                return Err(Error::Cursor);
            }
            Some(key_of(&b[45..77])?)
        } else {
            None
        };
        let mut entries = Vec::new();
        let mut used = 0usize;
        let mut more = false;
        {
            let mut statement = tx.prepare("SELECT key,length(record),record FROM collection_entries WHERE map=?1 AND (?2 IS NULL OR key>?2) ORDER BY key LIMIT ?3")?;
            let mut rows = statement.query(params![
                map,
                after.as_ref().map(|k| k.as_slice()),
                i64::from(limits.items) + 1
            ])?;
            while let Some(row) = rows.next()? {
                if entries.len() == limits.items as usize {
                    more = true;
                    break;
                }
                let length =
                    usize::try_from(row.get::<_, i64>(1)?).map_err(|_| Error::PageLimit)?;
                used = used
                    .checked_add(32)
                    .and_then(|n| n.checked_add(length))
                    .ok_or(Error::PageLimit)?;
                if used > limits.bytes {
                    return Err(Error::PageLimit);
                }
                entries.push((key_of(&row.get::<_, Vec<u8>>(0)?)?, row.get(2)?));
            }
        }
        let next = if more {
            let mut bytes = [0; 109];
            bytes[0] = 1;
            bytes[1..33].copy_from_slice(&instance);
            bytes[33..41].copy_from_slice(&revision.to_be_bytes());
            bytes[41..45].copy_from_slice(&map.to_be_bytes());
            bytes[45..77].copy_from_slice(&entries.last().ok_or(Error::PageLimit)?.0);
            let tag = mac(&secret, &bytes[..77]);
            bytes[77..].copy_from_slice(&tag);
            Some(PageCursor(bytes))
        } else {
            None
        };
        tx.commit()?;
        Ok(Page {
            revision,
            entries,
            next,
        })
    }
}
