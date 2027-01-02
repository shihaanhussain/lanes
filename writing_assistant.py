"""Local English suggestions for text supplied by the caller. No document storage."""
import re
import unicodedata

MAX_CHARS = 36_000
MAX_SUGGESTIONS = 100

_SPELLING = {
    "absense": "absence", "accomodate": "accommodate", "accomodation": "accommodation",
    "acheive": "achieve", "acheivement": "achievement", "adn": "and", "adress": "address",
    "agian": "again", "alot": "a lot", "apparant": "apparent", "arguement": "argument",
    "arguements": "arguments", "basicly": "basically", "becasue": "because", "becuase": "because",
    "begining": "beginning", "beleive": "believe", "beleived": "believed", "breif": "brief",
    "buisness": "business", "buisnesses": "businesses", "comming": "coming", "coudl": "could",
    "definately": "definitely", "definetly": "definitely", "dissapointed": "disappointed",
    "documment": "document", "embarassed": "embarrassed", "embarassing": "embarrassing",
    "enviroment": "environment", "enviromental": "environmental", "equiptment": "equipment",
    "excelent": "excellent", "exmaple": "example", "experiance": "experience", "freind": "friend",
    "goverment": "government", "grammer": "grammar", "happend": "happened", "hte": "the",
    "immediatly": "immediately", "independant": "independent", "knowlege": "knowledge",
    "langauge": "language", "maintainance": "maintenance", "managment": "management",
    "mesage": "message", "mispelled": "misspelled", "neccesary": "necessary",
    "neccessary": "necessary", "necesary": "necessary", "occured": "occurred",
    "occurence": "occurrence", "oportunity": "opportunity", "persistant": "persistent",
    "plese": "please", "possable": "possible", "prefered": "preferred", "priviledge": "privilege",
    "proccess": "process", "profesional": "professional", "realy": "really",
    "reccomend": "recommend", "recieve": "receive", "recieved": "received",
    "recieveing": "receiving", "recieving": "receiving", "recomend": "recommend",
    "refered": "referred", "relevent": "relevant", "remeber": "remember",
    "responsability": "responsibility", "resposible": "responsible", "seperate": "separate",
    "seperately": "separately", "shoudl": "should", "sincerly": "sincerely", "speach": "speech",
    "succesful": "successful", "successfull": "successful", "sucess": "success",
    "sucessful": "successful", "sucessfully": "successfully", "supose": "suppose", "taht": "that",
    "teh": "the", "thier": "their", "thsi": "this", "tommorow": "tomorrow",
    "tommorrow": "tomorrow", "tomorow": "tomorrow", "tounge": "tongue", "truely": "truly",
    "unfortunatly": "unfortunately", "untill": "until", "usefull": "useful", "vaccuum": "vacuum",
    "wierd": "weird", "wiht": "with", "woudl": "would", "writen": "written", "writter": "writer",
    "writting": "writing", "yesturday": "yesterday",
}
# Only adjacent pairs. Do not guess whether "its", "were", "well" or "ill"
# was intended as a contraction. Leave conditional "were" alone.
_AGREEMENT = {
    "i": {"is": "am", "are": "am", "has": "have", "does": "do", "doesn't": "don't",
          "isn't": "am not", "aren't": "am not", "hasn't": "haven't"},
    **dict.fromkeys(("he", "she", "it"), {
        "are": "is", "am": "is", "have": "has", "don't": "doesn't",
        "aren't": "isn't", "haven't": "hasn't",
    }),
    **dict.fromkeys(("we", "they", "you"), {
        "is": "are", "am": "are", "was": "were", "has": "have", "does": "do", "doesn't": "don't",
        "isn't": "aren't", "wasn't": "weren't", "hasn't": "haven't",
    }),
    **dict.fromkeys(("did", "didn't"), {
        "went": "go", "ate": "eat", "came": "come", "wrote": "write",
        "took": "take", "made": "make", "bought": "buy", "knew": "know",
        "gave": "give", "began": "begin", "chose": "choose", "drove": "drive",
        "rode": "ride", "ran": "run", "became": "become", "drank": "drink",
        "threw": "throw", "grew": "grow", "flew": "fly", "did": "do",
    }),
}
# Require an overt auxiliary and a pronoun. In particular, "saw" can
# itself be a base verb or a noun, e.g. "Did you saw the board?"
_PARTICIPLES = {
    "went": "gone", "ate": "eaten", "came": "come", "wrote": "written",
    "took": "taken", "knew": "known", "gave": "given", "began": "begun",
    "chose": "chosen", "drove": "driven", "rode": "ridden", "ran": "run",
    "became": "become", "did": "done", "drank": "drunk", "threw": "thrown",
    "grew": "grown", "flew": "flown",
}
_PERFECT = re.compile(
    r"(?<![\w'’\-])(?i:(?:i|we|they|you)['’]ve|(?:i|we|they|you|he|she|it)[ \t]+"
    r"(?:(?:should|would|could|might|must|may)[ \t]+)?(?:have|has|had)(?:n['’]t)?)"
    r"(?:[ \t]+(?i:not|never|already|just|recently))?[ \t]+([a-z]+)(?![\w'’\-])"
)
# Require a sentence-opening subject and auxiliary (or their question
# inversion). A relative clause can end after "did" in otherwise valid
# prose, as in "The work they did went well".
_SUBJECT = r"(?:i|you|he|she|it|we|they)"
_AUX = (r"(?:(?:do|does|did|could|should|would|must|might)(?:n['’]t)?|"
        r"can|cannot|can['’]t|will|won['’]t|may|shall|shan['’]t)")
