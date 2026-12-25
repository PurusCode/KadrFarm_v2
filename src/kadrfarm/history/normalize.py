import hashlib
import re
import unicodedata

_STOPWORDS = {
    "и", "а", "но", "или", "да", "нет", "не", "ни", "на", "в", "во", "с", "со",
    "к", "ко", "по", "за", "из", "от", "о", "об", "про", "для", "без", "до",
    "что", "как", "где", "когда", "почему", "зачем", "это", "этот", "эта",
    "эти", "тот", "та", "те", "то", "все", "весь", "вся", "всё",
    "ли", "же", "бы", "б", "ж", "уже", "ещё", "еще",
    "вы", "ты", "мы", "он", "она", "оно", "они", "я",
}


def _tokenize(text: str) -> list[str]:
    text = (text or "").lower()
    text = unicodedata.normalize("NFKC", text)
    tokens = re.findall(r"[a-zа-яё0-9]+", text, flags=re.IGNORECASE)
    return [t for t in tokens if t not in _STOPWORDS and len(t) > 1]


def normalize_title(title: str) -> str:
    return " ".join(sorted(_tokenize(title)))


def title_hash(title: str) -> str:
    return hashlib.sha256(normalize_title(title).encode("utf-8")).hexdigest()


def jaccard(a: str, b: str) -> float:
    ta, tb = set(_tokenize(a)), set(_tokenize(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def is_similar_title(a: str, b: str, threshold: float = 0.85) -> bool:
    return jaccard(a, b) >= threshold