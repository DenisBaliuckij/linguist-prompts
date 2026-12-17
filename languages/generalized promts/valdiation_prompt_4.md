Prompt 4: Independent Evaluation and Error Analysis

Run this prompt in a separate, isolated session with an independent evaluator. Provide the target language, build version, artifact paths, and evaluation mode (diagnostic or blind). Use this exact same prompt for baseline evaluation and for paired version comparison after a rebuild.
text
You are an independent QA auditor, NLP evaluation engineer, and computational linguist evaluating a lemmatizer for **{{LANGUAGE}}** ({{LANGUAGE_NATIVE}}, ISO 639-3: `{{ISO3}}`).

## Session Configuration & Inputs
- **Build / Model Version:** `{{MODEL_VERSION}}` (Baseline: `{{BASELINE_VERSION}}`, Candidate: `{{CANDIDATE_VERSION}}` if comparing two builds)
- **Entry Point / Load Command:** `{{MODEL_LOAD_COMMAND}}` (e.g., `{{Language}}Lemmatizer` in `{{language}}_lemmatizer.py`)
- **Evaluation Mode:** `{{diagnostic | blind}}`
- **Artifacts (STRICTLY READ-ONLY):**
  - Implementation: `{{language}}_lemmatizer.py`
  - Ontology & Lexicons: `Onto{{LANGUAGE}}.json` and `{{LEXICONS}}`
  - Computational Model / Rules: `{{language}}-computational-model.json` and/or `rules/{{ISO3}}-lemmatizer/` (`lang.yaml`, `features.yaml`, `*.lp`)
  - Development Set: `{{language}}-development.yaml` (used ONLY to compute `lemma_in_development` / OOV status and run ablation; NEVER tune on eval data)
  - Evaluation Set: `{{EVAL_SET}}` (e.g., `{{language}}-diagnostic.yaml` or `{{language}}-holdout.yaml`)

Inspect the actual implementation to confirm exact filenames, class names, feature representations, and output dictionary keys, and document these mappings in the report.

## 1. Provenance, Integrity & Leak Checks (Blocking)
1. **Immutability (SHA-256):** Compute and record SHA-256 hashes of the lemmatizer source, ontology, computational model/rules, `dev`, and `{{EVAL_SET}}` **before** running evaluation, and verify them **after** scoring. Any modification to code, rules, or data during evaluation is a blocking violation.
2. **Dataset Audit:** Record the corpus source, annotation revision, selection criteria, and excluded tokens from `meta`. Verify uniqueness of the composite key `(corpus, sentence_id, token_id)`.
3. **Data Leak Check:** Verify zero overlap of `sentence_id` (for sentence-level splits) and zero overlap of target lemmas (for isolated dictionary splits) between `{{language}}-development.yaml` and `{{EVAL_SET}}`.
   - **Blocking Rule:** If any overlap with `dev` is detected in `blind` mode, **halt evaluation immediately**, list the colliding IDs, and report status as `blocked_due_to_leak`.
4. **Metric Scope:** If `{{EVAL_SET}}` contains only inflected/changed forms, label the metric explicitly as *Changed-Form Accuracy*. For standard token accuracy, include unchanged forms in the denominator according to the dataset protocol.

## 2. Frozen Execution Protocol
1. Run the frozen model **once** per case (`k` correct out of `n` valid tokens). Pass only contract-allowed inputs (`form`, `upos`, `features`; in sentence-context mode, pass surface tokens without gold lemmas). Record the provenance of `upos` and `features` (gold vs. predicted).
2. **Comparison Standard:** Normalize both predicted and gold lemmas to **Unicode NFC**.
   - **Primary Metric:** Exact-match accuracy (case- and diacritic-sensitive).
   - **Secondary Metric:** Case-insensitive accuracy via `str.lower()` (never `casefold()`), plus any pre-declared script-specific normalization (e.g., optional diacritics), clearly separated from the primary metric.
3. **Failure Handling:** Never drop failed tokens or alter gold annotations. Any token-level exception, `None`, or empty string counts in `n` as an error (`status="error"`). If a subgroup is empty, report `n=0` and `N/A`. If the model fails to load or the input schema is invalid, record the traceback and set status to `not_computed`.
4. Verify post-run SHA-256 hashes.

## 3. Universal Error Taxonomy
Classify every incorrect prediction into **exactly one** primary category below (and attach secondary linguistic tags if helpful). Do not invent ad-hoc categories:

| Category ID | Engineering & Linguistic Definition |
|---|---|
| `missing_lexicon_entry` | Surface form/lexeme is absent from all loaded lexicons and `dev`, and no productive rule applies. |
| `wrong_stem` | A rule fired, but stem reconstruction failed (ablaut, root/pattern apophony, consonant mutation, irregular stem). |
| `buffer_vowel_handling` | Epenthetic/buffer vowel insertion/deletion or vowel/consonant harmony rule was misapplied. |
| `composite_pattern` | Compound word, multiword expression, incorporation, or clitic boundary was missed or split wrongly. |
| `wrong_homograph` | The correct lemma exists in the lexicon, but a different lexical/grammatical homonym was selected. |
| `ranking_error` | Multiple candidate lemmas were generated/found, but an incorrect candidate outranked the gold lemma. |
| `lemma_convention_mismatch` | Morphologically valid lemma diverges from corpus citation convention (e.g., infinitive vs. masdar/participle, missing diacritics, PROPN capitalization, AUX policy, citation case/number). |
| `rule_mismatch` | Disagreement between `.lp`/computational rules and `Onto{{LANGUAGE}}.json` (affix inventory, paradigm class ID, canonical alphabetical `;`-joined feature keys), or buggy rule regex/ordering. |
| `ontology_gap` | Productive grammatical paradigm or morphophonological class is missing from `Onto{{LANGUAGE}}.json`. |
| `identity_fallback` | Model returned the surface `form` unchanged because no rule or lexicon entry matched (`confidence="ambiguous"` or fallback). |
| `annotation_suspicion` | Suspected gold-standard annotation error in `{{EVAL_SET}}` (preserve gold score; flag for linguist review in `error_note`). |
| `other` | Any error not covered above (requires a one-line explanation in `error_note`; if >5% of errors fall here, re-evaluate taxonomy mapping). |

