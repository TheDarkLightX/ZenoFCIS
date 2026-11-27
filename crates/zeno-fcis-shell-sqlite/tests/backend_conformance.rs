//! Common observable protocol tests. `exercise` knows no SQLite API or SQL rows.
#[allow(dead_code, unused_imports)]
mod sim;
use sim::{fixture, key, model, ok};
use zeno_fcis_authority::shell_backend::{Unbound, bind_publication, publication_data};
use zeno_fcis_codec::Hash32;
use zeno_fcis_shell::{
    CommitStatus,
    effects::{
        driver::Binding,
        handler::{Handled, Terminal},
        port::{Code, CommitMode, OpId, Operation, Outcome, PublicationData, Response, Store},
    },
};
use zeno_fcis_shell_sqlite::{
    effects::production::{NoTime, Production, Transport},
    v2::Lineage,
};

fn call(terminal: &mut impl Terminal, operation: Operation) -> Response {
    match terminal.handle(&Binding::of(OpId::first(1), &operation), &operation) {
        Handled::Answer(response) => response,
        other => panic!("unanswered observation: {other:?}"),
    }
}
fn observe(terminal: &mut impl Terminal, store: Store, expected: &model::Model) {
    let Response::ReadState(Outcome::Ok(head)) = call(terminal, Operation::ReadState(store)) else {
        panic!("snapshot")
    };
    assert_eq!(
        head.version,
        expected.sequence(),
        "backend revision differs from model"
    );
    assert_eq!(
        head.state,
        model::state(expected.genesis.schema, expected.counts),
        "backend state differs from model"
    );
    assert_eq!(
        head.identity, expected.genesis.identity,
        "backend identity differs"
    );
    assert_eq!(
        (head.root, head.chain),
        (expected.root, expected.chain),
        "backend canonical commitments differ"
    );
    let Response::ReadHistory(Outcome::Ok(history)) = call(terminal, Operation::ReadHistory(store))
    else {
        panic!("history")
    };
    assert_eq!(history.head, head);
    assert_eq!(history.commits.len() as u64, head.version);
    for (i, entry) in history.commits.iter().enumerate() {
        let original = expected
            .old_input(i as u64)
            .unwrap_or_else(|| panic!("read the expected test input"));
        assert_eq!(entry.version, i as u64 + 1);
        assert_eq!(
            entry.key,
            expected
                .old_input(i as u64)
                .unwrap_or_else(|| panic!("read the expected test input"))
                .key,
            "history changed original key"
        );
        assert_eq!(
            entry.publication.prestate,
            model::state(expected.genesis.schema, original.before)
        );
        assert_eq!(entry.publication.command, original.command);
        assert_eq!(entry.publication.context, original.context);
        assert_eq!(entry.publication.subject, original.subject);
        assert_eq!(entry.publication.identity, expected.genesis.identity);
    }
    let Response::ReadOutbox(Outcome::Ok(pending)) = call(terminal, Operation::ReadOutbox(store))
    else {
        panic!("pending")
    };
    let actual: Vec<_> = pending
        .iter()
        .map(|d| (d.id, d.version, d.ordinal, d.payload.clone()))
        .collect();
    let reference: Vec<_> = expected
        .deliveries
        .iter()
        .filter(|d| !d.acknowledged)
        .map(|d| (d.id, d.sequence, d.ordinal, d.payload.clone()))
        .collect();
    assert_eq!(
        actual, reference,
        "backend pending observations differ from model"
    );
}