_BASE_VERB = re.compile(
    rf"(?:^|[.!?])[ \t]*(?i:(?:{_SUBJECT}[ \t]+{_AUX}|"
    rf"(?:(?:what|where|when|why|how)[ \t]+)?{_AUX}[ \t]+{_SUBJECT})"
    r"(?:[ \t]+(?:not|never|already|just|ever))?)[ \t]+([a-z]+)(?![\w'’\-])"
)
# Avoid ambiguous forms such as "saw" (a base verb), "works" and
# "runs" (plural nouns). Never strip suffixes from arbitrary words.
_BASE_FORMS = {
    **_AGREEMENT["did"], "goes": "go", "has": "have", "does": "do",
    "knows": "know", "likes": "like", "wants": "want", "speaks": "speak",
    "says": "say", "thinks": "think", "understands": "understand",
}
# Limit noun subjects to a definite article and familiar count nouns. Leave
# collective nouns, coordinated subjects and embedded clauses alone.
_COUNT_NOUNS = ("answer", "document", "file", "item", "message", "option", "report", "request", "result", "task")
_COUNT_SUBJECT = re.compile(
    rf"(?:^|(?<=[.!?]))[ \t]*(?i:(the[ \t]+(?:{'|'.join(_COUNT_NOUNS)})(s)?|this|that|these|those))"
    # Require a separator. Dashes and masked inline markup can continue a word.
    r"[ \t]+((?:do|does|have|has|is|are|was)(?:n['’]t)?|am)(?=$|[ \t.,!?;:])"
)
_ABBREVIATION_END = re.compile(
    r"\b(?:[a-z]|mr|mrs|ms|dr|prof|sr|jr|st|inc|ltd|corp|co|llc|dept|assoc|bros|"
    r"govt|etc|vs|nos?|fig|approx|e\.g|i\.e)\.$",
    re.I,
)
# A lowercase word before a period may be an unlisted abbreviation. Use
# familiar sentence endings for the new rule, including across line wraps.
_PERIOD_END_WORDS = set(("agreed arrived back changed clear complete done enough finished "
                         "here home late left match missing new now ready right soon thanks "
                         "there time today tomorrow well yesterday").split())
