# Private held-out corpus comparison and reporting

**Software implemented; actual players/guests remain deferred.** The private corpus CLI now prepares opted-in packages, adds retained raw trials without a quality prefilter, compares frozen CPU candidates and reports per-language/condition confusion, abstention and uncertainty. See the [usage guide](../speaker-corpus-evaluation.md) and verification scope (private local verification). This completes the independent reporting tool, not the actual-room measurements or feature release. Preserve the full speaker-feature goal and current reviewed/manual defaults.

## Local corpus preparation

Provide a local CLI that reads an explicitly biometric-opted-in campaign package and selects one table session. Validate the package and extract only the chosen active profiles' enrollment samples and relevant calibration/held-out probe audio into a new private work directory. Do not copy dialogue, NPC voice assets, unrelated people, existing settings or credentials. Existing exports exclude biometrics by default; explain why an opted-in package is needed. No import into the main library and no remote service.

Create an editable corpus manifest with opaque physical-speaker/source IDs, split, source/normalized SHA-256, enrollment style and explicit annotations for language, natural/acting/stress condition, sitting and original recording group. Probe language/condition are not currently captured by the enrollment UI, so keep unknown values explicit until the GM supplies them. Require an independence/consent confirmation before evaluating. Original recordings/crops must not cross enrollment/calibration/held-out splits as independent trials; verify exact normalized duplicates and declared source-group boundaries, while documenting that hashes cannot discover all re-encodings/crops.

Keep physical ground truth private and separate from any NPC/casting/name claim. Never call the LLM/TTS or create an NPC contact, conversation or introduction during evaluation. Guest physical IDs should be distinct from an absent enrolled identity; mixed/NPC-playback negatives should be explicit, not relabelled as a known single speaker.

## Frozen model/protocol evaluation

Re-embed the same normalized corpus using the installed pinned CPU candidates sequentially. Record exact model/runtime/preprocessing hashes, thread configuration, manifest hash and every input source hash. Build natural/acting prototypes from enrollment only, enforcing the app's sample/voiced-speech rules. Fit threshold/margin from calibration only using the current **open-set-windows-v2** gate. Freeze the resulting configuration before scoring held-out recordings. Expected held-out labels must not enter the decision function or tune thresholds/model choice. Invalid/ineligible input must remain a counted rejection, not silently disappear from the report.

Report failures to enroll/calibrate honestly without switching to an invented safe threshold. No self-training. Keep embeddings/voiceprints out of shareable reports; private per-trial audit may retain source IDs/hashes, ground truth, decision/quality reason and raw score/margin. Default output stays in ignored local work storage.

## Metrics and tests

Produce JSON and readable Markdown with exact numerator/denominator for known misassignment, correct/automatic coverage, guest/negative false acceptance, unknown/uncertain/ineligible abstention and per-speaker confusion. Show both eligible-only and all-input denominators where they answer different questions; never exclude rejected/noisy trials without disclosure. Include English/pt-BR/unknown, natural/acting and room-condition slices, and guest-novelty/source-sitting caveats. Use declared confidence intervals (e.g. two-sided 95% Wilson) and null/insufficient status for zero denominators. Do not present similarity as a probability or a few repeats as independent trials.

Test interval edge cases, exact counts/confusion, ineligible inclusion, split/hash/group leakage rejection, missing annotations, no calibration/held-out mixing, blindness to held-out expected labels, model/profile/protocol compatibility and byte-identical frozen inputs. Use deterministic vectors for software tests only; never generate fake actual-room accuracy. Exercise the CLI/package path with a private isolated synthetic fixture and assert no main-library/NPC side effects.

The tool can state numerical target checks for the declared sample, but must keep full-feature qualification false: independent real-player corpus, actual echo/acting/overlap/phone and the uninterrupted 30-minute real-table session remain required. Update documentation/audit/milestones only for verified deliverables; do not lower release gates.