// This routine can be reused unchanged with another real Terminal. It is not a
// substitute for that engine's interruption, transaction and deployment tests.
fn exercise(
    terminal: &mut impl Terminal,
    store: Store,
    mut model: model::Model,
    inputs: &[model::Input],
    data: &[PublicationData],
    conflicting: &PublicationData,
) {
    observe(terminal, store, &model);
    let mut forged = data[0].clone();
    forged.identity.push(0);
    assert!(
        matches!(
            call(
                terminal,
                Operation::Commit(store, key(91), forged, CommitMode::At(0))
            ),
            Response::Commit(Outcome::Refused(Code::Identity))
        ),
        "foreign publication reached commit"
    );
    observe(terminal, store, &model);
    for i in 0..inputs.len() {
        let expected = model.commit(inputs[i].clone(), 0, Some(i as u64));
        let Response::Commit(Outcome::Ok(receipt)) = call(
            terminal,
            Operation::Commit(
                store,
                inputs[i].key,
                data[i].clone(),
                CommitMode::At(i as u64),
            ),
        ) else {
            panic!("commit")
        };
        assert_eq!(receipt.status, CommitStatus::Committed);
        assert_eq!(
            expected,
            model::Outcome::Committed(receipt.version, receipt.chain)
        );
        observe(terminal, store, &model);
        let Response::Commit(Outcome::Ok(replay)) = call(
            terminal,
            Operation::Commit(
                store,
                inputs[i].key,
                data[i].clone(),
                CommitMode::Unversioned,
            ),
        ) else {
            panic!("original replay")
        };
        assert_eq!(
            (replay.version, replay.chain, replay.status),
            (
                receipt.version,
                receipt.chain,
                CommitStatus::IdempotentReplay
            ),
            "replay changed receipt"
        );
        assert!(
            matches!(
                call(
                    terminal,
                    Operation::Commit(store, key(90), data[i].clone(), CommitMode::At(i as u64))
                ),
                Response::Commit(Outcome::Refused(Code::Concurrent))
            ),
            "stale CAS committed"
        );
        observe(terminal, store, &model);
    }
    assert!(
        matches!(
            call(
                terminal,
                Operation::Commit(
                    store,
                    inputs[0].key,
                    conflicting.clone(),
                    CommitMode::Unversioned
                )
            ),
            Response::Commit(Outcome::Refused(Code::Replay))
        ),
        "same key accepted another request"
    );
    let Response::ReadOutbox(Outcome::Ok(pending)) = call(terminal, Operation::ReadOutbox(store))
    else {
        panic!("pending")
    };
    for delivery in pending {
        assert!(
            matches!(
                call(
                    terminal,
                    Operation::Acknowledge(store, delivery.id, Hash32::ZERO)
                ),
                Response::Acknowledge(Outcome::Refused(Code::PayloadMismatch))
            ),
            "wrong ACK applied"
        );
        observe(terminal, store, &model);
        assert!(matches!(
            call(
                terminal,
                Operation::Acknowledge(store, delivery.id, delivery.payload_sha256)
            ),
            Response::Acknowledge(Outcome::Ok(()))
        ));
        assert_eq!(
            model.acknowledge(delivery.id, delivery.payload_sha256),
            model::Outcome::Observed
        );
        observe(terminal, store, &model);
    }
    let reopened = call(terminal, Operation::Reopen(store));
    assert!(
        matches!(reopened, Response::Reopen(Outcome::Ok(_))),
        "backend reopen refused: {reopened:?}"
    );
    observe(terminal, store, &model);
}

struct NoSend;
impl Transport for NoSend {
    fn send(
        &mut self,
        _: &zeno_fcis_shell::effects::port::Delivery,
    ) -> zeno_fcis_shell::effects::port::Sent {
        panic!("storage conformance invoked transport")
    }
}
#[test]
fn sqlite_satisfies_common_backend_observations() {
    println!(
        "backend implementation {}",
        zeno_fcis_shell_sqlite::effects::production::implementation_source()
    );
    println!(
        "backend registry {}",
        zeno_fcis_shell::effects::registry::identity(&zeno_fcis_shell::effects::registry::REGISTRY)
    );
    fixture::with_catalog(|catalog| {
        let catalogs = [catalog];
        let lineage = ok(Lineage::bind(&catalogs, &[]));
        let authority = &lineage.authorities()[0];
        for exclusive in [false, true] {
            let files = sim::database::Files::new();
            drop(sim::create(&files, authority));
            let inputs = [
                fixture::input(authority, key(1), [0, 0], 120),
                fixture::input(authority, key(2), [1, 0], 121),
            ];
            let data: Vec<_> = inputs
                .iter()
                .map(|input| {
                    let state = model::state(fixture::schema_hash(), input.before);
                    publication_data(&fixture::publication(
                        authority,
                        &state,
                        &input.command,
                        &input.context,
                    ))
                })
                .collect();
            let mut bad = data[0].clone();
            bad.subject.push(0);
            assert!(matches!(
                bind_publication(authority, &bad),
                Err(Unbound::Subject)
            ));
            // Change the command while keeping the original pre-state. A changed
            // pre-state is caught earlier while auditing the retained commit.
            let conflicting = publication_data(&fixture::publication(
                authority,
                &data[0].prestate,
                &inputs[1].command,
                &inputs[1].context,
            ));
            let mut terminal = ok(if exclusive {
                Production::<_, NoTime>::open_exclusive(&files.store, &lineage, 1, NoSend, None)
            } else {
                Production::<_, NoTime>::open(&files.store, &lineage, 1, NoSend, None)
            });
            let store = terminal.store();
            exercise(
                &mut terminal,
                store,
                model::Model::new(fixture::model_genesis(authority)),
                &inputs,
                &data,
                &conflicting,
            );
        }
    });
}
