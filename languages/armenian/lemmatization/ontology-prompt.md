# Stage 1. Modern Eastern Armenian morphological ontology

You are a specialist in Armenian linguistics and a linguistic data engineer.
Build one JSON file, `OntoArmenian.json`, for Modern Eastern Armenian
(ISO 639-3: hye, ISO 639-1: hy, standard written language of the Republic of
Armenia, reformed orthography). Work only with the attached sources. Do not
add facts from memory and do not invent rules, examples or references.

Input A: a general ontology of human language grammar (GOLD OntoLing).
Input B: the attached grammars, dictionaries, paradigm tables and
descriptions of Eastern Armenian: see the source packet below for the standalone run.
Input C (optional): the annotation guidelines of the gold corpus that will be
used for evaluation (for example, the UD Armenian documentation). Use it only
for lemma conventions, never as a source of test items.

Task: keep the sections of Input A that are compatible with Armenian, but
fill them only with facts from Input B and Input C. Do not produce a reduced
demonstration ontology: transfer every fact and paradigm in Input B that is
relevant for lemmatization. The main goal of the file is to support a
working rule-based lemmatizer with the broadest coverage the sources allow.
The Morphology module must contain:

- parts of speech and the citation (dictionary) form of each one;
- noun declension: number (-եր after monosyllabic stems, -ներ after
  polysyllabic stems, and the exceptions listed in the sources), the cases
  (nominative/accusative, genitive/dative, ablative, instrumental, locative),
  the definite article -ը / -ն, the possessive suffixes -ս and -դ, and the
  order in which these suffixes combine;
- declension classes other than the -ի class (for example -ու, -ան, -ոջ,
  -ց, internal vowel change such as մայր -> մոր, the -ություն -> -ության /
  -ությամբ type), with the stem alternations each class causes;
- stem alternations that make stripping a suffix insufficient: reduction of
  ի and ու in the last syllable (գիրք -> գրքի), the glide յ after vowel-final
  stems, ա/ո-final names, and any case where the lemma cannot be restored by
  a rule alone;
- verb conjugation: the -ել and -ալ classes, the -նել / -չել / -անալ /
  -ենալ subclasses, the infinitive, the participles and converbs (-ում,
  -ել, -ած, -ելու / -ալու, -ող, -ելիս, the connegative), the aorist stems
  (-եց-, -աց-, -ավ), subjunctive, conditional (կ- prefix), imperative,
  the negative prefix չ-, the passive -վ- and the causative -ացն- / -եցն-;
- adjective degree (-ագույն, ամենա-) and substantivized adjectives;
- the personal, demonstrative, reflexive, relative and interrogative
  pronoun paradigms as full "form -> lemma" tables;
- irregular and suppletive paradigms (for example the verbs of being,
  coming, giving, eating, doing, putting, carrying) as full
  "form -> lemma" tables or as references to a machine-readable lexicon;
- orthographic facts that affect matching: the ligature և, the digraph ու,
  capitalization of proper names, and the in-word emphasis, exclamation
  and question marks ՛ ՜ ՞ which must be removed before lookup;
- every lemma convention of the target corpus (Input C) that differs from
  a plain dictionary form, for example which lemma auxiliary forms take,
  whether passive and causative forms are lemmatized to the base verb,
  how pronoun and proper-noun lemmas are written;
- every condition under which a surface form is ambiguous and one rule is
  not enough.

For every rule record: an id, the input pattern, the output lemma or the
operation, the conditions (part of speech and morphological features,
written with the exact feature names of the target corpus, e.g. UD writes
possessive suffixes as `Person[psor]`, not `Poss`), at least one example
"form -> lemma" that is attested in Input B, the source, and a status:
`rule`, `lexicon_required` or `ambiguous`. If a rule has several possible
outputs (for example -ում -> -ել or -ալ) and Input B contains a
machine-readable lexicon, count in that lexicon how often each output is
correct and record the counts; if one output covers at least 60% of at
least 10 attested forms, record it as `default_replacement` together with
the counts as evidence. Do not choose defaults from intuition. If a machine-readable dictionary or
paradigm table is part of Input B, do not copy it into the JSON; register
it in `lexicon_files` with its file name, format, columns, licence and
the lemma convention it follows. Do not fill unknown data with plausible
guesses: leave it out and add a record to `gaps` with the reason.

In `meta` give: title, version, language, ISO codes, every source that was
actually used, the date and the scope. Before answering, check that the
JSON is valid, that every example really follows its rule (and, when a
paradigm table is available, that the example has the grammatical tags the
rule claims) and that every fact has a source. Remove rules whose
examples cannot be found and list rules without an attested example under
`verification`.

Return only valid UTF-8 JSON, with no Markdown and no comments.

## Source packet for the standalone run

Inputs embedded here are sufficient for a source-limited run in a text-only evaluator. Keep the requested output as one complete JSON object. Record any unsupported sections in `gaps`. Distinguish missing evidence from evidence that a grammatical feature is absent.

### Input A. Structural outline

Use these top-level modules of the lab's [published GOLD template description](https://github.com/DenisBaliuckij/linguist-prompts/blob/e3d0a98ff5a69d3a3ad1a1a728ab5e4bbef75f67/languages/chinese/en_building_ontology_cmn.md). Only the schema is shared across languages. Attach the complete GOLD template for a full build.

