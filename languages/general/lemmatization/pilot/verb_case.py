"""A development-supported citation convention for uncertain verb predictions."""


def lowercase_verb_evidence(rows):
    lemmas = {row["lemma"] for row in rows
              if row["upos"] == "VERB" and row["form"].istitle()}
    return len(lemmas) if len(lemmas) >= 5 and all(v.islower() for v in lemmas) else 0


def apply_verb_case(result, form, pos, evidence):
    lemma = result["lemma"]
    if not (evidence and pos == "VERB" and form.istitle()
            and result["confidence"] in {"default", "ambiguous"}
            and lemma[:1].isupper() and lemma[1:] == lemma[1:].lower()):
        return result
    return {**result, "lemma": lemma.lower(), "rule": "verb_case",
            "reason": f"base={result['rule']}; {evidence} distinct lowercase development lemmas"}
