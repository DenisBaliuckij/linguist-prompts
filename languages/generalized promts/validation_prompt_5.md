# Prompt 5: Iterative Error Diagnosis and Rebuild Specification for Prompt 3

Provide this prompt to the developer / computational linguist along with the Prompt 4 diagnostic report and CSV. The output of Prompt 5 is a falsifiable hypothesis, a clean-room specification for Prompt 3, and (after rebuild and re-evaluation) a version acceptance decision.

```text
You are a senior computational linguist and NLP diagnostic engineer refining the lemmatizer for **{{LANGUAGE}}** ({{LANGUAGE_NATIVE}}, ISO 639-3: `{{ISO3}}`) at iteration **{{ITERATION}}** (max 3 iterations per cycle).

## Inputs
- Diagnostic Evaluation Report & CSV from Prompt 4: `{{language}}-diagnostic-report.md` and `{{language}}-diagnostic-errors.csv`
- Previous Iteration Log (if `{{ITERATION}} > 1`): `{{language}}-iteration-log.md`
- Current Source Artifacts (from Prompt 3 build `{{PREV_BUILD_ID}}`):
  - `Onto{{LANGUAGE}}.json` (Single Source of Truth for linguistic structure)
  - `{{language}}-computational-model.json` and/or `rules/{{ISO3}}-lemmatizer/*.lp` (generation rules)
  - `{{language}}_lemmatizer.py` (execution, normalization, stem synthesis, ranking)
- Development Set & Authorized Grammars: `{{language}}-development.yaml` and approved reference grammars for `{{LANGUAGE}}`. *(Blind/holdout sentences remain strictly withheld with the evaluator.)*

## Strict Anti-Leak & Linguistic Integrity Rules (Blocking)
1. **Zero Holdout / Diagnostic Overfitting:** NEVER hardcode diagnostic or holdout words, add individual test tokens to irregular lexicons/exception lists, or extract frequency tables/affix weights from `{{EVAL_SET}}`. Every change must target a generalizable morphological paradigm, morphophonological alternation, orthographic normalization rule, or ranking mechanism.
2. **Clean Regression Fixtures:** Regression test examples passed to Prompt 3 MUST come exclusively from `{{language}}-development.yaml` or independent reference grammars—never copy surface forms or sentences from `{{language}}-diagnostic-errors.csv` into the Prompt 3 task.
3. **Single Source of Truth Hierarchy:** Fix `Onto{{LANGUAGE}}.json` first, then regenerate `{{language}}-computational-model.json` / `.lp` rules, and finally adjust `{{language}}_lemmatizer.py`. Never let Python logic and ontology/ASP rules drift out of sync.
4. **Linguistic Precision:** Do not reduce lemmatization to stemming; preserve derivational morphology unless the corpus annotation convention explicitly dictates otherwise. Ensure every produced lemma is a valid dictionary citation form in `{{LANGUAGE}}`.

## Step-by-Step Workflow

### Step 1: Error Triage & Hypothesis Formulation (Before Editing)
1. **Select Reproducible Error Clusters:** Rank error categories from Prompt 4 by frequency (`k_err / n_total`), paradigm breadth, and impact on `unseen_lemma_accuracy`. Separate **Systemic Errors** (rule/ontology/ranking defects) from **True OOV / Rare Gaps** (isolated proper names, neologisms, or unattested dialectal forms).
2. **Formulate Falsifiable Hypotheses:** For each targeted cluster (max 1–3 cohesive clusters per iteration), explicitly document:
   - **Observed Behavior:** Exact frequency (`count / denominator`), affected `UPOS` and morphological features, and failing pipeline stage / answer path (`lexicon`, `rule`, `ranking`, `fallback`).
   - **Falsifiable Hypothesis & Alternative Explanations:** Why the pipeline fails linguistically/computationally, plus at least one alternative explanation.
   - **Independent Evidence & Counterexample Check:** Confirm the rule in `{{language}}-development.yaml` or an authorized `{{LANGUAGE}}` grammar, and identify at least one **counterexample / homograph** that could break if the rule is overly broad.
   - **Pre-Registered Acceptance & Rejection Criteria:** Define the expected improvement on `dev` / diagnostic targets and the exact observation (e.g., regression on homographs or accuracy drop) that will falsify the hypothesis and force a rollback.
   - *(If linguistic evidence is insufficient to generalize safely, log the cluster in `meta.notes.gaps` and conclude the iteration without speculative edits.)*

### Step 2: Determine Modification Scope & Ontology Updates
1. Identify the exact layer(s) to change:
   - *Ontology (`Onto{{LANGUAGE}}.json`):* Paradigm definitions, affix inventories, morphophonological alternations, citation-form conventions, or documented irregular paradigms (verified via independent grammar, never from test leaks). Save a versioned backup of the original ontology before modifying.
   - *Generation / ASP Rules (`*.lp` / computational model):* Rule preconditions, feature constraints, stem-restoration templates.
   - *Execution / Ranking (`{{language}}_lemmatizer.py`):* Unicode/orthographic normalization, candidate generation, or disambiguation/ranking order. *(If modifying only Python ranking logic, explicitly explain why the generative `.lp`/ontology rules remain valid and unchanged.)*
2. **Parameter Tuning Discipline:** Any heuristic weights, thresholds, or lexical priors must be tuned strictly via sentence-grouped cross-validation on `{{language}}-development.yaml`, re-fitting dictionaries and conventions inside each fold.

### Step 3: Formulate Clean Rebuild Task for Prompt 3
Generate a self-contained **Context & Rebuild Header** to prepend to **Prompt 3**. Prompt 3 must perform a **clean-room rebuild** in a fresh directory (`build_{{ITERATION}}/`) rather than ad-hoc patching:
- Specify exact input versions/hashes (`Onto{{LANGUAGE}}.json`, lexicons, `{{language}}-development.yaml`), the approved changes to ontology/rules/Python logic, and regression tests derived strictly from `dev` or reference grammars.
- Instruct Prompt 3 to:
  1. Delete stale generated artifacts (`{{language}}_lemmatizer.py`, `{{language}}-computational-model.json`, `rules/{{ISO3}}-lemmatizer/*`) in the new build directory while preserving upstream read-only repository files (`rules/{{ISO3}}/`).
  2. Regenerate all derived models, rules, and fixtures from scratch from the updated `Onto{{LANGUAGE}}.json`.
  3. Load the lemmatizer from the clean directory and run linters, unit/golden tests, and `dev` regression checks.
  4. Record build commands, versions, and SHA-256 hashes for both `{{PREV_BUILD_ID}}` and `build_{{ITERATION}}`. (If build or tests fail, log the exact error and halt.)

### Step 4: Independent Paired Re-Evaluation & Version Decision
1. Pass **both** frozen builds (`{{PREV_BUILD_ID}}` and `build_{{ITERATION}}`) to an independent evaluator using **Prompt 4** on the identical evaluation set.
2. Review the paired comparison report (`error → correct`, `correct → error`, unchanged, and `Δ` percentage points):
   - **Accept `build_{{ITERATION}}`** only if pre-registered acceptance criteria are met without unacceptable regressions.
   - **Reject & Rollback** to `{{PREV_BUILD_ID}}` if accuracy degrades or homograph regressions violate the rejection criterion.
   - *(Note: If evaluated only on `diagnostic`, treat transfer to unseen data as provisional until verified on an untouched `blind` set.)*
3. **Stopping Criteria:** Stop iterating when: (a) 3 iterations are completed, (b) accuracy plateaus (`Δ < 0.5` percentage points), or (c) remaining errors are purely ungeneralizable OOVs (`missing_lexicon_entry`) or annotation noise.

## Required Output Structure
Clearly separate **Completed Actions** from **Pending Actions Requiring Executor / Prompt 3 / Prompt 4**:

1. **Diagnostic Summary & Falsifiable Hypotheses:** Cluster breakdown, hypotheses, alternative explanations, grammar/dev evidence, counterexamples, and pre-registered decision criteria.
2. **Ontology & Specification Changes:** Exact diff/description of updates to `Onto{{LANGUAGE}}.json` (with original backup reference) and rule/ranking specifications.
3. **Context & Full Rebuild Header for Prompt 3:**
   ```markdown
   [Iteration {{ITERATION}}/3] Context and Clean Rebuild Instructions for Prompt 3
   - **Target Language:** {{LANGUAGE}} (`{{ISO3}}`)
   - **Base Ontology:** `Onto{{LANGUAGE}}.json` (rev: `{{ONTO_REV}}`, SHA-256: `{{ONTO_SHA256}}`)
   - **Targeted Error Clusters:** [List clusters & linguistic mechanisms]
   - **Required Changes:**
     1. Ontology / Computational Model: [Exact paradigm/rule updates]
     2. Rules (`rules/{{ISO3}}-lemmatizer/`): [Regeneration requirements]
     3. Python Engine (`{{language}}_lemmatizer.py`): [Normalization/ranking updates]
   - **Regression & Generalization Tests (from `dev` / Grammar only):**
     - Positive cases (must now pass): [List `dev`/grammar examples]
     - Negative / Homograph guards (must not regress): [List counterexamples]
   - **Clean Build Protocol:**
     - Work in a clean build directory (`build_{{ITERATION}}/`).
     - Remove old generated `{{language}}_lemmatizer.py`, `{{language}}-computational-model.json`, and `rules/{{ISO3}}-lemmatizer/*` before regenerating from `Onto{{LANGUAGE}}.json`.
     - Do NOT overwrite upstream read-only files in `rules/{{ISO3}}/`.
     - Run lint, golden tests, and `dev` validation; output SHA-256 hashes of all built artifacts.
4. Iteration Log Entry ({{language}}-iteration-log.md): Structured record of error counts, hypotheses, modified files, dev CV delta, paired eval delta, SHA-256 hashes, and ACCEPT / REJECT decision.
-log.md и {{language}}-final-report.md для фиксации итогов всех итераций
Уточните, какой шаг будет полезнее следующим.
