/-
The meta-kernel rulebook: one library.

Ports of five earlier Lean 4.19.0 files (`Rules`, `Prune`, `Extension`, `Witness`, `Checkpoint`), the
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
import MetaKernel.RegisteredEncoding

namespace MetaKernel

/-- Reading: five decision tables accept exactly the cases that are sound in their stated
    meanings: certificates over all candidates, certificates over every family, labels, scope
    relations and existence transport. The scored transport table has a soundness theorem only
    (`Gate.scoredTransport_sound`) and refuses some sound instances. -/
theorem rulebook_tables_exact :
    (∀ q c s, admits q c s = true ↔ Sound q c s) ∧
    (∀ q c s, admits q c s = true ↔ Family.SoundIn q c s) ∧
    (∀ e c b, Gate.labelAdmits e c b = true ↔ Gate.LabelSound e c b) ∧
    (∀ r, Gate.reuseAdmits r = true ↔ Gate.ReuseSound r) ∧
    (∀ p t, Gate.existenceTransportAdmits p t = true ↔ Gate.ExistenceTransportSound p t) :=
  ⟨admits_iff_sound, Family.admits_iff_sound_in_family, Gate.labelAdmits_iff, Gate.reuseAdmits_iff,
    Gate.existenceTransportAdmits_iff⟩

#print axioms rulebook_tables_exact

end MetaKernel
