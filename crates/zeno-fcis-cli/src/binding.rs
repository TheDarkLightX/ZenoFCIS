//! Generate the source binding and resolve the private application's lock.
mod lock;
pub(crate) mod source;

pub(crate) use source::{Binding, Refusal};
use source::{FILE_LIMIT, Parser, Value, read_bounded};
use std::path::{Path, PathBuf};

pub(crate) fn bind(manifest: &str, source: Option<&Path>) -> Result<Binding, Refusal> {
    source::bind(manifest, source, env!("CARGO_PKG_VERSION"))
}

impl Binding {
    /// Resolve an app's feature graph offline in private scratch. Every external
    /// version/source/checksum must already occur in this binding's source lock.
    pub(crate) fn application_lock(&self, manifest: &str) -> Result<Vec<u8>, Refusal> {
        lock::for_application(&self.lock, manifest)
            .map_err(|error| Refusal::Unusable(format!("application Cargo.lock: {error}")))
    }
}

#[cfg(test)]
use source::{Manifest, parse};
#[cfg(test)]
use std::fs;

#[cfg(test)]
mod tests {
    use super::*;

    fn repository() -> PathBuf {
        Path::new(env!("CARGO_MANIFEST_DIR")).join("../..")
    }

    #[test]
    fn workspace_and_normalized_manifests_read_as_cargo_writes_them() {
        let workspace = parse(
            "[workspace]\nresolver = \"3\"\nmembers = [\n    \"crates/a\", # first\n    'crates/b',\n]\n\n\
             [workspace.package]\nversion = \"1.1.0\"\n[workspace.lints.clippy]\nall = { level = \"warn\", priority = -1 }\n",
        );
        assert_eq!(
            workspace,
            Ok(Manifest {
                members: vec!["crates/a".to_owned(), "crates/b".to_owned()],
                workspace_version: Some("1.1.0".to_owned()),
                ..Manifest::default()
            })
        );
        // The repository's form: inline tables and inherited fields.
        let member = parse(
            "[package]\nname = \"zeno-fcis-x\"\nversion.workspace = true\n\
             description = \"a # b\"\n[features]\nstd = [\n  \"zeno-fcis-y/std\",\n]\n\
             [dependencies]\nzeno-fcis-y = { version = \"=1.1.0\", path = \"../y\", features = [\"std\"] }\n\
             renamed = { package = \"zeno-fcis-z\", version = \"=1.1.0\" }\nserde = \"1\"\n\
             [target.'cfg(unix)'.dependencies]\nnix = { version = \"=0.30.1\" }\n\
             [build-dependencies]\nzeno-fcis-b = \"=1.1.0\"\n\
             [dev-dependencies]\nzeno-fcis-dev = \"=1.1.0\"\n[[bench]]\nname = \"speed\"\n",
        );
        let expected = |names: &[&str]| names.iter().map(|name| (*name).to_owned()).collect();
        assert_eq!(
            member,
            Ok(Manifest {
                name: Some("zeno-fcis-x".to_owned()),
                inherits_version: true,
                dependencies: expected(&[
                    "nix",
                    "serde",
                    "zeno-fcis-b",
                    "zeno-fcis-y",
                    "zeno-fcis-z"
                ]),
                dev_dependencies: expected(&["zeno-fcis-dev"]),
                ..Manifest::default()
            })
        );
        // The form `cargo package` writes: one table per dependency.
        let normalized = parse(
            "# generated\n[package]\nname = \"zeno-fcis-shell\"\nversion = \"1.1.0\"\n\
             [dependencies.zeno-fcis-codec]\nversion = \"=1.1.0\"\ndefault-features = false\n\
             [dependencies.alias]\npackage = \"zeno-fcis-plan\"\nversion = \"=1.1.0\"\n\
             [target.\"cfg(unix)\".build-dependencies.zeno-fcis-value]\nversion = \"=1.1.0\"\n\
             [dev-dependencies.zeno-fcis-core]\nversion = \"=1.1.0\"\n[lints.clippy.all]\nlevel = \"warn\"\n",
        );
        assert_eq!(
            normalized,
            Ok(Manifest {
                name: Some("zeno-fcis-shell".to_owned()),
                version: Some("1.1.0".to_owned()),
                dependencies: expected(&["zeno-fcis-codec", "zeno-fcis-plan", "zeno-fcis-value"]),
                dev_dependencies: expected(&["zeno-fcis-core"]),
                ..Manifest::default()
            })
        );
        for (text, reason) in [
            (
                "a = \"\"\"\nx\n\"\"\"\n",
                "line 1: multi-line strings are not read",
            ),
            ("a = \"x\ny = 1\n", "line 1: unterminated string"),
            (
                "[workspace]\nmembers = [\"crates/*\"]\n",
                "workspace member `crates/*` is a pattern; list each member",
            ),
            (
                "[dependencies]\na.b.c = 1\n",
                "dependency key `a.b.c` is not read",
            ),
            ("a = 1 b\n", "line 1: unexpected text after the value"),
        ] {
            assert_eq!(parse(text).err().as_deref(), Some(reason), "{text}");
        }
    }

