"""Optional English phrasing and regional alternatives. Never infer a region."""
import re

from writing_assistant import MAX_SUGGESTIONS, mask_protected

_REGIONS = {"us": "US", "gb": "British", "ca": "Canadian", "au": "Australian",
            "nz": "New Zealand", "in": "Indian"}
# Keep sense-dependent words out of unconditional families. Avoid proper names
# and treating -ize/-ise as a regional rule.
_US = {}
for stem, endings in (
    ("col", ("", "s", "ed", "ing", "ful", "less")),
    ("fav", ("", "s", "ed", "ing", "ite", "ites", "able")),
    ("neighb", ("", "s", "ing", "hood", "hoods")),
    ("behavi", ("", "s", "al")),
    ("flav", ("", "s", "ed", "ing")),
    ("od", ("", "s", "less")),
    ("hum", ("", "s", "less")),
    ("hon", ("", "s", "ed", "ing", "able")),
    ("lab", ("", "s", "ed", "ing", "er", "ers")),
    ("harb", ("", "s", "ed", "ing")),
    ("rum", ("", "s", "ed")),
    ("discol", ("", "s", "ed", "ing")),
):
    for suffix in endings:
        _US[stem+"our"+suffix] = stem+"or"+suffix
_US.update({"defence": "defense", "defences": "defenses", "defenceless": "defenseless",
            "offence": "offense", "offences": "offenses"})
_OTHER = {us: other for other, us in _US.items()}

_POLISH = {
    "due to the fact that": "because",
    "in the event that": "if",
    "for the purpose of": "for",
    "on a daily basis": "daily",
    "on a weekly basis": "weekly",
}
_SHORTEN = {
    **_POLISH,
    "at this point in time": "now",
    "at the present time": "now",
    "in the near future": "soon",
    "in spite of the fact that": "although",
}
# Only unambiguous expansions. Avoid 'd, 's, and changing negative questions
# ("Don't you ...?") into a different word order.
_FORMAL = {
    "i'm": "I am", "we're": "we are", "they're": "they are", "you're": "you are",
    "i'll": "I will", "we'll": "we will", "you'll": "you will", "they'll": "they will",
    "he'll": "he will", "she'll": "she will", "it'll": "it will",
    "i've": "I have", "we've": "we have", "you've": "you have", "they've": "they have",
    "haven't": "have not", "hasn't": "has not", "hadn't": "had not",
    "wasn't": "was not", "weren't": "were not", "mustn't": "must not",
    "don't": "do not", "doesn't": "does not", "didn't": "did not", "can't": "cannot",
    "won't": "will not", "wouldn't": "would not", "couldn't": "could not",
    "shouldn't": "should not", "isn't": "is not", "aren't": "are not",
}
_CASUAL = {full.lower(): short for short, full in _FORMAL.items()}
_FORMAL_PHRASES = {
    "please let me know": "please inform me",
    "get in touch with": "contact",
    "if you need help": "if you require assistance",
}
_CASUAL_PHRASES = {
    "please inform me": "let me know",
    "at your earliest convenience": "when you can",
    "if you require assistance": "if you need help",
    "do not hesitate to": "feel free to",
}
_ACTIONS = {"polish": _POLISH, "shorten": _SHORTEN, "formal": {**_FORMAL_PHRASES, **_FORMAL},
            "casual": {**_CASUAL_PHRASES, **_CASUAL}, "check": {}}
_REASONS = {
    "polish": "Consider a plainer phrase.",
    "shorten": "Consider a shorter phrase.",
    "formal": "Consider expanding this contraction for a formal tone.",
    "casual": "Consider a contraction for a conversational tone.",
}


def _pattern(words):
    # Prefer "we won't" over "we'll not". Let the regex resume at "will not".
    alternatives = "|".join(
        re.escape(word) + (r"(?! +not\b)" if word.endswith((" will", " are", " have")) else "")
        for word in words
    ).replace("'", "['’]")
    return re.compile(r"(?<![\w'’\-])(?:" + alternatives + r")(?![\w'’\-])", re.I)


