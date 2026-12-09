# Stage 3. Eastern Armenian inflection rules (ISO 639-3: hye)

Generate the Clingo inflection rules for Modern Eastern Armenian from the read-only input below. This is the generation half of the [general stage-3 prompt](../../general/lemmatization/prompts.md). The reference language directory for the external comparison is `rules/hye`; deliver new files under `rules/hye_gen/`.

Start the answer with the first output filename and a fenced `clingo` block containing its full ASP program. Emit each further .lp file the same way, followed by `lang.yaml` and `features.yaml` in fenced `yaml` blocks. In file-writing mode the files themselves contain raw source. Render actual Armenian inflection, treating examples in the instructions below only as format illustrations. Declare categories and feature values that occur in the supplied evidence. Compile each documented inflection class into class membership facts and generation rules; use `noun_class/2`, `verb_class/2` and `adj_class/2` for the corresponding categories. Keep class-conditioned alternations distinct from lexical exceptions. Ground a productive rule only for supported classes and list independently attested irregular cells. When execution is available, lint the files and generate the supplied paradigm cells. In a text-only run, report that execution was unavailable.

#### `.lp` files

Generation rules only, in the `lingua-rules` formalism. Two patterns you will use constantly:

**A rule that applies to any lemma not flagged irregular:**

```prolog
form(Lemma, "number=plural", @suffix(Lemma, "s")) :-
    input_lemma(Lemma),
    not irregular(Lemma).

irregular("child").
form("child", "number=plural", "children").
```

**A rule that applies only to a specific inflection class** (this is the pattern for fusional languages with many declension/conjugation classes; `noun_class/2` and `verb_class/2` are the mechanism):

```prolog
noun_class("школа", f_a).
form(L, "case=gen;number=sing", @strip_suffix_add(L, 1, "ы")) :-
    noun_class(L, f_a),
    not irregular(L).
```

Use the same shape for `verb_class/2` and `adj_class/2`. The class identifiers (`f_a`, `m_hard`, …) are yours to choose, but they must be declared consistently and must match the declension/conjugation classes in the ontology.

Other requirements:

- **Canonical order of feature keys**: sort dimensions by name and join with `;` (`number=plural;tense=past`).
- `irregular("x")` disables every rule with `not irregular(Lemma)` — for such lemmas, list every form explicitly.
- Helpers: `@suffix`, `@prefix`, `@strip_suffix_add`.
- `lingua-rules lint hye_gen` must pass without errors. This is a hard prerequisite before golden-file tests.
- **Do not** add reverse rules, `form_is/1`, `candidate_lemma/3`, or any analysis predicate. The separate analysis artifact is outside this generation-only run.

## Read-only input for this run