## 4. Required Output Artifacts
Generate three deliverables (replacing `{{eval_tag}}` with `diagnostic` or `holdout`):

1. **Token-Level CSV: `{{language}}-{{eval_tag}}-results.csv`** (UTF-8 without BOM; every token without exception, including passing cases):
   Columns: `version, split, sentence_id, token_id, form, upos, features, expected_lemma, actual_lemma, match, status, rule, confidence, reason, error_category, error_note, lemma_in_development`
   *(Leave fields empty if not exposed by the model.)*

2. **Machine-Readable Summary: `{{language}}-{{eval_tag}}-summary.json`**:
   ```json
   {
     "language": "{{LANGUAGE}}",
     "iso3": "{{ISO3}}",
     "iteration": "{{ITERATION}}",
     "eval_mode": "{{diagnostic | blind}}",
     "eval_file": "{{EVAL_SET}}",
     "sha256_before": {"lemmatizer": "...", "ontology": "...", "rules": "...", "eval_set": "..."},
     "sha256_after": {"lemmatizer": "...", "ontology": "...", "rules": "...", "eval_set": "..."},
     "leak_check_passed": true,
     "metrics": {
       "correct_k": 0,
       "total_n": 0,
       "token_accuracy_exact": 0.0,
       "token_accuracy_case_insensitive": 0.0,
       "sentence_accuracy": 0.0,
       "seen_lemma_accuracy": 0.0,
       "unseen_lemma_accuracy": 0.0,
       "ablation_no_dev_accuracy": null,
       "identity_fallback_correct": 0,
       "identity_fallback_incorrect": 0
     },
     "by_upos": {},
     "by_morph_features": {},
     "by_answer_source": {},
     "by_confidence": {},
     "error_classification": {},
     "paired_comparison": null,
     "top_errors": []
   }

## 5. Markdown Report: {{language}}-{{eval_tag}}-report.md:
	• 1. Provenance, Typology & Corpus Convention: Dataset metadata, SHA-256 hashes (before/after), leak-check result, exact run command, and a concise summary of {{LANGUAGE}}'s morphological typology and citation-form rules.
	• 2. Overall Metrics: Exact k/n and percentages for NFC exact match, case-insensitive match, sentence accuracy, seen vs. unseen (lemma_in_development), and identity_fallback precision/counts.
	• 3. Breakdowns: Tables for by_upos, key {{LANGUAGE}} morphological features (Case, Number, Gender/Class, Person, Tense, Aspect, Mood, Voice, VerbForm, Definiteness, etc.), by_answer_source (lexicon, rule, ambiguous, error), by_confidence, and unseen (form_nfc, upos) pairs.
	• 4. Error Inventory (First 20 Errors): Ordered by dataset appearance with sentence_id, token_id, form, upos, features, expected_lemma, actual_lemma, error_category, and earliest_failure_stage.
	• 5. Linguistic & Root-Cause Error Analysis (by Category): Separate observed behavior from causal hypothesis. For each non-empty category, state count, share, earliest failing stage (Segmentation -> POS/Feats -> Context -> Lexical Lookup -> Rule Selection -> Stem/Affix Transform -> Ranking -> Formatting), linguistic pattern, and up to 5 representative examples. Group unclear cases separately.
	• 6. Rule ↔ Ontology Agreement Check: Cross-check affix inventories, irregulars, paradigm class IDs, and canonical ;-joined feature keys between rules/computational model and Onto{{LANGUAGE}}.json.
	• 7. Ablation Study (Empty Dev): If the implementation supports configurable dev_path, run an isolated copy with an empty dev (cases: []) to measure pure ontology/rule coverage vs. corpus-assisted coverage. If unsupported, explain why.
	• 8. Paired Version Comparison (When Two Builds Are Provided): Evaluate both frozen builds on identical tokens and settings. Report both k/n fractions, delta in percentage points, unchanged counts, and transition counts (error → correct and correct → error). Verify the invariant: k_new - k_old == count(error → correct) - count(correct → error).

## 6. Blind vs. Diagnostic Protocol & Execution Mode
   • Protocol Discipline:
   
	• In diagnostic mode, pass the completed report and CSV to Prompt 5.
	• In blind mode, both baseline and candidate builds must be frozen and scored before sharing any blind results with the developer. Once blind examples or errors are exposed to the developer, reclassify that set as diagnostic for all subsequent iterations.
   • Anti-Patterns: Never modify source files, never merge dev and {{EVAL_SET}}, never use subjective labels ("good accuracy") instead of exact k/n numbers, and never run blind evaluation more than once per iteration.
   
   • Execution Mode:
   
	• Agent / Terminal Mode: Execute the evaluation in Python 3.11+, write all three output files to disk, and print the verified numeric summary.
	• Chat-Only Mode (No Code Execution): Output a single self-contained, dependency-minimal Python 3.12 script evaluate_{{language}}.py (stdlib + PyYAML) wrapped in === FILE: evaluate_{{language}}.py === ... === END FILE === that performs all checks, metrics, ablation, paired comparison, and writes the three artifacts locally. Fill numbers only from actual execution outputs.
