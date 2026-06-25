import json
import logging
import math
import os
import re
import hashlib
import unicodedata
from collections import Counter, defaultdict
from typing import Dict, Iterable, List, Tuple

from .config import NLU_MODEL_PATH
from .ai.text import TfidfVectorizer, count_ngrams, cosine_similarity

logger = logging.getLogger("voice_finance.nlu")

MAX_SAMPLES_PER_INTENT = 220

_PT_HINT_WORDS = {
    "adicionar",
    "adicione",
    "registrar",
    "registra",
    "lancar",
    "lance",
    "incluir",
    "inclua",
    "despesa",
    "gasto",
    "receita",
    "renda",
    "salario",
    "saldo",
    "reais",
    "real",
    "meta",
    "objetivo",
    "orcamento",
    "limite",
    "previsao",
    "planejamento",
    "simular",
    "desfazer",
    "inverter",
    "ultimas",
    "dica",
    "quanto",
    "mostrar",
    "perfil",
    "alerta",
    "avisos",
}

_ENGLISH_BLOCKLIST = {
    "add",
    "expense",
    "income",
    "balance",
    "budget",
    "goal",
    "undo",
    "invert",
    "show",
    "forecast",
    "predict",
    "simulate",
    "salary",
    "dollar",
    "dollars",
    "month",
    "months",
    "tip",
    "profile",
    "warning",
    "set",
    "plan",
    "last",
    "recent",
    "what",
    "how",
    "money",
}


def _normalize_text(text: str) -> str:
    if not text:
        return ""
    normalized = "".join(
        ch
        for ch in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(ch)
    ).lower()
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized


def _samples_hash(samples: Iterable[Tuple[str, str]]) -> str:
    normalized = []
    for text, intent in samples:
        text_norm = _normalize_text(text or "")
        intent_norm = (intent or "").strip()
        if not text_norm or not intent_norm:
            continue
        normalized.append((text_norm, intent_norm))
    normalized.sort()
    digest = hashlib.sha1()
    for text_norm, intent_norm in normalized:
        digest.update(f"{intent_norm}\t{text_norm}\n".encode("utf-8"))
    return digest.hexdigest()