- meta (title, version, description, sources, language_name, iso_code, classification, speaker_population, location, dialects, standard_dialect, gold_base_uri)
- Core_Foundations (Language, Linguistic_System, Linguistic_Taxon, Genetic_Taxon, Geographic_Taxon, Political_Taxon, Endangerment_Taxon, Language_Family, Language_Subfamily, Dialect, The_Linguistic_Sign, Linguistic_Unit, Language_varieties)
- Phonetics_and_Phonology (Phonetics, Phonetic_Units, Phonetic_Features, Phonetic_Rules, Segment_Units — Consonants/Vowels, Suprasegmental_Units, Phonological_System, Orthographic_System)
- Morphology (Basic_Units — Word/Morpheme/Affix, Morphological_Operations — Inflection/Derivation, The_Lexicon_and_Paradigms, Morphological_Meanings_and_Categories, Key_Categories_for_Nouns, Key_Categories_for_Verbs, Morphological_Typology, Part_Of_Speech_Property, GOLD_Specific_Morphological_Classes, GOLD_Specific_Grammatical_Categories)
- Syntax (Core_Foundations, Syntactic_Categories_and_Features, Constituency_and_Phrase_Structure, Clause_and_Sentence_Types, Communicative_Categories, Syntactic_Relations)
- Semantics (Core_Theoretical_Foundations, Lexical_Semantics, Grammatical_Semantics, Semantics_of_the_Sentence, Reference_and_Quantification)
- Interfaces_and_Integration (Phonetics-Phonology, Phonology-Morphology, Morphology-Syntax, Syntax-Semantics, Semantics-Pragmatics)
- Relations_and_Properties (Object_Properties, Datatype_Properties)

### Inputs B and C. Grammar and UD conventions

[Case](https://github.com/UniversalDependencies/docs/blob/51cce8ec5ed03495439048926fc01058b71fdc5d/_hy/feat/Case.md) and [Number](https://github.com/UniversalDependencies/docs/blob/51cce8ec5ed03495439048926fc01058b71fdc5d/_hy/feat/Number.md), Universal Dependencies Armenian documentation.

- The documented singular oblique forms for դպրոց include դպրոցի (dative), դպրոցից (ablative), դպրոցով (instrumental) and դպրոցում (locative). The dative of մայր is մոր. Keep these paradigms distinct.
- Direct objects can carry nominative or dative morphological case in this annotation. Preserve the observed UD tag. The number inventory includes singular, plural and collective values.
- [Degree](https://github.com/UniversalDependencies/docs/blob/51cce8ec5ed03495439048926fc01058b71fdc5d/_hy/feat/Degree.md) gives the single-word superlative ամենախելացի for խելացի and also lists analytic alternatives. Keep multiword and single-word realizations separate.
- [VerbForm](https://github.com/UniversalDependencies/docs/blob/51cce8ec5ed03495439048926fc01058b71fdc5d/_hy/feat/VerbForm.md) describes the imperfective participle. Training rows below attest the final ել → ում alternation for the three listed verb lemmas. They do not establish that it applies to every verb ending in ել.
- Each row below has a sentence and token ID in the training source. Use it as evidence for the given cell. Record unattested cells as gaps. These selected examples cannot establish corpus-wide frequencies.

Selected records from Universal Dependencies Armenian-ArmTDP (ArmTDP team, Yerevan State University), `hy_armtdp-ud-train.conllu`, revision [a9715acf](https://github.com/UniversalDependencies/UD_Armenian-ArmTDP/blob/a9715acf24ed8d75aaea31f12fe0465d6e6679dd/hy_armtdp-ud-train.conllu). Adaptation: columns selected and ordered for this input. The adapted records are distributed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

```tsv
sent_id	token_id	form	lemma	upos	feats
social-00BP-00020IOU	6	էր	եմ	AUX	Aspect=Imp|Mood=Ind|Number=Sing|Person=3|Polarity=Pos|Tense=Imp|VerbForm=Fin
social-00BP-00020IOU	10	գործարանի	գործարան	NOUN	Animacy=Nhum|Case=Dat|Definite=Ind|Number=Sing
social-00BP-00020IOU	14	ղեկավարների	ղեկավար	NOUN	Animacy=Nhum|Case=Dat|Definite=Ind|Number=Plur
social-00BP-00020IOU	18	արտադրության	արտադրություն	NOUN	Animacy=Nhum|Case=Dat|Definite=Ind|Number=Coll
social-00BP-00020IOU	20	կազմակերպիչների	կազմակերպիչ	NOUN	Animacy=Hum|Case=Dat|Definite=Ind|Number=Plur
social-00BP-00020IOU	28	տալիս	տալ	VERB	Aspect=Imp|Subcat=Tran|VerbForm=Part|Voice=Act
social-00BP-00020IOU	29	էին	եմ	AUX	Aspect=Imp|Mood=Ind|Number=Plur|Person=3|Polarity=Pos|Tense=Imp|VerbForm=Fin
social-00BP-00020IOU	33	անունը	անուն	NOUN	Animacy=Nhum|Case=Nom|Definite=Def|Number=Sing
social-00BP-00020IOV	5	ինձ	ես	PRON	Case=Dat|Number=Sing|Person=1|PronType=Prs
social-00BP-00020IOV	6	տանում	տանել	VERB	Aspect=Imp|Subcat=Tran|VerbForm=Part|Voice=Act
social-00BP-00020IOU	19	լավ	լավ	ADJ	Degree=Pos
social-00BP-00020IP3	6	վճռում	վճռել	VERB	Aspect=Imp|Subcat=Tran|VerbForm=Part|Voice=Act
social-00BP-00020IP4	3	աշխատում	աշխատել	VERB	Aspect=Imp|Subcat=Intr|VerbForm=Part|Voice=Mid
social-00BP-00030IP6	10	վերհիշում	վերհիշել	VERB	Aspect=Imp|Subcat=Tran|VerbForm=Part|Voice=Act
```
