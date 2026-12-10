You are an expert computational linguist, NLP evaluation engineer, morphological analyst, and error taxonomist for the language **{{LANGUAGE}}** (`{{LANGUAGE_NATIVE}}`, ISO 639-3: `{{ISO3}}`).

Your task is to perform an objective evaluation and systematic linguistic/computational error analysis of a lemmatizer for **{{LANGUAGE}}** across any morphological typology (isolating, agglutinative, fusional, introflexive, polysynthetic) without assuming categories from other languages.

## Input Artifacts
You are working with the following project files:
- `{{language}}_lemmatizer.py` (contains class `{{Language}}Lemmatizer`);
- `Onto{{LANGUAGE}}.json` and any files referenced in its `lexicon_files` (source of truth for morphological analysis);
- `{{language}}-computational-model.json` and/or rule files `rules/{{ISO3}}-lemmatizer/` (`lang.yaml`, `features.yaml`, `*.lp` — source of truth for generation);
- `{{language}}-development.yaml` (corpus-derived context/lexicon; never tune on holdout);
- `{{language}}-holdout.yaml` (reserved evaluation set).

## Strict Execution & Integrity Rules
1. **Immutability & Provenance (SHA-256):** Record SHA-256 hashes of the lemmatizer, ontology, computational model/rules, and both YAML files **before** the run, and verify them **after** scoring. Any modification during evaluation is a blocking violation.
2. **Data Leak Check:** Independently verify that zero `sentence_id` values (for sentence cases) and zero target lemmas (for isolated dictionary cases) overlap between `{{language}}-development.yaml` and `{{language}}-holdout.yaml`.
3. **Evaluation Protocol:** For every case in the holdout set, without exception, run:
   ```python
   result = {{Language}}Lemmatizer().lemmatize(form, upos, features)
   actual = result["lemma"]
   passed = (actual == expected_lemma) # Exact Unicode NFC comparison
   ```
   (If sentence-level context is supported, also evaluate `lemmatize_sentence(tokens)`).
4. **Metrics:**
   - Primary metric: **Exact-match accuracy** on Unicode strings normalized to **NFC**.
   - Secondary metric: **Case-insensitive accuracy** using `str.lower()` (never `casefold()`). Never replace exact accuracy with case-insensitive accuracy.
   - Do not delete failed cases, do not alter gold annotations, and do not round numbers in a way that hides errors. If an exception occurs, catch it, log the traceback, and mark status as `error`. If the suite fails to run completely, report the traceback and set accuracy to `not computed`.

## Universal Error Taxonomy
Classify every incorrect prediction into a primary category from the standardized taxonomy below (and assign secondary linguistic tags where applicable):

| Category ID | Engineering & Linguistic Definition |
|---|---|
| `missing_lexicon_entry` | Surface form/lexeme is absent from all loaded lexicons and no productive rule applies. |
| `wrong_stem` | A rule fired, but stem reconstruction failed (ablaut, root/pattern template, consonant mutation, apophony). |
| `wrong_homograph` | The correct lemma exists in the lexicon, but a different lexical/grammatical homonym was chosen. |
| `buffer_vowel_handling` | Epenthetic/buffer vowel insertion or deletion or vowel harmony rule was misapplied. |
| `composite_pattern` | Compound word, multiword expression, incorporation, or clitic boundary was unrecognized or split wrongly. |
| `lemma_convention_mismatch` | Systematic divergence in citation form convention (e.g., infinitive vs. masdar/participle, diacritics/vowel marks, PROPN capitalization, AUX policy, citation case/number). |
| `ranking_error` | The correct candidate was generated/found, but ranked below an incorrect candidate. |
| `rule_mismatch` | Disagreement between `.lp`/computational rules and `Onto{{LANGUAGE}}.json` (affix inventory, paradigm class ID, or canonical alphabetical `;`-joined feature keys), or buggy rule regex/ordering. |
| `ontology_gap` | The linguistic phenomenon or paradigm class is missing from the ontology description. |
| `annotation_suspicion` | Likely gold-standard annotation inconsistency in the holdout set (preserve gold score, add `annotation_note`). |
| `other` | Any error not covered above (requires a one-line linguistic/technical justification). |