    #[test]
    fn the_build_tree_binds_each_needed_package_and_nothing_else() {
        let manifest = include_str!("../contract-app/Cargo.toml.in")
            .replace("{package}", "bound")
            .replace("{version}", env!("CARGO_PKG_VERSION"));
        let binding = bind(&manifest, None).unwrap_or_else(|refusal| panic!("{refusal:?}"));
        let repository = fs::canonicalize(repository()).unwrap_or_else(|error| panic!("{error}"));
        let entries: Vec<(&str, &str)> = binding
            .patch
            .lines()
            .skip(2)
            .map(|line| line.split_once(" = ").unwrap_or_else(|| panic!("{line}")))
            .collect();
        assert!(binding.patch.starts_with("\n[patch.crates-io]\n"));
        let names: Vec<&str> = entries.iter().map(|(name, _)| *name).collect();
        for needed in [
            "zeno-fcis-codec",
            "zeno-fcis-core",
            "zeno-fcis-shell-sqlite",
            "zeno-fcis-synthesis",
            "zeno-fcis-value",
        ] {
            assert!(names.contains(&needed), "{needed}");
        }
        // Neither this CLI nor a package only tests need is bound.
        for unneeded in [
            "zeno-fcis-cli",
            "zeno-fcis-generated-code-tests",
            "zeno-fcis",
        ] {
            assert!(!names.contains(&unneeded), "{unneeded}");
        }
        let mut sorted = names.clone();
        sorted.sort_unstable();
        assert_eq!(names, sorted);
        for (name, path) in entries {
            let expected = repository.join("crates").join(name);
            assert_eq!(
                path,
                format!("{{ path = {:?} }}", expected.display().to_string()),
                "{name}"
            );
        }
        assert_eq!(
            binding.lock,
            fs::read(repository.join("Cargo.lock")).unwrap_or_else(|error| panic!("{error}"))
        );
        assert_eq!(
            binding.toolchain,
            fs::read(repository.join("rust-toolchain.toml")).ok()
        );
        // The same binding through --source.
        let named =
            bind(&manifest, Some(&repository)).unwrap_or_else(|refusal| panic!("{refusal:?}"));
        assert_eq!(named.patch, binding.patch);
    }

    #[test]
    fn a_source_tree_that_cannot_bind_the_application_is_refused() {
        let manifest = "[package]\nname = \"app\"\n[dependencies]\nzeno-fcis-core = \"=1.1.0\"\n";
        let scratch =
            std::env::temp_dir().join(format!("zeno-fcis-binding-test-{}", std::process::id()));
        let _ = fs::remove_dir_all(&scratch);
        let write = |path: &str, text: &str| {
            let path = scratch.join(path);
            fs::create_dir_all(path.parent().unwrap_or(&scratch))
                .unwrap_or_else(|error| panic!("{error}"));
            fs::write(path, text).unwrap_or_else(|error| panic!("{error}"));
        };
        let refusal = |source: &Path| {
            bind(manifest, Some(source))
                .err()
                .unwrap_or_else(|| panic!("{} must be refused", source.display()))
        };
        let missing = refusal(&scratch.join("absent"));
        assert!(
            matches!(&missing, Refusal::Unusable(message) if message.starts_with("--source ")),
            "{missing:?}"
        );
        write("Cargo.toml", "[workspace]\nmembers = [\"core\"]\n");
        write(
            "core/Cargo.toml",
            "[package]\nname = \"zeno-fcis-core\"\nversion = \"0.9.0\"\n",
        );
        let older = refusal(&scratch).message().to_owned();
        assert!(
            older.ends_with(&format!(
                "it provides zeno-fcis-core 0.9.0, and this CLI generates applications for {}",
                env!("CARGO_PKG_VERSION")
            )),
            "{older}"
        );
        write(
            "core/Cargo.toml",
            &format!(
                "[package]\nname = \"zeno-fcis-core\"\nversion = \"{}\"\n",
                env!("CARGO_PKG_VERSION")
            ),
        );
        assert!(refusal(&scratch).message().contains(": Cargo.lock: "));
        write("Cargo.lock", "version = 4\n");
        let bound = bind(manifest, Some(&scratch)).unwrap_or_else(|refusal| panic!("{refusal:?}"));
        assert_eq!(bound.lock, b"version = 4\n");
        assert_eq!(bound.toolchain, None);
        let other = "[package]\nname = \"app\"\n[dependencies]\nzeno-fcis-value = \"=1.1.0\"\n";
        assert!(bind(other, Some(&scratch)).err().is_some_and(|refusal| {
            refusal
                .message()
                .ends_with("no workspace member is the package zeno-fcis-value")
        }));
        let _ = fs::remove_dir_all(&scratch);
    }
}
