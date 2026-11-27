//! Revision-bound pages compared with an independently sorted snapshot.
use std::collections::{BTreeMap, BTreeSet};
use zeno_fcis_shell_sqlite::collections::{CollectionStore, Error, PageCursor, PageLimits};

fn store() -> CollectionStore {
    let mut s = CollectionStore::in_memory()
        .unwrap_or_else(|error| panic!("open the test collection store: {error:?}"));
    s.bind(&[9; 32], b"genesis", &BTreeMap::from([(1, 100), (2, 100)]))
        .unwrap_or_else(|error| panic!("bind the test collection store: {error:?}"));
    s
}
fn write(s: &mut CollectionStore, key: u8, value: Option<Vec<u8>>) {
    s.commit(
        &BTreeMap::from([(1, BTreeSet::from([[key; 32]]))]),
        &[(1, [key; 32], value)],
        b"decision",
        b"state",
    )
    .unwrap_or_else(|error| panic!("commit the fixture update: {error:?}"));
}
const LIMITS: PageLimits = PageLimits {
    items: 2,
    bytes: 1000,
};

#[test]
fn pages_match_independent_sorted_model_and_refuse_changed_snapshots() {
    let mut s = store();
    let mut model = BTreeMap::new();
    for k in [5, 0, 255, 1, 9] {
        write(&mut s, k, Some(vec![k; 3]));
        model.insert([k; 32], vec![k; 3]);
    }
    let revision = s
        .version()
        .unwrap_or_else(|error| panic!("read the collection revision: {error:?}"));
    let first = s
        .page(1, revision, None, LIMITS)
        .unwrap_or_else(|error| panic!("read the fixture page: {error:?}"));
    let cursor = first
        .next
        .unwrap_or_else(|| panic!("the fixture has a continuation cursor"));
    let mut rows = first.entries;
    let mut next = Some(cursor.clone());
    while let Some(c) = next {
        let page = s
            .page(1, revision, Some(&c), LIMITS)
            .unwrap_or_else(|error| panic!("read the fixture page: {error:?}"));
        rows.extend(page.entries);
        next = page.next;
    }
    assert_eq!(
        rows,
        model.into_iter().collect::<Vec<_>>(),
        "page omitted or repeated original key"
    );
    assert!(
        matches!(
            s.page(2, revision, Some(&cursor), LIMITS),
            Err(Error::Cursor)
        ),
        "changed query accepted"
    );
    let mut forged = cursor.as_bytes().to_vec();
    forged[76] ^= 1;
    assert!(
        matches!(
            s.page(
                1,
                revision,
                Some(
                    &PageCursor::from_bytes(&forged).unwrap_or_else(|error| panic!(
                        "decode the forged cursor for the refusal check: {error:?}"
                    ))
                ),
                LIMITS
            ),
            Err(Error::Cursor)
        ),
        "tampered cursor accepted"
    );
    let mut other = store();
    for k in [5, 0, 255, 1, 9] {
        write(&mut other, k, Some(vec![k; 3]));
    }
    assert!(
        matches!(
            other.page(1, revision, Some(&cursor), LIMITS),
            Err(Error::Cursor)
        ),
        "foreign cursor accepted"
    );
    assert!(
        matches!(
            s.page(
                1,
                revision,
                None,
                PageLimits {
                    items: 2,
                    bytes: 34
                }
            ),
            Err(Error::PageLimit)
        ),
        "oversized page accepted"
    );
    assert!(matches!(
        s.page(
            1,
            revision,
            None,
            PageLimits {
                items: 0,
                bytes: 100
            }
        ),
        Err(Error::PageLimit)
    ));
    write(&mut s, 0, None);
    assert!(
        matches!(
            s.page(1, revision, Some(&cursor), LIMITS),
            Err(Error::Conflict)
        ),
        "stale deletion cursor accepted"
    );
    assert!(matches!(
        s.page(1, revision + 1, Some(&cursor), LIMITS),
        Err(Error::Cursor)
    ));
    let now = s
        .page(1, revision + 1, None, LIMITS)
        .unwrap_or_else(|error| panic!("read the fixture page: {error:?}"))
        .next
        .unwrap_or_else(|| panic!("read the fixture page"));
    write(&mut s, 7, Some(vec![7; 3]));
    assert!(
        matches!(
            s.page(1, revision + 1, Some(&now), LIMITS),
            Err(Error::Conflict)
        ),
        "stale insertion cursor accepted"
    );
}
