//! Shell-only streaming identity of exact file bytes. Read errors refuse identity.
use sha2::{Digest, Sha256};
use std::io::{self, BufRead, BufReader, Read};

pub(crate) fn sha256(reader: impl Read) -> io::Result<String> {
    // Use the standard library's bounded I/O buffer. Its capacity affects only
    // throughput, never the admitted file size or the resulting digest.
    let mut reader = BufReader::new(reader);
    let mut digest = Sha256::new();
    loop {
        let bytes = reader.fill_buf()?;
        if bytes.is_empty() {
            break;
        }
        digest.update(bytes);
        let consumed = bytes.len();
        reader.consume(consumed);
    }
    Ok(digest
        .finalize()
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_bytes_survive_short_reads_and_buffer_boundaries() {
        let bytes: Vec<_> = (0..65_537).map(|n| n as u8).collect();
        struct ShortReads<'a>(&'a [u8]);
        impl Read for ShortReads<'_> {
            fn read(&mut self, buffer: &mut [u8]) -> io::Result<usize> {
                let length = buffer.len().min(7);
                self.0.read(&mut buffer[..length])
            }
        }
        for input in [&b""[..], &b"abc"[..], &bytes] {
            assert_eq!(
                sha256(ShortReads(input))
                    .unwrap_or_else(|error| panic!("hash the test bytes: {error:?}")),
                crate::transform::sha256_hex(input)
            );
        }
    }

    #[test]
    fn read_failure_after_a_prefix_never_returns_a_digest() {
        struct Failure;
        impl Read for Failure {
            fn read(&mut self, _: &mut [u8]) -> io::Result<usize> {
                Err(io::Error::other("failed after prefix"))
            }
        }
        assert_eq!(
            sha256(b"prefix".as_slice().chain(Failure))
                .err()
                .unwrap_or_else(|| panic!("the invalid fixture must be refused"))
                .to_string(),
            "failed after prefix"
        );
    }
}
