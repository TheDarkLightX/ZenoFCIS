//! The emitted shell wiring, real SQLite, a lost reply and exact transcript replay.
#![cfg(feature = "app")]
use application::v2_contract;
use serde_json::Value;
use zeno_fcis_codec::{CommitmentHasher, Hash32, RustCryptoSha256};
use zeno_fcis_shell::effects::{
    codec,
    driver::{Driver, Reply},
    handler::{Fault, Handled, Terminal},
    port::{CommitMode, Delivery, Operation, Outcome, Response, Sent},
    program::{CommitInvocation, CommitPolicy, CommitProgram},
    record::{self, Ended, Entry, Transcript},
    registry::{Port, REGISTRY},
    simulation::Script,
};
use zeno_fcis_shell_sqlite::effects::publication_data;
use zeno_fcis_shell_sqlite::{
    effects::production::{AdapterProvenance, NoTime, Transport},
    v2::Lineage,
};
use zeno_fcis_synthesis::finite::{v2_authority::PublicationOutcome, v2_composition::Raw};
struct NoSend;
impl Transport for NoSend {
    fn provenance(&self) -> Option<AdapterProvenance> {
        Some(AdapterProvenance {
            source: RustCryptoSha256::hash(include_bytes!("shell_journey.rs")),
            configuration: b"no transport during commit recovery".to_vec(),
            seed: 0,
        })
    }
    fn send(&mut self, _: &Delivery) -> Sent {
        panic!("commit recovery invoked transport")
    }
}
fn scalar(v: &Value) -> i128 {
    v.as_str().unwrap().parse().unwrap()
}
#[test]
fn emitted_wiring_recovers_and_replays_exact_transcript() {
    let fixture: Value =
        serde_json::from_slice(include_bytes!("../app-checks/journey.json")).unwrap();
    let step = fixture["steps"]
        .as_array()
        .unwrap()
        .iter()
        .find(|row| row["class"] == "Accept")
        .unwrap();
    let root = std::env::temp_dir().join(format!("shell-wiring-{}", std::process::id()));
    std::fs::create_dir(&root).unwrap();
    let path = root.join("store.sqlite");
    application::init(&path).unwrap();
    let contract = v2_contract::Contract::new();
    let descriptor = contract.descriptor();
    let catalog = v2_contract::checked_catalog(&descriptor).unwrap();
    let catalogs = [&catalog];
    let lineage = Lineage::bind(&catalogs, &[]).unwrap();
    let authority = &lineage.authorities()[0];
    let mut input = application::genesis_numbers().unwrap();
    input.extend(step["command"].as_array().unwrap().iter().map(scalar));
    input.extend(step["context"].as_array().unwrap().iter().map(scalar));
    let frames = application::wire(&descriptor, &input).unwrap();
    let PublicationOutcome::Commit(publication) = authority.publish(Raw {
        state: &frames[0],
        command: &frames[1],
        context: &frames[2],
    }) else {
        panic!("fixture does not commit")
    };
    let data = publication_data(&publication);
    let mut terminal = application::generated_shell::open(&path, &lineage, 1, NoSend, Some(NoTime))
        .expect("qualified generated shell refused");
    let store = terminal.store();
    let key = Hash32::new([31; 32]);
    let epoch = 1;
    let policy = CommitPolicy { retries: 1 };
    let invocation = || CommitInvocation {
        epoch,
        store,
        key,
        publication: data.clone(),
        mode: CommitMode::At(0),
    };
    let mut start = codec::operation(&Operation::Commit(
        store,
        key,
        data.clone(),
        CommitMode::At(0),
    ));
    start.extend_from_slice(&epoch.to_be_bytes());
    start.push(policy.retries);
    let mut manifest = terminal.manifest(start.clone()).unwrap();
    manifest.stack.insert(1, "fault");
    manifest.schedule = vec![3, 0, 0, 0];
    let mut transcript = Transcript::new(manifest);
    let mut script = Script::new(vec![3, 0, 0, 0]);
    let mut driver =
        Driver::<CommitProgram>::start(REGISTRY, epoch, CommitProgram::start(invocation(), policy))
            .unwrap();
    let mut asked = Vec::new();
    while driver.outcome().is_none() {
        // One lost successful commit reply requires exactly Commit, Reopen, History, original-key replay.
        assert!(
            asked.len() < 4,
            "generated recovery exceeded its four phases"
        );
        let (binding, operation) = driver.request().unwrap();
        let binding = binding.clone();
        let operation = operation.clone();
        asked.push(operation.port());
        transcript.append(Entry::Request(binding.clone(), operation.clone()));
        let Handled::Answer(response) =
            Fault::new(&mut terminal, &mut script).handle(&binding, &operation)
        else {
            panic!("fault schedule did not answer")
        };
        transcript.append(Entry::Response(binding.clone(), response.clone()));
        driver.reply(Reply { binding, response }).unwrap();
    }
    assert_eq!(
        asked,
        [Port::Commit, Port::Reopen, Port::ReadHistory, Port::Commit]
    );
    let outcome = driver.outcome().unwrap();
    assert!(
        matches!(outcome,Outcome::Ok(receipt) if receipt.version==1),
        "unknown recovery changed revision"
    );
    let ended = codec::response(&Response::Commit(outcome.clone()));
    transcript.append(Entry::Done(ended.clone()));
    let replay = |t: &Transcript| {
        record::replay::<CommitProgram>(
            t,
            &start,
            epoch,
            CommitProgram::start(invocation(), policy),
            |o| codec::response(&Response::Commit(o.clone())),
        )
    };
    assert_eq!(replay(&transcript), Ok(Ended::Done(ended)));
    let mut truncated = Transcript::new(transcript.manifest.clone());
    for (i, link) in transcript.links.iter().enumerate() {
        if i != 1 {
            truncated.append(link.entry.clone());
        }
    }
    assert!(replay(&truncated).is_err(), "missing response replayed");
    drop(terminal);
    let mut reopened =
        application::generated_shell::open(&path, &lineage, 1, NoSend, Some(NoTime)).unwrap();
    let operation = Operation::ReadState(reopened.store());
    let binding = zeno_fcis_shell::effects::driver::Binding::of(
        zeno_fcis_shell::effects::port::OpId::first(2),
        &operation,
    );
    assert!(
        matches!(reopened.handle(&binding,&operation),Handled::Answer(Response::ReadState(Outcome::Ok(head))) if head.version==1)
    );
    drop(reopened);
    std::fs::remove_dir_all(root).unwrap();
}