_DEMONSTRATIVES = {"this", "that", "these", "those"}
_BE_FORMS = {"am", "is", "are", "was", "isn't", "aren't", "wasn't"}
# Check a small list of sounds, not the first letter. Leave dialect-sensitive
# words, acronyms, names and hyphenated compounds for the author.
_ARTICLE = re.compile(r"(?<![\w'’\-])([Aa]n?)(?=[ \t]+([a-z]+)(?![\w'’\-]))")
_VOWEL_SOUND = set(("hour honest honour honor apple error example idea issue answer appointment "
                    "invitation opportunity important unexpected urgent interesting old early easy "
                    "excellent exception email umbrella update account").split())
_CONSONANT_SOUND = set("university useful unique usual user unit union uniform unicorn one".split())
_REPEAT = set("the a an to of in for on at from with by and or is are was were we she he they you i it".split())
_START = set(("i we you he she it they this that these those here there hello hi please thank thanks "
              "the a an what where when why how who my our your can could would do does did "
              "is are today yesterday tomorrow let sorry").split())
_WORD = re.compile(r"(?<![\w'’\-])[A-Za-z]+(?:['’][A-Za-z]+)*(?![\w'’\-])")
# Skip code-like lines entirely. In ordinary prose hide individual links,
# addresses, paths, identifiers, numbers and inline code without shifting offsets.
_CODE = re.compile(
    r"^\s*(?:>>>|[$#] |//|(?:def|class|import|from \w+ import|const|var|function|return|"
    r"SELECT|INSERT|UPDATE|DELETE)\s+)|[{}=]|::|->|\b\w+\("
)
_QUOTED = re.compile(
    r"\x60[^\x60]*(?:\x60|$)|"               # Inline code
    # A standalone quoted number ends normally. Inside quoted prose,
    # treat a measurement before a screen noun as inches, not a closer.
    r'(?<!\d)"\d+"|(?<!\d)"(?:[^"\\]|\\.|'
    r'(?<=\d)"(?=[ \t]+(?:screen|monitor|display|panel|tablet|laptop|TV)s?\b))*"?|“[^”]*(?:”|$)|'
    r"«[^»]*(?:»|$)|"
    r"(?<!\w)(?!'[0-9]{2}[sS]?(?![\w'’]))['‘](?:[^'’]|['’](?=\w))*(?:['’](?!\w)|$)"
)
_PROTECTED = re.compile(r"(?<!\S)\S*(?:[@_#/\\$]|\d|\w\.\w|://)\S*")
_NUMBER_EXCLAMATION = re.compile(r"[0-9]+(?:[.\u2013-][0-9]+)?!")
_FILLER = re.compile(r"(^[ \t]*|,[ \t]*)(um+|uh+|erm+)(,?)([ \t]+|$)", re.IGNORECASE)
_MODAL = re.compile(
    r"(?<![\w'’\-])(?:[Ss]hould|[Ww]ould|[Cc]ould|[Mm]ight|[Mm]ust)[ \t]+(of)"
    r"(?=[ \t]+(?:called|gone|been|done|said|seen|known|taken|left|made|started|"
    r"arrived|asked|sent|written|told|helped|tried|waited|bought|come)(?![\w'’\-]))"
)
# Restrict this to common correspondence. "Look forward to see the road"
# can describe a literal direction and "work" can be a noun.
_FORWARD = re.compile(
    r"(?:^|[.!?])[ \t]*(?i:(?:i|we|you|they)[ \t]+look|(?:he|she|it)[ \t]+looks|"
    r"(?:(?:i(?:[ \t]+am|['’]m)|(?:we|you|they)(?:[ \t]+are|['’]re)|"
    r"(?:he|she|it)(?:[ \t]+is|['’]s))[ \t]+)?looking)"
    r"[ \t]+(?i:forward[ \t]+to)[ \t]+"
    r"(hear(?=[ \t]+(?i:from[ \t]+(?:you|them))(?![\w'’\-]))|"
    r"(?:meet|see)(?=[ \t]+(?i:you|them)(?![\w'’\-])))"
)
_PRECEDING = re.compile(
    r"\b(?:and|or|nor|plus|(?:did|do|does|can|could|shall|should|will|would|may|might|must|need|dare|wo|sha)(?:n['’]t)?)$",
    re.I,
)
_BREAKS = "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029"
_LAYOUT_SPACE = " \t" + _BREAKS