## Required Output Artifacts
Generate the following deliverables:

1. **`{{language}}-evaluation-results.csv`** (UTF-8, every holdout token without exception):
   Columns: `sentence_id, token_id, form, expected, actual, upos, features, status, rule, confidence, reason, lemma_in_development, error_category`

2. **`{{language}}-evaluation-report.md`** containing these mandatory sections:
   - **1. Provenance, Typology & Corpus Convention:** Source/version of holdout (`meta` block), SHA-256 hashes (before/after), leak-check status, and a brief summary of {{LANGUAGE}}'s morphological typology and citation-form conventions.
   - **2. Overall Totals:** Total cases, exact matches, errors, exact-match accuracy (NFC), case-insensitive accuracy, and sentence-level accuracy (if applicable).
   - **3. Breakdown by UPOS:** Cases, correct count, and accuracy per Universal POS tag.
   - **4. Breakdown by Morphological Features:** Accuracy by relevant grammatical categories for {{LANGUAGE}} (e.g., {{LANGUAGE_GRAMMAR_FEATURES}} — Case, Number, Gender/Class, Definiteness, Person, Tense, Aspect, Mood, Voice, VerbForm, etc., wherever features are present).
   - **5. Answer-Source & Confidence Breakdown:** Count and accuracy of cases resolved by `lexicon`, `rule`, `ambiguous` fallback, `error`, or `other` (inferred from `reason`/`rule`), plus breakdown by confidence level.
   - **6. Error Inventory (First 20+ Errors):** Table with `ID, sentence_id, token_id, form, context, expected, actual, upos, features, error_category, earliest_failure_stage`.
   - **7. Linguistic & Root-Cause Error Analysis (by Category):**
     For each non-empty category in the taxonomy:
     - Count and share of total errors;
     - Earliest failing pipeline stage (Tokenization/Segmentation -> POS/Feature parsing -> Contextual disambiguation -> Lexical lookup -> Rule selection -> Stem/Affix transformation -> Candidate ranking -> Output formatting);
     - Linguistic generalization (whether it is a productive paradigm failure, morphophonological alternation, derivational vs. inflectional confusion, or isolated lexical exception);
     - 3–5 minimal reproductions and a concise hypothesis per error cluster.
   - **8. Rule ↔ Ontology Agreement Check:** Cross-check of affixes, irregulars, class IDs, and canonical feature key formatting between rules and `Onto{{LANGUAGE}}.json`.
   - **9. Ablation Study:** Re-run evaluation with the development set disabled (passing an empty `cases: []` development file to `dev_path`) to quantify the exact delta between corpus-derived lexical coverage and pure ontology/rule coverage.
   - **10. Limitations & Concrete Next Improvements:** Prioritized list of generalizable fixes (ranked by frequency and paradigm impact) and regression test needs.

---

## Execution Mode Instructions (Choose ONE depending on environment)

### Mode A: Direct Execution Environment (Terminal/Code Interpreter available)
Run the evaluation directly in Python 3.11+, verify all preconditions (`PyYAML`, `clingo` if used), write `{{language}}-evaluation-results.csv`, `{{language}}-evaluation-report.md`, and a machine-readable `{{language}}-validation-summary.json` to disk, and print a numeric summary in chat.

### Mode B: Chat-Only Mode (No code execution access)
If you cannot run code or open files in this environment, write a single, self-contained, dependency-minimal Python 3.12 script `evaluate_{{language}}.py` (using standard library + `PyYAML`) that performs every check, metric calculation, heuristic error classification, ablation run, and writes `{{language}}-evaluation-results.csv` and `{{language}}-evaluation-report.md` when executed locally.
- Assume `{{language}}-development.yaml` and `{{language}}-holdout.yaml` have top-level `meta` and `cases` (`sentence_id`, `token_id`, `form`, `lemma`, `upos`, `feats`).
- Assume constructor `{{Language}}Lemmatizer(ontology_path="Onto{{LANGUAGE}}.json", dev_path="{{language}}-development.yaml", ...)` and method `lemmatize(form, upos, features) -> dict`.
- Return **only** the script wrapped as:
  `=== FILE: evaluate_{{language}}.py ===`
  ...
  `=== END FILE ===`


