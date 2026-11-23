/-
The meta-kernel rulebook: one library.

Ports of the owner's five files (`Rules`, `Prune`, `Extension`, `Witness`, `Checkpoint`), the
general statements built on them (`QuestionKinds`, `Family`, `Reuse`, `Summary`, `Obstruction`,
`Transport`, `ExactTransport`)
and the gate's decision tables with their exactness theorems (`Gate`).
-/
import MetaKernel.Rules
import MetaKernel.Prune
import MetaKernel.Extension
import MetaKernel.Witness
import MetaKernel.Checkpoint
import MetaKernel.QuestionKinds
import MetaKernel.Family
import MetaKernel.Reuse
import MetaKernel.Summary
import MetaKernel.Obstruction
import MetaKernel.Transport
import MetaKernel.ExactTransport
import MetaKernel.Gate

namespace MetaKernel

/-- Reading: each of the gate's tables admits exactly the cases that are sound in its stated
    meaning: certificates for question kinds over all candidates and over every family, labels,
    scope relations, transports of existence and transports of a count. -/
theorem rulebook_tables_exact :
    (∀ q c s, admits q c s = true ↔ Sound q c s) ∧
    (∀ q c s, admits q c s = true ↔ Family.SoundIn q c s) ∧
    (∀ e c b, Gate.labelAdmits e c b = true ↔ Gate.LabelSound e c b) ∧
    (∀ r, Gate.reuseAdmits r = true ↔ Gate.ReuseSound r) ∧
    (∀ p t, Gate.existenceTransportAdmits p t = true ↔ Gate.ExistenceTransportSound p t) ∧
    (∀ t, Gate.countTransportAdmits t = true ↔ Gate.CountTransportSound t) :=
  ⟨admits_iff_sound, Family.admits_iff_sound_in_family, Gate.labelAdmits_iff, Gate.reuseAdmits_iff,
    Gate.existenceTransportAdmits_iff, Gate.countTransportAdmits_iff⟩

#print axioms rulebook_tables_exact

end MetaKernel
