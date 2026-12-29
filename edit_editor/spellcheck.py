import re

try:
    from spellchecker import SpellChecker as _SpellChecker
except Exception:
    _SpellChecker=None

WORD_RE=re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*", re.UNICODE)
SUPPORTED_LANGUAGES=["en", "es", "fr", "de", "it", "pt", "nl", "ru"]


class SpellService:
    def __init__(self, language="en", custom_words=None):
        self.language=language or "en"
        self.custom_words=set()
        self.cache={}
        self.spell=None
        self.error=None
        for word in custom_words or []:
            self.add_word(word, persist=False)
        if _SpellChecker is None:
            self.error="pyspellchecker is not installed"
            return
        try:
            self.spell=_SpellChecker(language=self.language)
        except Exception:
            try:
                self.language="en"
                self.spell=_SpellChecker(language="en")
            except Exception as exc:
                self.error=str(exc)
                self.spell=None

    def available(self):
        return self.spell is not None

    def add_word(self, word, persist=True):
        cleaned=word.strip().lower()
        if not cleaned:
            return
        self.custom_words.add(cleaned)
        self.cache[cleaned]=True
        if self.spell is not None and persist:
            try:
                self.spell.word_frequency.add(cleaned)
            except Exception:
                pass

    def remove_word(self, word):
        cleaned=word.strip().lower()
        self.custom_words.discard(cleaned)
        self.cache.pop(cleaned, None)

    def is_correct(self, word):
        cleaned=word.strip().strip("'’").lower()
        if not cleaned or len(cleaned)<2:
            return True
        if cleaned in self.custom_words:
            return True
        cached=self.cache.get(cleaned)
        if cached is not None:
            return cached
        if self.spell is None:
            self.cache[cleaned]=True
            return True
        try:
            incorrect=bool(self.spell.unknown([cleaned]))
            correct=not incorrect
        except Exception:
            correct=True
        self.cache[cleaned]=correct
        return correct

    def suggestions(self, word, limit=6):
        cleaned=word.strip().strip("'’").lower()
        if not cleaned or self.spell is None:
            return []
        try:
            candidates=list(self.spell.candidates(cleaned) or [])
        except Exception:
            return []
        def weight(candidate):
            try:
                return self.spell.word_frequency[candidate]
            except Exception:
                return 0
        candidates.sort(key=weight, reverse=True)
        result=candidates[:limit]
        if word[:1].isupper():
            result=[candidate.capitalize() for candidate in result]
        return result

    def check_text(self, text, max_chars=400000):
        if self.spell is None or not text:
            return []
        limit=min(len(text), max_chars)
        sample=text[:limit]
        errors=[]
        for match in WORD_RE.finditer(sample):
            word=match.group(0)
            if len(word)<2:
                continue
            if self.is_correct(word):
                continue
            errors.append((match.start(), match.end(), word))
        return errors
