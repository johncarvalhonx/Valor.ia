import math
import re
import unicodedata
from collections import Counter
from typing import Dict, Iterable, List, Tuple


STOPWORDS = {
    "a", "o", "as", "os", "um", "uma", "uns", "umas",
    "de", "da", "do", "das", "dos", "em", "no", "na", "nos", "nas",
    "para", "por", "com", "sem", "sobre", "entre", "ate",
    "e", "ou", "que", "como", "quando", "onde", "porque", "pois",
    "the", "a", "an", "and", "or", "to", "from", "in", "on", "for",
    "of", "with", "without", "by", "is", "are", "was", "were",
}


def normalize_text(text: str) -> str:
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKD", text)
    normalized = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return normalized.lower()


def tokenize(text: str) -> List[str]:
    if not text:
        return []
    normalized = normalize_text(text)
    tokens = re.findall(r"[a-z0-9]+", normalized)
    return [token for token in tokens if token and token not in STOPWORDS]


def generate_ngrams(tokens: List[str], ngram_range: Tuple[int, int] = (1, 2)) -> List[str]:
    if not tokens:
        return []
    min_n, max_n = ngram_range
    grams: List[str] = []
    for n in range(min_n, max_n + 1):
        if n <= 1:
            grams.extend(tokens)
        else:
            for idx in range(len(tokens) - n + 1):
                grams.append(" ".join(tokens[idx:idx + n]))
    return grams


def count_ngrams(text: str, ngram_range: Tuple[int, int] = (1, 2)) -> Counter:
    tokens = tokenize(text)
    grams = generate_ngrams(tokens, ngram_range)
    return Counter(grams)


def cosine_similarity(vec_a: Dict[str, float], vec_b: Dict[str, float]) -> float:
    if not vec_a or not vec_b:
        return 0.0
    dot = 0.0
    for key, value in vec_a.items():
        dot += value * vec_b.get(key, 0.0)
    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class TfidfVectorizer:
    def __init__(
        self,
        ngram_range: Tuple[int, int] = (1, 2),
        min_df: int = 1,
        max_features: int | None = None,
    ):
        self.ngram_range = ngram_range
        self.min_df = max(1, int(min_df))
        self.max_features = max_features
        self.idf: Dict[str, float] = {}
        self.vocabulary: List[str] = []

    def fit(self, texts: Iterable[str]) -> "TfidfVectorizer":
        df_counter: Counter = Counter()
        docs = list(texts)
        for text in docs:
            tokens = tokenize(text)
            grams = set(generate_ngrams(tokens, self.ngram_range))
            for gram in grams:
                df_counter[gram] += 1
        if not docs:
            self.idf = {}
            self.vocabulary = []
            return self

        total_docs = len(docs)
        filtered = {term: df for term, df in df_counter.items() if df >= self.min_df}
        if self.max_features:
            filtered = dict(sorted(filtered.items(), key=lambda kv: kv[1], reverse=True)[: self.max_features])

        self.idf = {
            term: math.log((1 + total_docs) / (1 + df)) + 1.0
            for term, df in filtered.items()
        }
        self.vocabulary = sorted(self.idf.keys())
        return self

    def transform(self, texts: Iterable[str]) -> List[Dict[str, float]]:
        vectors: List[Dict[str, float]] = []
        for text in texts:
            tokens = tokenize(text)
            grams = generate_ngrams(tokens, self.ngram_range)
            if not grams:
                vectors.append({})
                continue
            counts = Counter(gram for gram in grams if gram in self.idf)
            if not counts:
                vectors.append({})
                continue
            total = float(sum(counts.values()))
            vec: Dict[str, float] = {}
            for gram, count in counts.items():
                tf = count / total if total > 0 else 0.0
                vec[gram] = tf * self.idf.get(gram, 0.0)
            norm = math.sqrt(sum(value * value for value in vec.values()))
            if norm > 0:
                for gram in list(vec.keys()):
                    vec[gram] = vec[gram] / norm
            vectors.append(vec)
        return vectors

    def fit_transform(self, texts: Iterable[str]) -> List[Dict[str, float]]:
        self.fit(texts)
        return self.transform(texts)