_PATTERNS = {action: _pattern(words) for action, words in _ACTIONS.items() if words}
_SPELLINGS = _pattern({**_US, **_OTHER})
# Look for narrow noun contexts in masked text. Canadian English distinguishes
# cheque from check and licence from license and uses tire and curb.
_CONTEXT = _pattern(("check", "cheque", "license", "licence", "tire", "tyre", "tires", "tyres", "curb", "kerb"))
_PAYMENT = re.compile(
    r"(?<![\w'’\-])(?:(?:cash|cashed|deposit|deposited|endorse|endorsed) +"
    r"(?:a|the|my|your|our|this|that)|(?:pay|paid|paying) +by) +$", re.I)
_DOCUMENT = re.compile(r"(?<![\w'’\-])(?:driver['’]s|driving|fishing|hunting|software) +$", re.I)
_WHEEL = re.compile(r"(?<![\w'’\-])(?:spare|flat|punctured|(?:my|your|our|their|these|those) +(?:winter|summer)) +$", re.I)
_PARKING = re.compile(r"(?<![\w'’\-])(?:park|parked|parking)[ \t]+(?:at|by|beside|along)[ \t]+the[ \t]+$", re.I)
# Require the parking phrase to end here or lead into another clear action.
# A following noun can change the sense, even after an ellipsis.
_PARKING_END = re.compile(
    r"(?:\s*(?:\.(?!\s*\.)|[!?;]|\Z)|[ \t]+(?:and|but|then)[ \t]+"
    r"(?:continued|discussed|waited|walked)(?![\w'’\-]))", re.I,
)
_OBJECT = re.compile(r" +(?:me|us|you|him|her|them|everyone|anyone|people|out)\b", re.I)
_PRESSURE = re.compile(r" +pressure(?![\w'’\-])", re.I)


def _noun(visible, start, end, word, region):
    prefix = visible[max(0,start-64):start]
    if word in ("check","cheque") and _PAYMENT.search(prefix):
        return ("check" if region == "us" else "cheque"), "a payment"
    if word in ("license","licence") and _DOCUMENT.search(prefix):
        return ("license" if region == "us" else "licence"), "a permit or agreement"
    if word in ("curb", "kerb") and _PARKING.search(prefix) and _PARKING_END.match(visible, end):
        return ("curb" if region in ("us", "ca") else "kerb"), "the edge of a road"
    # "Summer tires me out" uses a verb, even with a possessive before summer.
    if word in ("tire","tires") and _OBJECT.match(visible, end):
        return word, ""
    if word in ("tire","tyre","tires","tyres") and (
            _WHEEL.search(prefix) or (not word.endswith("s") and _PRESSURE.match(visible,end))):
        base = "tire" if region in ("us","ca") else "tyre"
        return base + ("s" if word.endswith("s") else ""), "a vehicle part"
    return word, ""


_SUBJECT = re.compile(r"(?<![\w'’\-])(I|we|they|you|he|she|it|this|that) +$", re.I)
_FOLLOWING = re.compile(r" +(?!(?:and|or|but|than|now|then|too|either|if|unless|when|as|though)\b)[a-z]")
# "Have" also expresses possession and obligation. Only contract it with a
# narrow set of likely participles. Skip ambiguous modifiers like "left".
_PERFECT = re.compile(
    r" +(?:(?:already|just|never|recently) +)?"
    r"(?:been|done|sent|received|written|seen|completed|finished|reviewed|started|"
    r"confirmed|asked|decided|arrived|noticed|shared|attached|updated|made)(?![\w'’\-])"
)


_INVERTED = re.compile(r"\b(?:do|does|did|will|shall|would|should|can|could|may|might|must|ca|wo|sha)(?:n['’]t)?[ \t]+$", re.I)
_INVITATION = re.compile(r"(?:^|[.!?])[ \t]*(?:please[ \t]+)?$", re.I | re.M)
_HELP_END = re.compile(r"(?:$|[.,!?;:\r\n]| +(?:with|to|or|and|on|from|please)\b)", re.I)


