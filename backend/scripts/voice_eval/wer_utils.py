"""Text normalisation + corpus-level WER with a bootstrap confidence
interval. Shared by every part of the voice evaluation so every number in
the report used the exact same rules.

Normalisation (documented here so summary.md can state it verbatim):
1. lowercase
2. strip all punctuation (keep only letters/digits/spaces)
3. expand standalone integers to English words ("42" -> "forty two"), so a
   digit-vs-spelled-out mismatch between the LibriSpeech reference and a
   Deepgram `smart_format` hypothesis never counts as an error
4. drop filler words ("um", "uh", "uhh", "umm", "erm", "mm", "hmm") from
   both reference and hypothesis
5. collapse whitespace

Corpus-level WER = (substitutions + deletions + insertions) over the whole
set / total reference words over the whole set — NOT the mean of each
utterance's own WER (that would weight short and long utterances equally,
which is not how WER is defined).
"""

import re

import jiwer
import numpy as np

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
         "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_FILLERS = {"um", "uh", "uhh", "umm", "erm", "mm", "hmm", "mhm"}


def _int_to_words(n):
    if n < 0 or n > 999999:
        return str(n)  # out of the range worth spelling out; leave as digits on both sides
    if n < 20:
        return _ONES[n]
    if n < 100:
        return (_TENS[n // 10] + ("" if n % 10 == 0 else " " + _ONES[n % 10])).strip()
    if n < 1000:
        rest = _int_to_words(n % 100)
        return _ONES[n // 100] + " hundred" + ("" if n % 100 == 0 else " " + rest)
    if n < 1000000:
        rest = _int_to_words(n % 1000)
        return _int_to_words(n // 1000) + " thousand" + ("" if n % 1000 == 0 else " " + rest)
    return str(n)


def _expand_numbers(text):
    return re.sub(r"\d+", lambda m: _int_to_words(int(m.group())), text)


def normalise(text):
    text = (text or "").lower()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = _expand_numbers(text)
    words = [w for w in text.split() if w not in _FILLERS]
    return " ".join(words)


def corpus_wer(references, hypotheses):
    """references/hypotheses: parallel lists of raw strings (normalised
    here). Returns a dict with corpus-level wer, substitutions, deletions,
    insertions, hits, word counts, utterance count — or None if there are
    no reference words at all (can't divide)."""
    norm_refs = [normalise(r) for r in references]
    norm_hyps = [normalise(h) for h in hypotheses]
    # jiwer chokes on an empty string on either side; treat as zero words.
    norm_refs_safe = [r if r else " " for r in norm_refs]
    norm_hyps_safe = [h if h else " " for h in norm_hyps]
    output = jiwer.process_words(norm_refs_safe, norm_hyps_safe)
    ref_words = sum(len(r.split()) for r in norm_refs)
    if ref_words == 0:
        return None
    errors = output.substitutions + output.deletions + output.insertions
    return {
        "utterances": len(references),
        "ref_words": ref_words,
        "hits": output.hits,
        "substitutions": output.substitutions,
        "deletions": output.deletions,
        "insertions": output.insertions,
        "wer": errors / ref_words,
        "word_accuracy": 1 - errors / ref_words,
    }


def bootstrap_ci(references, hypotheses, n_resamples=1000, seed=42, alpha=0.05):
    """95% (default) bootstrap CI for corpus WER, resampling whole
    utterances with replacement — the standard way to get a CI for a
    corpus-level (not per-utterance-averaged) metric."""
    rng = np.random.default_rng(seed)
    n = len(references)
    if n == 0:
        return None
    refs = np.array(references, dtype=object)
    hyps = np.array(hypotheses, dtype=object)
    wers = []
    for _ in range(n_resamples):
        idx = rng.integers(0, n, size=n)
        result = corpus_wer(list(refs[idx]), list(hyps[idx]))
        if result is not None:
            wers.append(result["wer"])
    if not wers:
        return None
    wers = np.sort(np.array(wers))
    lo = np.quantile(wers, alpha / 2)
    hi = np.quantile(wers, 1 - alpha / 2)
    return {"low": float(lo), "high": float(hi), "n_resamples": len(wers)}