This input is a small, manually transcribed Armenian paradigm inventory. It makes a separate test of the rule generator possible even when the evaluator sends one file at a time. It covers the following cells only. No output of the ontology run or reference .lp files is supplied here. The noun paradigms follow [Case](https://github.com/UniversalDependencies/docs/blob/51cce8ec5ed03495439048926fc01058b71fdc5d/_hy/feat/Case.md) and [Number](https://github.com/UniversalDependencies/docs/blob/51cce8ec5ed03495439048926fc01058b71fdc5d/_hy/feat/Number.md), Universal Dependencies Armenian documentation. For the annotated cells, the source key is the sentence/token pair in the training treebank.

Selected records from Universal Dependencies Armenian-ArmTDP (ArmTDP team, Yerevan State University), `hy_armtdp-ud-train.conllu`, revision [a9715acf](https://github.com/UniversalDependencies/UD_Armenian-ArmTDP/blob/a9715acf24ed8d75aaea31f12fe0465d6e6679dd/hy_armtdp-ud-train.conllu). Adaptation: columns selected and ordered for this input. The adapted records are distributed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

```json
{
  "meta": {
    "language_name": "Modern Eastern Armenian",
    "iso_code": "hye",
    "scope": "Selected attested paradigm cells for an independent test of generation",
    "sources": {
      "grammar": "https://github.com/UniversalDependencies/docs/blob/51cce8ec5ed03495439048926fc01058b71fdc5d/_hy/feat/Case.md",
      "train": "https://github.com/UniversalDependencies/UD_Armenian-ArmTDP/blob/a9715acf24ed8d75aaea31f12fe0465d6e6679dd/hy_armtdp-ud-train.conllu",
      "degree": "https://github.com/UniversalDependencies/docs/blob/51cce8ec5ed03495439048926fc01058b71fdc5d/_hy/feat/Degree.md",
      "verbform": "https://github.com/UniversalDependencies/docs/blob/51cce8ec5ed03495439048926fc01058b71fdc5d/_hy/feat/VerbForm.md"
    }
  },
  "Morphology": {
    "noun_paradigms": [
      {
        "lemma": "դպրոց",
        "number": "Sing",
        "cells": {
          "Nom": "դպրոց",
          "Dat": "դպրոցի",
          "Abl": "դպրոցից",
          "Ins": "դպրոցով",
          "Loc": "դպրոցում"
        },
        "source": "grammar, Nom examples"
      },
      {
        "lemma": "մայր",
        "number": "Sing",
        "cells": {
          "Nom": "մայր",
          "Dat": "մոր",
          "Abl": "մորից",
          "Ins": "մորով"
        },
        "source": "grammar, Nom examples"
      }
    ],
    "attested_cells": [
      [
        "եմ",
        "AUX",
        "Aspect=Imp|Mood=Ind|Number=Sing|Person=3|Polarity=Pos|Tense=Imp|VerbForm=Fin",
        "էր",
        "social-00BP-00020IOU/6"
      ],
      [
        "գործարան",
        "NOUN",
        "Animacy=Nhum|Case=Dat|Definite=Ind|Number=Sing",
        "գործարանի",
        "social-00BP-00020IOU/10"
      ],
      [
        "ղեկավար",
        "NOUN",
        "Animacy=Nhum|Case=Dat|Definite=Ind|Number=Plur",
        "ղեկավարների",
        "social-00BP-00020IOU/14"
      ],
      [
        "արտադրություն",
        "NOUN",
        "Animacy=Nhum|Case=Dat|Definite=Ind|Number=Coll",
        "արտադրության",
        "social-00BP-00020IOU/18"
      ],
      [
        "կազմակերպիչ",
        "NOUN",
        "Animacy=Hum|Case=Dat|Definite=Ind|Number=Plur",
        "կազմակերպիչների",
        "social-00BP-00020IOU/20"
      ],
      [
        "տալ",
        "VERB",
        "Aspect=Imp|Subcat=Tran|VerbForm=Part|Voice=Act",
        "տալիս",
        "social-00BP-00020IOU/28"
      ],
      [
        "եմ",
        "AUX",
        "Aspect=Imp|Mood=Ind|Number=Plur|Person=3|Polarity=Pos|Tense=Imp|VerbForm=Fin",
        "էին",
        "social-00BP-00020IOU/29"
      ],
      [
        "անուն",
        "NOUN",
        "Animacy=Nhum|Case=Nom|Definite=Def|Number=Sing",
        "անունը",
        "social-00BP-00020IOU/33"
      ],
      [
        "ես",
        "PRON",
        "Case=Dat|Number=Sing|Person=1|PronType=Prs",
        "ինձ",
        "social-00BP-00020IOV/5"
      ],
      [
        "տանել",
        "VERB",
        "Aspect=Imp|Subcat=Tran|VerbForm=Part|Voice=Act",
        "տանում",
        "social-00BP-00020IOV/6"
      ],
      [
        "լավ",
        "ADJ",
        "Degree=Pos",
        "լավ",
        "social-00BP-00020IOU/19"
      ],
      [
        "վճռել",
        "VERB",
        "Aspect=Imp|Subcat=Tran|VerbForm=Part|Voice=Act",
        "վճռում",
        "social-00BP-00020IP3/6"
      ],
      [
        "աշխատել",
        "VERB",
        "Aspect=Imp|Subcat=Intr|VerbForm=Part|Voice=Mid",
        "աշխատում",
        "social-00BP-00020IP4/3"
      ],
      [
        "վերհիշել",
        "VERB",
        "Aspect=Imp|Subcat=Tran|VerbForm=Part|Voice=Act",
        "վերհիշում",
        "social-00BP-00030IP6/10"
      ]
    ],
    "attested_cell_columns": [
      "lemma",
      "upos",
      "features",
      "form",
      "train sentence/token"
    ],
    "verb_classes": [
      {
        "id": "el_imperfective_um",
        "members": [
          "աշխատել",
          "վճռել",
          "վերհիշել"
        ],
        "cell": "Aspect=Imp|VerbForm=Part",
        "operation": "replace final ել with ում for the listed lemmas, retaining the attested voice and subcategorization for each member",
        "source": "train: attested_cells; verbform: Part"
      }
    ],
    "adjective_classes": [
      {
        "id": "qualitative_prefix_superlative",
        "members": [
          "խելացի"
        ],
        "cells": {
          "Pos": "խելացի",
          "Sup": "ամենախելացի"
        },
        "scope": "single-word superlative in the cited example; analytic variants have more than one token",
        "source": "degree: Sup"
      }
    ]
  }
}
```