def _agrees(visible, start, short):
    subject = _SUBJECT.search(visible, max(0, start-16), start)
    if not subject:
        return False  # Includes inverted negative questions.
    person = subject[1].lower()
    singular = person in {"he", "she", "it", "this", "that"}
    if short in {"doesn't", "isn't", "hasn't"}:
        return singular
    if short in {"don't", "haven't"}:
        return not singular
    if short in {"aren't", "weren't"}:
        return not singular and person != "i"
    if short == "wasn't":
        return singular or person == "i"
    return True


def review(text, action="polish", region="keep"):
    """Return optional, ordered edits with end-exclusive Python string offsets."""
    if not isinstance(action, str) or action not in _ACTIONS:
        raise ValueError("Choose a supported writing action.")
    if not isinstance(region, str) or (region != "keep" and region not in _REGIONS):
        raise ValueError("Choose a supported English region.")

    visible = mask_protected(text)
    edits = []

    def collect(pattern, words, category, default_reason):
        for match in pattern.finditer(visible):
            reason = default_reason
            start, end = match.span()
            original = text[start:end]
            plain = original.replace("’", "'")
            key = plain.lower()
            if key not in words or not plain.isascii():
                continue
            if category == "regional":
                if not original.islower():
                    continue
            elif not original.islower() and original != original.capitalize():
                continue
            if category == "style" and action in {"formal", "casual"}:
                if key in (_FORMAL_PHRASES if action == "formal" else _CASUAL_PHRASES):
                    # Avoid changing declarations ("I do not hesitate to ...")
                    # or noun modifiers ("if you need help desk staff").
                    if key == "do not hesitate to" and not _INVITATION.search(visible, 0, start):
                        continue
                    if key in {"if you need help", "if you require assistance"} and not _HELP_END.match(visible, end):
                        continue
                    reason = ("Consider a more formal phrase." if action == "formal"
                              else "Consider a conversational phrase.")
                elif action == "formal" and key.endswith("n't"):
                    if not _agrees(visible, start, key):
                        continue
                elif action == "casual":
                    if words[key].endswith("n't") and not _agrees(visible, start, words[key]):
                        continue
                    if key.endswith(" have") and (_INVERTED.search(visible, max(0, start-64), start)
                                                  or not _PERFECT.match(visible, end)):
                        continue
                    # Avoid stranded auxiliaries, e.g. "Here we are."
                    if not _FOLLOWING.match(visible, end):
                        continue
            replacement = words[key]
            if original[0].isupper():
                replacement = replacement[0].upper() + replacement[1:]
            edits.append(dict(start=start, end=end, original=original,
                              replacement=replacement, category=category, reason=reason))

    if action != "check":
        collect(_PATTERNS[action], _ACTIONS[action], "style", _REASONS[action])
    if region != "keep":
        collect(_SPELLINGS, _US if region == "us" else _OTHER, "regional",
                f"Optional spelling for consistency with {_REGIONS[region]} English.")
        for match in _CONTEXT.finditer(visible):
            start, end = match.span()
            word = match[0]
            if not word.isascii() or not word.islower():
                continue
            replacement, meaning = _noun(visible, start, end, word, region)
            if replacement != word:
                # Preserve capitalization when the regional word opens a sentence.
                cursor = start
                while cursor and visible[cursor-1] in " \t":
                    cursor -= 1
                if not cursor or visible[cursor-1] in ".!?\r\n":
                    replacement = replacement.capitalize()
                edits.append(dict(start=start, end=end, original=word, replacement=replacement,
                                  category="regional", reason=f"For {meaning}, consider this spelling in {_REGIONS[region]} English."))
    results = []
    for edit in sorted(edits, key=lambda item: item["start"]):
        if not results or edit["start"] >= results[-1]["end"]:
            results.append(edit)
            if len(results) == MAX_SUGGESTIONS:
                break
    return results