def _before_layout_space(source, start):
    while start and source[start-1] in _LAYOUT_SPACE:
        start -= 1
    return start


def _clear_sentence_end(source, end):
    mark = source[end-1]
    if mark not in ".!?":
        return False
    word_end = end - 1
    word_start = word_end
    while word_start and source[word_start-1].isascii() and source[word_start-1].isalpha():
        word_start -= 1
    word = source[word_start:word_end]
    if len(word) < 2 or (word_start and source[word_start-1] not in _LAYOUT_SPACE):
        return False
    if mark == "." and word.lower() not in _PERIOD_END_WORDS:
        return False
    if word.islower() or (mark == "?" and word == "OK"):
        return True
    # A capitalized final word may be part of a name, like Yahoo!.
    # Allow standalone endings like Done.
    lead = _before_layout_space(source, word_start)
    return word.istitle() and (not lead or not (source[lead-1].isalnum() or source[lead-1] in "_\0"))


def mask_protected(text, *, numeric_exclamations=None):
    """Replace protected characters with NULs while retaining offsets and line breaks."""
    if not isinstance(text, str) or len(text) > MAX_CHARS or len(text.encode("utf-16-le")) > 2 * MAX_CHARS:
        raise ValueError(f"Enter up to {MAX_CHARS:,} characters.")
    masked = []
    fence = None
    for raw in text.splitlines(keepends=True):
        line = raw.rstrip(_BREAKS)
        marker = re.match(r"\s*(\x60{3,}|~{3,})", line)
        if marker:
            if not fence:
                fence = marker[1]
            elif marker[1].startswith(fence) and not line[marker.end():].strip():
                fence = None
        if marker or fence:
            masked.append("\0" * len(line))
        else:
            masked.append(line)
        masked.append(raw[len(line):])
    # A quotation can cross line breaks or contain something that looks
    # like an identifier. Hide it before considering individual tokens.
    visible = _QUOTED.sub(lambda m: "".join(c if c in _BREAKS else "\0" for c in m[0]),
                          "".join(masked))
    masked = []
    offset = 0

    def hide_token(match):
        # Record only standalone numeric endings that survived quote and code masking.
        if numeric_exclamations is not None and _NUMBER_EXCLAMATION.fullmatch(match[0]):
            numeric_exclamations.add(offset + match.end())
        return "\0" * len(match[0])

    for raw in visible.splitlines(keepends=True):
        line = raw.rstrip(_BREAKS)
        line = re.sub(r"\[[^\[\]\r\n]*\]\([^()\r\n]*\)", lambda m: "\0" * len(m[0]), line)
        # Bound the tag search once, even for thousands of unfinished tags.
        if _CODE.search(line) or "](" in line or re.search(r"</?[a-zA-Z]", line[:max(0, line.rfind(">"))]):
            masked.append("\0" * len(line))
        else:
            # A combining mark is not a Python word character. Mask its whole
            # token so even an apparent English prefix cannot be changed.
            if not line.isascii():
                line = re.sub(r"\S+", lambda m: "\0" * len(m[0]) if any(
                    unicodedata.category(c).startswith("M") for c in m[0]) else m[0], line)
            masked.append(_PROTECTED.sub(hide_token, line))
        masked.append(raw[len(line):])
        offset += len(raw)
    return "".join(masked)