def is_ptbr_text(text: str) -> bool:
    normalized = _normalize_text(text)
    if not normalized:
        return False

    tokens = re.findall(r"[a-z]+", normalized)
    if not tokens:
        return bool(re.search(r"\d", normalized))

    if any(token in _ENGLISH_BLOCKLIST for token in tokens):
        return False

    if any(token in _PT_HINT_WORDS for token in tokens):
        return True

    # Heuristica leve para aceitar frases PT-BR sem acentos.
    suffix_hits = 0
    for token in tokens:
        if token.endswith(("cao", "coes", "mente", "ndo", "ria", "sao", "vel", "mente")):
            suffix_hits += 1
    return suffix_hits >= max(1, len(tokens) // 3)


def _add_limited(
    dataset: List[Tuple[str, str]],
    intent: str,
    phrases: Iterable[str],
    *,
    limit: int,
):
    selected = _balanced_limit(list(phrases), limit=limit)
    for phrase in selected:
        dataset.append((phrase, intent))


def _balanced_limit(phrases: List[str], limit: int) -> List[str]:
    unique: List[str] = []
    seen = set()
    for phrase in phrases:
        normalized = _normalize_text(phrase)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        unique.append(phrase)

    if limit <= 0:
        return []
    if len(unique) <= limit:
        return unique
    if limit == 1:
        return [unique[len(unique) // 2]]

    size = len(unique)
    selected_indices = []
    used = set()
    for pos in range(limit):
        raw_idx = round(pos * (size - 1) / (limit - 1))
        idx = int(raw_idx)
        if idx in used:
            cursor = idx
            while cursor < size and cursor in used:
                cursor += 1
            if cursor >= size:
                cursor = idx
                while cursor >= 0 and cursor in used:
                    cursor -= 1
            idx = max(0, min(size - 1, cursor))
        used.add(idx)
        selected_indices.append(idx)

    selected_indices.sort()
    return [unique[idx] for idx in selected_indices]


def _iter_expense_phrases() -> Iterable[str]:
    valores = [
        "30 reais",
        "50 reais",
        "80 reais",
        "100 reais",
        "150 reais",
        "250 reais",
        "500 reais",
        "750 reais",
        "1000 reais",
        "1200 reais",
        "2200 reais",
        "3500 reais",
        "2 mil reais",
        "5 mil reais",
        "7500 reais",
        "10 mil reais",
        "doze mil reais",
        "quinze mil reais",
        "vinte mil reais",
        "vinte e cinco mil reais",
        "trinta e dois mil reais",
        "quarenta e dois mil reais",
        "trinta e cinco mil e quarenta reais",
        "cinco mil e vinte reais",
    ]
    categorias = [
        "comida", "alimentacao", "mercado", "supermercado",
        "transporte", "saude", "farmacia", "lazer", "contas",
        "aluguel", "roupa", "beleza", "pet", "assinatura",
        "telefone", "internet", "combustivel", "gasolina",
        "manutencao", "doacao", "presente", "academia",
        "seguro", "delivery", "ifood", "filho", "crianca",
        "eletronico", "estacionamento", "imposto", "higiene",
        "padaria", "cafezinho", "movel", "aposta",
    ]
    verbos_comando = [
        "adicionar",
        "adicione",
        "adiciona",
        "registrar",
        "registra",
        "lancar",
        "lance",
        "incluir",
        "inclua",
        "colocar",
        "coloque",
        "anotar",
        "anota",
        "anote",
    ]
    templates_comando = [
        "{verbo} despesa de {valor} em {categoria}",
        "{verbo} gasto de {valor} em {categoria}",
        "{verbo} {valor} na categoria {categoria}",
        "{verbo} {valor} para {categoria}",
    ]
    for verbo in verbos_comando:
        for valor in valores:
            for categoria in categorias:
                for template in templates_comando:
                    yield template.format(verbo=verbo, valor=valor, categoria=categoria)
    verbos_naturais = [
        "gastei",
        "paguei",
        "desembolsei",
        "comprei",
        "tirei",
        "saiu",
        "torrei",
        "consumi",
    ]
    for verbo in verbos_naturais:
        for valor in valores:
            for categoria in categorias:
                yield f"{verbo} {valor} em {categoria}"
                yield f"{verbo} {valor} com {categoria}"
                yield f"{verbo} {valor} no {categoria}"
                yield f"{verbo} {valor} de {categoria}"
    # Frases explícitas com gatilho na categoria (ex.: "tirei 50 do lazer").
    for valor in valores:
        for categoria in categorias:
            yield f"tirei {valor} do {categoria}"
            yield f"tirei {valor} da {categoria}"
            yield f"saiu {valor} de {categoria}"


def _iter_income_phrases() -> Iterable[str]:
    valores = [
        "50 reais",
        "100 reais",
        "250 reais",
        "500 reais",
        "1000 reais",
        "1200 reais",
        "2200 reais",
        "2 mil reais",
        "5 mil reais",
        "7500 reais",
        "10 mil reais",
        "doze mil reais",
        "quinze mil reais",
        "vinte mil reais",
        "vinte e cinco mil reais",
        "trinta e dois mil reais",
        "quarenta e dois mil reais",
        "trinta e cinco mil e quarenta reais",
        "cinco mil e vinte reais",
    ]
    verbos_comando = [
        "adicionar",
        "adicione",
        "adiciona",
        "registrar",
        "registra",
        "lancar",
        "lance",
        "depositar",
        "deposita",
        "creditar",
        "acrescentar",
        "acrescente",
        "somar",
        "colocar",
        "coloque",
        "anotar",
        "anote",
    ]
    templates_comando = [
        "{verbo} receita de {valor}",
        "{verbo} renda de {valor}",
        "{verbo} saldo de {valor}",
        "{verbo} {valor} no saldo",
        "{verbo} {valor} na conta",
    ]
    for verbo in verbos_comando:
        for valor in valores:
            for template in templates_comando:
                yield template.format(verbo=verbo, valor=valor)
    for valor in valores:
        yield f"recebi {valor}"
        yield f"recebi {valor} de salario"
        yield f"recebi {valor} de freelance"
        yield f"entrou {valor}"
        yield f"entrou {valor} hoje"
        yield f"entrou {valor} na conta"
        yield f"entrada de {valor}"
        yield f"credito de {valor}"
        yield f"caiu {valor} na conta"
        yield f"caiu meu freelance de {valor}"
        yield f"caiu meu salario de {valor}"
        yield f"caiu meu pix de {valor}"
        yield f"ganhei {valor}"
        yield f"meu salario de {valor}"


def _build_intent_data() -> List[Tuple[str, str]]:
    dataset: List[Tuple[str, str]] = []

    _add_limited(dataset, "add_expense", _iter_expense_phrases(), limit=MAX_SAMPLES_PER_INTENT)
    _add_limited(dataset, "add_income", _iter_income_phrases(), limit=MAX_SAMPLES_PER_INTENT)

    dataset.extend(
        [
            ("qual meu saldo", "balance"),
            ("quanto tenho em conta", "balance"),
            ("mostrar saldo agora", "balance"),
            ("como esta meu saldo", "balance"),
            ("saldo atual", "balance"),
            ("mostrar ultimas despesas", "last_expenses"),
            ("listar ultimos gastos", "last_expenses"),
            ("historico dos ultimos gastos", "last_expenses"),
            ("mostrar ultimas dez despesas", "last_expenses"),
            ("ultimos lancamentos de despesa", "last_expenses"),
            ("me de uma dica financeira", "financial_tip"),
            ("ensine educacao financeira", "financial_tip"),
            ("quero aprender a economizar", "financial_tip"),
            ("como melhorar meu controle financeiro", "financial_tip"),
            ("dica para guardar dinheiro", "financial_tip"),
            ("quanto gastei neste mes", "total_this_month"),
            ("total desse mes", "total_this_month"),
            ("gasto total do mes", "total_this_month"),
            ("resumo mensal de gastos", "total_this_month"),
            ("quanto saiu neste mes", "total_this_month"),
            ("definir limite de 300 para alimentacao", "set_budget"),
            ("configurar orcamento de 500 para transporte", "set_budget"),
            ("coloque teto de 600 em lazer", "set_budget"),
            ("ajustar orcamento de 700 para saude", "set_budget"),
            ("limite de 450 para mercado", "set_budget"),
            ("planejar despesa mensal de 1200 em aluguel", "plan_expense"),
            ("programar gasto semanal de 80 no mercado", "plan_expense"),
            ("despesa recorrente de 200 em transporte", "plan_expense"),
            ("planejar despesa quinzenal de 150 em saude", "plan_expense"),
            ("programar despesa diaria de 20 em alimentacao", "plan_expense"),
            ("adicionar plano de aluguel de 1200 todo mes", "plan_expense"),
            ("adicionar plano de aluguel de 1200 todos os meses", "plan_expense"),
            ("plano de aluguel de 1200 mensal", "plan_expense"),
            ("plano mensal de internet de 100", "plan_expense"),
            ("conta fixa de luz de 250 todo mes", "plan_expense"),
            ("despesa fixa de aluguel de 1500 mensalmente", "plan_expense"),
            ("planejar receita mensal de 2500 salario", "plan_income"),
            ("programar renda recorrente de 500", "plan_income"),
            ("receita semanal de 300", "plan_income"),
            ("planejar entrada quinzenal de 700", "plan_income"),
            ("programar receita diaria de 100", "plan_income"),
            ("plano de salario de 3000 mensal", "plan_income"),
            ("plano de salario de 3000 todo mes", "plan_income"),
            ("salario fixo de 4000 mensalmente", "plan_income"),
            ("plano de renda recorrente de 2000", "plan_income"),
            ("criar meta viagem de 5000", "add_goal"),
            ("definir objetivo de 12000 para reserva", "add_goal"),
            ("criar meta casa de 200000", "add_goal"),
            ("definir meta emergencia de 10000", "add_goal"),
            ("meta carro de 60000", "add_goal"),
            ("remover meta viagem", "remove_goal"),
            ("apagar objetivo emergencia", "remove_goal"),
            ("excluir meta casa", "remove_goal"),
            ("deletar meta carro", "remove_goal"),
            ("remover objetivo reserva", "remove_goal"),
            ("mostrar minhas metas", "list_goals"),
            ("mostrar metas", "list_goals"),
            ("listar metas", "list_goals"),
            ("listar minhas metas", "list_goals"),
            ("quais sao minhas metas", "list_goals"),
            ("quais minhas metas", "list_goals"),
            ("ver minhas metas", "list_goals"),
            ("mostrar objetivos", "list_goals"),
            ("listar objetivos", "list_goals"),
            ("metas ativas", "list_goals"),
            ("status das metas", "list_goals"),
            ("progresso das metas", "list_goals"),
            ("guardar 200 na meta viagem", "contribute_goal"),
            ("aportar 300 na meta casa", "contribute_goal"),
            ("contribuir 150 na meta emergencia", "contribute_goal"),
            ("depositar 500 na meta carro", "contribute_goal"),
            ("adicionar 250 na meta reserva", "contribute_goal"),
            ("prever gastos deste mes", "predict_spending_month"),
            ("qual previsao de despesas do mes", "predict_spending_month"),
            ("quanto vou gastar este mes", "predict_spending_month"),
            ("projecao de gastos do mes", "predict_spending_month"),
            ("estimar despesas deste mes", "predict_spending_month"),
            ("analise meu planejamento", "planner_overview"),
            ("mostrar planejamento financeiro", "planner_overview"),
            ("quero insights do plano", "planner_overview"),
            ("mostrar resumo do planejamento", "planner_overview"),
            ("como esta meu plano financeiro", "planner_overview"),
            ("explique como funciona o sistema", "explain_stack"),
            ("como funciona a ia", "explain_stack"),
            ("explica algoritmos usados", "explain_stack"),
            ("quais tecnicas o sistema usa", "explain_stack"),
            ("explicar arquitetura do assistente", "explain_stack"),
            ("simular 6 meses", "simulate_scenario"),
            ("projetar 12 meses", "simulate_scenario"),
            ("simular doze meses", "simulate_scenario"),
            ("rodar simulacao de 3 meses", "simulate_scenario"),
            ("cenario financeiro para 18 meses", "simulate_scenario"),
            ("desfazer ultima transacao", "undo_last"),
            ("apagar ultimo lancamento", "undo_last"),
            ("cancelar ultimo registro", "undo_last"),
            ("cancelar ultimo lancamento", "undo_last"),
            ("cancelar ultima transacao", "undo_last"),
            ("desfazer ultimo lancamento", "undo_last"),
            ("reverter ultimo comando", "undo_last"),
            ("desfazer ultimo movimento", "undo_last"),
            ("apaga o ultimo lancamento", "undo_last"),
            ("remover ultimo lancamento", "undo_last"),
            ("inverter ultimo lancamento", "invert_last"),
            ("inverter ultima transacao", "invert_last"),
            ("trocar tipo da ultima transacao", "invert_last"),
            ("converter ultimo lancamento", "invert_last"),
            ("inverter ultimo movimento", "invert_last"),
            ("mostrar alertas", "show_alerts"),
            ("mostrar alertas agora", "show_alerts"),
            ("mostrar alertas financeiros", "show_alerts"),
            ("ver alertas", "show_alerts"),
            ("quais alertas tenho", "show_alerts"),
            ("quais alertas existem", "show_alerts"),
            ("mostrar avisos financeiros", "show_alerts"),
            ("mostrar avisos", "show_alerts"),
            ("exibir riscos financeiros", "show_alerts"),
            ("listar alertas do sistema", "show_alerts"),
            ("listar alertas", "show_alerts"),
            ("alertas do mes", "show_alerts"),
            ("avisos do mes", "show_alerts"),
            ("mostrar riscos", "show_alerts"),
            ("riscos financeiros", "show_alerts"),
            ("mostrar perfil financeiro", "show_profile"),
            ("qual meu perfil", "show_profile"),
            ("perfil de gastos", "show_profile"),
            ("como esta meu comportamento financeiro", "show_profile"),
            ("analise de perfil financeiro", "show_profile"),
            ("como foi calculada a previsao", "explain_forecast"),
            ("explicar previsao do mes", "explain_forecast"),
            ("detalhar metodo da previsao", "explain_forecast"),
            ("explicar calculo da projecao", "explain_forecast"),
            ("como a ia estimou os gastos", "explain_forecast"),
            ("quais os comandos disponiveis", "help"),
            ("quais comandos disponiveis", "help"),
            ("quais sao os comandos", "help"),
            ("lista de comandos", "help"),
            ("o que voce sabe fazer", "help"),
            ("o que eu posso fazer", "help"),
            ("me ajuda", "help"),
            ("ajuda", "help"),
            ("preciso de ajuda", "help"),
            ("help", "help"),
            ("comandos disponiveis", "help"),
            ("mostrar comandos", "help"),
            ("quais funcoes voce tem", "help"),
            ("o que voce pode fazer", "help"),
            # Cobertura explicita dos casos de voz reportados.
            ("adicione um saldo de vinte mil reais", "add_income"),
            ("adicione vinte mil reais", "add_income"),
            ("adicione vinte e cinco mil reais", "add_income"),
            ("adicionar vinte e cinco mil reais em comida", "add_expense"),
        ]
    )
    return dataset


INTENT_DATA = _build_intent_data()

QUALITY_CHECK_SAMPLES: List[Tuple[str, str]] = [
    ("adicionar despesa de 250 reais em mercado", "add_expense"),
    ("gastei vinte e cinco mil reais em aluguel", "add_expense"),
    ("adicionar vinte e cinco mil reais em comida", "add_expense"),
    ("adicionar receita de 1200 reais", "add_income"),
    ("adicione um saldo de vinte mil reais", "add_income"),
    ("recebi cinco mil e vinte reais", "add_income"),
    ("qual meu saldo", "balance"),
    ("mostrar ultimas despesas", "last_expenses"),
    ("me de uma dica financeira", "financial_tip"),
    ("gasto total do mes", "total_this_month"),
    ("definir limite de 450 para mercado", "set_budget"),
    ("planejar despesa mensal de 1200 em aluguel", "plan_expense"),
    ("planejar receita mensal de 2500 salario", "plan_income"),
    ("criar meta viagem de 5000", "add_goal"),
    ("remover meta viagem", "remove_goal"),
    ("aportar 300 na meta casa", "contribute_goal"),
    ("projecao de gastos do mes", "predict_spending_month"),
    ("mostrar planejamento financeiro", "planner_overview"),
    ("simular 6 meses", "simulate_scenario"),
    ("desfazer ultima transacao", "undo_last"),
    ("inverter ultima transacao", "invert_last"),
    ("mostrar alertas", "show_alerts"),
    ("mostrar perfil financeiro", "show_profile"),
    ("explicar previsao do mes", "explain_forecast"),
    ("quais os comandos disponiveis", "help"),
]


class SimpleNLUModel:
    def __init__(self, ngram_range: Tuple[int, int] = (1, 2), alpha: float = 0.6):
        self.ngram_range = ngram_range
        self.alpha = float(alpha)
        self.label_counts: Counter = Counter()
        self.token_counts: dict[str, Counter] = defaultdict(Counter)
        self.total_tokens: Counter = Counter()
        self.labels: List[str] = []
        self.vocab: set[str] = set()
        self.log_priors: Dict[str, float] = {}
        self.log_probs: Dict[str, Dict[str, float]] = {}
        self.default_log_prob: Dict[str, float] = {}
        self.train_texts: List[str] = []
        self.train_labels: List[str] = []
        self.vectorizer = TfidfVectorizer(ngram_range=ngram_range, min_df=1)
        self.train_vectors: List[Dict[str, float]] = []
        self.source_hash: str = ""

    def fit(self, samples: Iterable[Tuple[str, str]]):
        self.label_counts.clear()
        self.token_counts.clear()
        self.total_tokens.clear()
        self.vocab.clear()
        self.train_texts = []
        self.train_labels = []

        for text, label in samples:
            if not text or not label:
                continue
            self.label_counts[label] += 1
            counts = count_ngrams(text, self.ngram_range)
            if not counts:
                continue
            for token, count in counts.items():
                self.token_counts[label][token] += count
                self.vocab.add(token)
            self.total_tokens[label] += sum(counts.values())
            self.train_texts.append(text)
            self.train_labels.append(label)

        self.labels = sorted(self.label_counts.keys())
        total_docs = sum(self.label_counts.values())
        if total_docs <= 0 or not self.labels:
            return self

        self.log_priors = {label: math.log(self.label_counts[label] / total_docs) for label in self.labels}
        vocab_size = max(len(self.vocab), 1)
        self.log_probs = {}
        self.default_log_prob = {}
        for label in self.labels:
            total = float(self.total_tokens[label]) + self.alpha * vocab_size
            default_log = math.log(self.alpha / total)
            self.default_log_prob[label] = default_log
            self.log_probs[label] = {
                token: math.log((count + self.alpha) / total)
                for token, count in self.token_counts[label].items()
            }

        if self.train_texts:
            self.vectorizer.fit(self.train_texts)
            self.train_vectors = self.vectorizer.transform(self.train_texts)
        self.source_hash = _samples_hash(zip(self.train_texts, self.train_labels))

        return self

    def predict(self, text: str) -> Tuple[str, float]:
        if not text or not self.labels:
            return "unknown", 0.0
        counts = count_ngrams(text, self.ngram_range)
        if not counts:
            return "unknown", 0.0
        scores: Dict[str, float] = {}
        for label in self.labels:
            logp = self.log_priors.get(label, -20.0)
            default_log = self.default_log_prob.get(label, -12.0)
            token_log_probs = self.log_probs.get(label, {})
            for token, count in counts.items():
                logp += count * token_log_probs.get(token, default_log)
            scores[label] = logp

        max_log = max(scores.values())
        exp_scores = {label: math.exp(score - max_log) for label, score in scores.items()}
        total = sum(exp_scores.values()) or 1.0
        probs = {label: value / total for label, value in exp_scores.items()}
        best = max(probs, key=probs.get)
        return best, float(probs[best])

    def similar_intents(self, text: str, top: int = 3) -> List[Dict[str, object]]:
        if not text or not self.train_vectors:
            return []
        vec = self.vectorizer.transform([text])[0]
        if not vec:
            return []
        scored = []
        for idx, train_vec in enumerate(self.train_vectors):
            similarity = cosine_similarity(vec, train_vec)
            scored.append((similarity, self.train_labels[idx], self.train_texts[idx]))
        scored.sort(key=lambda item: item[0], reverse=True)

        results = []
        seen = set()
        for similarity, intent, example in scored:
            if intent in seen:
                continue
            seen.add(intent)
            results.append(
                {
                    "intent": intent,
                    "example": example,
                    "score": round(float(similarity), 3),
                }
            )
            if len(results) >= top:
                break
        return results

    def to_payload(self) -> Dict[str, object]:
        return {
            "v": 2,
            "g": list(self.ngram_range),
            "a": self.alpha,
            "h": self.source_hash,
            "s": [[text, label] for text, label in zip(self.train_texts, self.train_labels)],
        }

    @classmethod
    def from_payload(cls, payload: Dict[str, object]) -> "SimpleNLUModel":
        ngram_range = payload.get("g") or payload.get("ngram_range") or (1, 2)
        alpha = payload.get("a", payload.get("alpha", 0.6))
        model = cls(tuple(ngram_range), float(alpha))

        samples_raw = payload.get("s")
        prepared: List[Tuple[str, str]] = []
        if isinstance(samples_raw, list):
            for item in samples_raw:
                if not isinstance(item, (list, tuple)) or len(item) < 2:
                    continue
                prepared.append((str(item[0] or ""), str(item[1] or "unknown")))
        else:
            legacy_samples = payload.get("samples") or []
            for item in legacy_samples:
                if not isinstance(item, dict):
                    continue
                prepared.append((str(item.get("text", "")), str(item.get("intent", "unknown"))))

        model.fit(prepared)
        model.source_hash = str(payload.get("h") or model.source_hash or "")
        return model


_model: SimpleNLUModel | None = None


def _prepare_samples(samples: Iterable[Tuple[str, str]]) -> List[Tuple[str, str]]:
    cleaned: List[Tuple[str, str]] = []
    seen = set()
    per_intent_count: Dict[str, int] = defaultdict(int)

    for text, intent in samples:
        text = (text or "").strip()
        intent = (intent or "").strip()
        if not text or not intent:
            continue
        if not is_ptbr_text(text):
            continue
        if intent == "unknown":
            continue
        key = (_normalize_text(text), intent)
        if key in seen:
            continue
        if per_intent_count[intent] >= MAX_SAMPLES_PER_INTENT:
            continue
        seen.add(key)
        per_intent_count[intent] += 1
        cleaned.append((text, intent))
    return cleaned


def train_model(samples: Iterable[Tuple[str, str]]) -> SimpleNLUModel:
    samples = _prepare_samples(samples)
    model = SimpleNLUModel()
    model.fit(samples)
    return model


def training_quality_report(model: SimpleNLUModel | None = None) -> Dict[str, object]:
    active = model or _model
    if active is None:
        return {"total": 0, "hits": 0, "accuracy": 0.0, "errors": []}

    total = len(QUALITY_CHECK_SAMPLES)
    hits = 0
    errors = []
    for text, expected in QUALITY_CHECK_SAMPLES:
        predicted, confidence = active.predict(text)
        if predicted == expected:
            hits += 1
        else:
            errors.append(
                {
                    "text": text,
                    "expected": expected,
                    "predicted": predicted,
                    "confidence": round(float(confidence), 4),
                }
            )

    accuracy = (hits / total) if total else 0.0
    return {"total": total, "hits": hits, "accuracy": accuracy, "errors": errors}


def save_model(model: SimpleNLUModel, path: str = NLU_MODEL_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = model.to_payload()
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, separators=(",", ":"))


def _load_saved_model() -> SimpleNLUModel | None:
    if not os.path.exists(NLU_MODEL_PATH):
        return None
    try:
        with open(NLU_MODEL_PATH, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
        model = SimpleNLUModel.from_payload(payload)
        logger.info("Loaded persisted NLU model from %s", NLU_MODEL_PATH)
        return model
    except Exception as exc:
        logger.warning("Failed to load saved NLU model: %s", exc)
        return None


def refresh_model(samples: Iterable[Tuple[str, str]] | None = None) -> SimpleNLUModel:
    """Train and persist the model using the provided samples."""
    global _model
    dataset = list(samples) if samples is not None else list(INTENT_DATA)
    dataset = _prepare_samples(dataset)
    _model = train_model(dataset)
    report = training_quality_report(_model)
    if report.get("accuracy", 0.0) < 0.9:
        logger.warning(
            "NLU quality check below threshold: accuracy=%.3f (%d/%d)",
            report.get("accuracy", 0.0),
            report.get("hits", 0),
            report.get("total", 0),
        )
    else:
        logger.info(
            "NLU quality check passed: accuracy=%.3f (%d/%d)",
            report.get("accuracy", 0.0),
            report.get("hits", 0),
            report.get("total", 0),
        )
    try:
        save_model(_model)
    except Exception as exc:
        logger.warning("Could not persist NLU model: %s", exc)
    return _model


def _rule_based_predict(text: str) -> Tuple[str, float]:
    t = _normalize_text(text)
    if not t:
        return "unknown", 0.0

    if "saldo" in t and any(
        verb in t
        for verb in ("adicion", "acrescent", "deposit", "credit", "recebi", "ganhei", "somar", "entrada")
    ):
        return "add_income", 0.57

    if any(token in t for token in ("alerta", "avis", "risco")):
        return "show_alerts", 0.52
    if any(token in t for token in ("perfil", "comportamento", "persona")):
        return "show_profile", 0.52
    if "previs" in t and any(token in t for token in ("explica", "como", "detalh", "metodo")):
        return "explain_forecast", 0.52
    if any(token in t for token in ("explica", "algoritmo", "como funciona", "api", "arquitetura")):
        return "explain_stack", 0.52
    if any(token in t for token in ("dica", "educacao", "ensine", "aprender", "economizar")):
        return "financial_tip", 0.52
    if any(token in t for token in ("simular", "cenario", "projetar", "simulacao")):
        return "simulate_scenario", 0.51
    if any(token in t for token in ("planejamento", "plano financeiro", "insights", "analise")):
        return "planner_overview", 0.51
    if ("meta" in t or "objetivo" in t) and any(
        verb in t for verb in ("remover", "apagar", "excluir", "deletar")
    ):
        return "remove_goal", 0.52
    if ("meta" in t or "objetivo" in t or "metas" in t or "objetivos" in t) and any(
        verb in t
        for verb in (
            "mostrar",
            "mostra",
            "listar",
            "lista",
            "ver",
            "exibir",
            "exibe",
            "quais",
            "minhas",
            "meus",
            "status",
            "progresso",
            "ativas",
        )
    ) and not any(token in t for token in ("aportar", "guardar", "contribuir", "remover", "apagar", "excluir", "deletar", "criar", "definir", "configurar")):
        return "list_goals", 0.55
    if ("meta" in t or "objetivo" in t) and any(
        verb in t for verb in ("aportar", "guardar", "contribuir", "adicion", "deposit")
    ):
        return "contribute_goal", 0.51
    if "meta" in t or "objetivo" in t:
        return "add_goal", 0.51
    planning_terms = (
        "planejar",
        "recorrente",
        "programar",
        "plano",
        "todo mes",
        "todos os meses",
        "mensalmente",
        "fixa",
        "fixo",
    )
    if any(word in t for word in planning_terms) and any(
        word in t for word in ("despesa", "gasto", "aluguel", "conta", "luz", "agua", "internet")
    ):
        return "plan_expense", 0.51
    if any(word in t for word in planning_terms) and any(
        word in t for word in ("receita", "renda", "salario")
    ):
        return "plan_income", 0.51
    if any(word in t for word in ("despesa", "gasto", "paguei", "gastei", "comprei", "tirei", "torrei")):
        return "add_expense", 0.51
    if any(word in t for word in ("receita", "renda", "salario", "recebi", "ganhei", "deposit", "caiu", "entrou", "freelance", "freela", "pix")):
        return "add_income", 0.51
    if any(word in t for word in ("saldo", "quanto tenho", "conta")):
        return "balance", 0.51
    if "ultim" in t and any(word in t for word in ("despesa", "gasto", "lancamento", "historico")):
        return "last_expenses", 0.51
    if any(word in t for word in ("orcamento", "limite", "teto")):
        return "set_budget", 0.51
    if "total" in t and "mes" in t:
        return "total_this_month", 0.51
    if any(word in t for word in ("prever", "previsao", "projecao", "estimar")):
        return "predict_spending_month", 0.51
    if any(
        word in t
        for word in (
            "desfazer",
            "cancelar ultimo",
            "cancelar ultima",
            "apagar ultimo",
            "apagar ultima",
            "remover ultimo",
            "remover ultima",
        )
    ):
        return "undo_last", 0.51
    if any(word in t for word in ("inverter", "trocar tipo", "converter ultimo")):
        return "invert_last", 0.51
    if any(word in t for word in ("ajuda", "help", "comandos disponiveis", "quais comandos", "o que voce sabe", "o que voce pode", "o que eu posso")):
        return "help", 0.52
    return "unknown", 0.0


if _model is None:
    _seed_sample_count = len(_prepare_samples(INTENT_DATA))
    _seed_hash = _samples_hash(_prepare_samples(INTENT_DATA))
    _model = _load_saved_model()
    requires_refresh = False
    if _model is not None:
        if len(_model.train_texts) < _seed_sample_count:
            requires_refresh = True
        if len(_model.train_texts) == _seed_sample_count and _model.source_hash != _seed_hash:
            requires_refresh = True
        if any(not is_ptbr_text(text) for text in _model.train_texts):
            requires_refresh = True
    if requires_refresh:
        try:
            previous_count = len(_model.train_texts or [])
            _model = refresh_model(INTENT_DATA)
            logger.info(
                "Saved NLU model had %d samples; refreshed to %d PT-BR seed samples.",
                previous_count,
                _seed_sample_count,
            )
        except Exception as exc:
            logger.warning("Failed to refresh outdated persisted NLU model: %s", exc)
    if _model is None:
        try:
            _model = train_model(INTENT_DATA)
            logger.info("NLU model trained in-memory with %d examples.", _seed_sample_count)
        except Exception as exc:
            logger.warning("Failed to train NLU model, using rules: %s", exc)
            _model = None


def predict(text: str) -> Tuple[str, float]:
    """Return (intent, confidence). Falls back to rule-based when needed."""
    if not text:
        return "unknown", 0.0
    if _model is None:
        return _rule_based_predict(text)
    try:
        intent, conf = _model.predict(text)
        return intent, conf
    except Exception as exc:
        logger.warning("Error during predict, using fallback: %s", exc)
        return _rule_based_predict(text)


def suggest_intents(text: str, top: int = 3) -> List[Dict[str, object]]:
    if _model is None:
        return []
    try:
        return _model.similar_intents(text, top=top)
    except Exception:
        return []