def review(text, spoken=False):
    """Return non-overlapping suggestions with end-exclusive Python string offsets."""
    results = []
    offset = 0
    numeric_exclamations = set()
    source = mask_protected(text, numeric_exclamations=numeric_exclamations)
    for raw in source.splitlines(keepends=True):
        if len(results) >= MAX_SUGGESTIONS:
            break
        visible = raw.rstrip(_BREAKS)
        base = offset
        offset += len(raw)
        if not visible.strip():
            continue
        edits = []

        def suggest(start, end, replacement, reason, category):
            edits.append(dict(start=base+start, end=base+end, original=text[base+start:base+end],
                              replacement=replacement, reason=reason, category=category))

        # Restrict fillers to the start of a line or a clearly delimited aside.
        opening = 0
        if spoken:
            for filler in _FILLER.finditer(visible):
                if filler[2].isupper():
                    continue
                if filler[1].startswith(","):
                    if not filler[3] or not filler[4]:
                        continue
                    start, end = filler.start(), filler.end(3)
                else:
                    start, end = filler.start(2), filler.end()
                    opening = end
                suggest(start, end, "", "Consider removing this spoken hesitation.", "speech")

        # Only suggest the perfect auxiliary before a known participle.
        # "Should of course" and "could of necessity" are valid.
        for match in _MODAL.finditer(visible):
            suggest(*match.span(1), "have", "Use have after a modal verb before a past participle.", "grammar")

        for match in _PERFECT.finditer(visible):
            # In "The car I had ran well", ran belongs to the car.
            if re.search(r"\w[ \t]+$", visible[max(0,match.start()-64):match.start()]):
                continue
            if match[1] in _PARTICIPLES:
                suggest(*match.span(1), _PARTICIPLES[match[1]],
                        "Use the past participle after have, has or had.", "grammar")
        for match in _BASE_VERB.finditer(visible[opening:]):
            if match[1] in _BASE_FORMS:
                suggest(opening + match.start(1), opening + match.end(1), _BASE_FORMS[match[1]],
                        "Use the base verb after do, does, did or a modal verb.", "grammar")
        for match in _COUNT_SUBJECT.finditer(visible[opening:]):
            subject, plural_suffix, verb = match.groups()
            if not subject.isascii() or not subject[1:].islower():
                continue
            start = base if opening and not match.start() else base + opening + match.start(1)
            boundary = _before_layout_space(source, start)
            # Away from the draft opening, even capitalized "That" can be relative.
            if boundary and (subject == "That" or not subject[0].isupper()
                             or start == boundary or not _clear_sentence_end(source, boundary)):
                continue
            subject = subject.lower()
            key = verb.replace("’", "'")
            if subject in _DEMONSTRATIVES and key not in _BE_FORMS:
                continue  # In "These does need space", does is a noun.
            plural = plural_suffix is not None or subject in {"these", "those"}
            correction = _AGREEMENT["they" if plural else "she"].get(key)
            if key == "do" and not plural:
                correction = "does"
            if correction:
                if "’" in verb:
                    correction = correction.replace("'", "’")
                suggest(opening + match.start(3), opening + match.end(3), correction,
                        "Use a verb form that agrees with the subject.", "grammar")
        for match in _FORWARD.finditer(visible[opening:]):
            suggest(opening + match.start(1), opening + match.end(1), match[1] + "ing",
                    "Use the -ing form after look forward to. Here, to is a preposition.", "grammar")
        for match in _ARTICLE.finditer(visible):
            if match[1].lower() == "a" and match[2] in _VOWEL_SOUND:
                article = "an"
            elif match[1].lower() == "an" and match[2] in _CONSONANT_SOUND:
                article = "a"
            else:
                continue
            at = match.start()
            while at > opening and visible[at-1] in " \t":
                at -= 1
            initial = at == opening or visible[at-1] in ".!?"
            if match[1][0].isupper() and not initial:
                continue
            suggest(*match.span(1), article.capitalize() if initial else article,
                    "Use an before a vowel sound and a before a consonant sound.", "grammar")

        previous = None
        for token in _WORD.finditer(visible):
            start, end = token.span()
            word = token[0]
            key = word.lower().replace("’", "'")
            gap = visible[previous.end():start] if previous else ""
            if previous and gap and not gap.strip(" \t") and previous.start() >= opening:
                prev = previous[0].lower().replace("’", "'")
                if key == prev and key in _REPEAT:
                    prefix = visible[max(0,previous.start()-64):previous.start()]
                    if ((key == "is" and re.search(r"\bwhat\b[^.!?]*$", prefix, re.I)) or
                            (key == "in" and re.search(r"\b(?:turn|turned|hand|handed|check|checked|log|logged|sign|signed)\b[^.!?]*$", prefix, re.I))):
                        previous = token
                        continue
                    suggest(previous.end(), end, "", "This word appears twice in a row.", "repetition")
                    previous = token
                    continue
                correction = _AGREEMENT.get(prev, {}).get(key)
                if prev in {"she", "he", "it"} and key == "do" and not visible[opening:previous.start()].strip():
                    correction = "does"
                if correction:
                    at = previous.start()
                    while at > opening and visible[at-1] in " \t":
                        at -= 1
                    if at < previous.start() and _PRECEDING.search(visible, max(opening, at-16), at):
                        correction = None
                # "What I sent you was correct" and "The work they did went
                # well" have valid verb forms despite the adjacent words.
                # A mandative clause can legitimately use the base form.
                if (prev in {"he", "she", "it"} and key == "have"
                        and re.search(r"\b(?:that|require[ds]?|(?:ask|demand|insist|recommend|request|suggest)(?:s|ed)?)"
                                      r"[ \t]+$", visible[max(0,previous.start()-64):previous.start()], re.I)):
                    correction = None
                if correction and prev in {"you", "it", "did"}:
                    prefix = visible[opening:previous.start()].rstrip()
                    if prefix and prefix[-1] not in ".,;:!?":
                        correction = None
                if correction and word.islower() and (not previous[0].isupper() or previous[0] == "I"):
                    if "’" in word:
                        correction = correction.replace("'", "’")
                    suggest(start, end, correction, "Check the verb form after the preceding word.", "grammar")
                    previous = token
                    continue
            previous = token
            pos = start
            while pos > opening and visible[pos-1] in " \t":
                pos -= 1
            initial = pos == opening or (pos < start and visible[pos-1] in ".!?" and not
                                         re.search(r"\b(?:mr|mrs|ms|dr|prof)\.$", visible[max(0,pos-6):pos], re.I))
            # Mid-sentence capitals may be names. Grammer is also a surname.
            if key in _SPELLING and (word.islower() or (initial and word.istitle() and key != "grammer")):
                replacement = _SPELLING[key]
                if word.istitle() or initial:
                    replacement = replacement.capitalize()
                suggest(start, end, replacement, "Check this common spelling.", "spelling")
            elif word.islower():
                capitalize = key in {"i", "i'm", "i've", "i'll", "i'd"} or (initial and key in _START)
                if key == "that":
                    boundary = _before_layout_space(source, base + pos if pos != opening else base)
                    period = (boundary >= 2 and source[boundary-1] == "." and source[boundary-2].isalpha()
                              and not _ABBREVIATION_END.search(source, max(0, boundary-12), boundary))
                    # Keep emphatic sentence openings independent of the stricter agreement rule.
                    emphatic = source.endswith(("?", "!!", "?!"), 0, boundary)
                    capitalize = boundary in numeric_exclamations or (
                        initial and (not boundary or period or emphatic or _clear_sentence_end(source, boundary)))
                if capitalize:
                    suggest(start, end, word.capitalize(), "Capitalize the pronoun I or the sentence opening.", "capitalization")

        for match in re.finditer(r"(?<=[A-Za-z])[ \t]+(?=[,!?;.]($|[ \t]))", visible):
            suggest(*match.span(), "", "Remove the space before punctuation.", "punctuation")
        for match in re.finditer(r"(?<=[A-Za-z])[,;!?](?=[A-Za-z])", visible):
            suggest(*match.span(), match[0]+" ", "Add a space after punctuation.", "punctuation")

        for edit in sorted(edits, key=lambda item: item["start"]):
            if len(results) >= MAX_SUGGESTIONS:
                break
            if not results or edit["start"] >= results[-1]["end"]:
                results.append(edit)
    return results
