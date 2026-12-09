"""Item do book (spec da semana 3, §3.1): a estrutura, o critério, os números e o porquê.

O porquê é um molde com ``{chave}`` das métricas do item: a formatação dos números para a tela é
do adapter (decisão 8 da Sprint 3), e assim o texto e os números nunca se contradizem.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from enum import Enum, unique
from math import isfinite
from string import Formatter
from typing import Final

from options_engine.domain.analytics.volatility import VolRegime
from options_engine.domain.book.presets import BookSettings
from options_engine.domain.model.chain import LegPremium, PriceQuality, worst_quality
from options_engine.domain.model.enums import OptionType, Side, StockOrigin
from options_engine.domain.model.errors import InvalidDomainValueError
from options_engine.domain.model.templates import Family

__all__ = [
    "ITEMS_PER_STRUCTURE",
    "LOWER_IS_BETTER",
    "BookExclusion",
    "BookItem",
    "BookLabel",
    "BookLeg",
    "BookStock",
    "FamilyResult",
    "Metric",
    "MetricUnit",
    "ShortLegRisk",
    "VolSignal",
    "best_per_structure",
    "passes_liquidity",
]

ITEMS_PER_STRUCTURE: Final = 5
# Critério em que menor é melhor: o custo da proteção e o movimento que a compra de vol precisa.
LOWER_IS_BETTER: Final = frozenset(
    {"straddle_comprado", "strangle_comprado", "put_protetora", "collar"}
)


@unique
class MetricUnit(Enum):
    PERCENT = "percentual"  # decimal: 0.12 == 12%
    CURRENCY = "reais"
    RATIO = "razao"
    STD_DEVS = "desvios"
    BUSINESS_DAYS = "dias_uteis"
    NUMBER = "numero"


@dataclass(frozen=True, slots=True)
class Metric:
    key: str
    label: str
    value: float
    unit: MetricUnit

    def __post_init__(self) -> None:
        if not isfinite(self.value):
            raise InvalidDomainValueError(f"métrica {self.key!r} não finita: {self.value!r}")


@unique
class BookLabel(Enum):
    NAO_DIRECIONAL = "nao_direcional"
    PERDA_ILIMITADA = "perda_ilimitada"
    POSICAO_HIPOTETICA = "posicao_hipotetica"
    CALL_AMERICANA_COMO_EUROPEIA = "call_americana_como_europeia"
    REGIME_PELA_HV = "regime_pela_hv"
    IV_EXTRAPOLADA = "iv_extrapolada"


@dataclass(frozen=True, slots=True)
class BookLeg:
    symbol: str
    option_type: OptionType
    strike: float
    side: Side
    quantity: int
    premium: LegPremium


@dataclass(frozen=True, slots=True)
class BookStock:
    side: Side
    quantity: int
    origin: StockOrigin


@dataclass(frozen=True, slots=True)
class ShortLegRisk:
    """A perna vendida mais perto do dinheiro (tarefa 2.2): ``exercise_probability`` é a
    risco-neutra (N(d2) na call, N(-d2) na put) e ``std_devs``, a distância do spot até o strike
    em desvios-padrão, com a mesma vol."""

    symbol: str
    exercise_probability: float
    std_devs: float

    def __post_init__(self) -> None:
        if not (isfinite(self.exercise_probability) and 0.0 <= self.exercise_probability <= 1.0):
            raise InvalidDomainValueError(
                f"probabilidade de exercício fora de [0, 1]: {self.exercise_probability!r}"
            )
        if not (isfinite(self.std_devs) and self.std_devs >= 0.0):
            raise InvalidDomainValueError(f"distância em desvios inválida: {self.std_devs!r}")


@dataclass(frozen=True, slots=True)
class VolSignal:
    """O sinal de prêmio caro ou barato (tarefa 2.3): a IV da série da perna de referência (a
    vendida mais perto do dinheiro, senão a comprada mais perto), ``from_smile`` quando a série
    não tem IV própria, a HV 21 e o regime do ativo (``vol_regime``), que dá o selo. Não entra
    no critério nem na ordem do Book."""

    symbol: str
    implied_vol: float
    from_smile: bool
    hv21: float
    regime: VolRegime

    def __post_init__(self) -> None:
        for nome, valor in (("IV", self.implied_vol), ("HV 21", self.hv21)):
            if not (isfinite(valor) and valor > 0.0):
                raise InvalidDomainValueError(f"{nome} do sinal de vol inválida: {valor!r}")

    @property
    def ratio(self) -> float:
        """IV da série ÷ HV 21."""
        return self.implied_vol / self.hv21


@dataclass(frozen=True, slots=True)
class BookItem:
    """Uma recomendação; ``reason`` cita as métricas por ``{chave}`` (ver ``render_reason``).
    ``short_leg``: a perna vendida mais perto do dinheiro; ``None`` sem perna vendida.
    ``vol_signal``: a razão IV ÷ HV 21 e o selo; ``None`` sem contexto de vol do ativo."""

    family: Family
    template_key: str
    underlying: str
    expiry: date
    business_days: int
    legs: tuple[BookLeg, ...]
    stock: BookStock | None
    criterion: Metric
    metrics: tuple[Metric, ...]
    reason: str
    labels: tuple[BookLabel, ...] = ()
    short_leg: ShortLegRisk | None = None
    vol_signal: VolSignal | None = None

    def __post_init__(self) -> None:
        if not self.legs:
            raise InvalidDomainValueError("item do book exige ao menos uma perna")
        chaves = [m.key for m in self.all_metrics]
        if len(set(chaves)) != len(chaves):
            raise InvalidDomainValueError(f"métricas repetidas no item: {chaves!r}")
        citadas = {campo for _, campo, _, _ in Formatter().parse(self.reason) if campo}
        if not citadas <= set(chaves):
            raise InvalidDomainValueError(
                f"o porquê cita {sorted(citadas - set(chaves))!r}, que não são métricas do item"
            )

    @property
    def all_metrics(self) -> tuple[Metric, ...]:
        return (self.criterion, *self.metrics)

    @property
    def quality(self) -> PriceQuality:
        return worst_quality(leg.premium.quality for leg in self.legs)

    def render_reason(self, fmt: Callable[[Metric], str]) -> str:
        return self.reason.format_map({m.key: fmt(m) for m in self.all_metrics})

    def tie_break(self) -> tuple[str, date, tuple[float, ...]]:
        return (self.underlying, self.expiry, tuple(leg.strike for leg in self.legs))


@dataclass(frozen=True, slots=True)
class BookExclusion:
    """O que ficou fora por dado ruim (ativo, série ou estrutura) e por quê."""

    symbol: str
    reason: str


@dataclass(frozen=True, slots=True)
class FamilyResult:
    """Itens (só EXECUTAVEL), referências (INDICATIVO e TEORICO) e exclusões de uma família."""

    items: tuple[BookItem, ...] = ()
    references: tuple[BookItem, ...] = ()
    exclusions: tuple[BookExclusion, ...] = ()

    def __post_init__(self) -> None:
        if any(i.quality is not PriceQuality.EXECUTAVEL for i in self.items):
            raise InvalidDomainValueError("o book só aceita itens EXECUTAVEL (ADR-0004)")
        if any(i.quality is PriceQuality.EXECUTAVEL for i in self.references):
            raise InvalidDomainValueError("referências são só INDICATIVO e TEORICO")

    @classmethod
    def of(
        cls, candidates: Iterable[BookItem], exclusions: Iterable[BookExclusion] = ()
    ) -> "FamilyResult":
        """Separa por qualidade e fica com os melhores de cada estrutura pelo critério."""
        todos = tuple(candidates)
        return cls(
            best_per_structure(c for c in todos if c.quality is PriceQuality.EXECUTAVEL),
            best_per_structure(c for c in todos if c.quality is not PriceQuality.EXECUTAVEL),
            tuple(dict.fromkeys(exclusions)),
        )

    @classmethod
    def combine(cls, *parts: "FamilyResult") -> "FamilyResult":
        """Junta resultados (de vários ativos) e refaz a escolha dos melhores por estrutura."""
        return cls.of(
            (i for p in parts for i in (*p.items, *p.references)),
            (e for p in parts for e in p.exclusions),
        )


def best_per_structure(
    items: Iterable[BookItem], *, limit: int = ITEMS_PER_STRUCTURE
) -> tuple[BookItem, ...]:
    """Os ``limit`` melhores de cada estrutura EM CADA VENCIMENTO pelo critério (maior primeiro,
    menor nas ``LOWER_IS_BETTER``), com desempate por ativo, vencimento e strikes.

    Prazos não competem (decisão do autor, tarefa 2.1): o vencimento mais próximo vem primeiro e,
    dentro de cada um, as estruturas na ordem em que aparecem.
    """
    ordem_das_estruturas: dict[str, int] = {}
    grupos: dict[tuple[date, str], list[BookItem]] = defaultdict(list)
    for item in items:
        ordem_das_estruturas.setdefault(item.template_key, len(ordem_das_estruturas))
        grupos[(item.expiry, item.template_key)].append(item)

    def chave(item: BookItem) -> tuple[float, tuple[str, date, tuple[float, ...]]]:
        sinal = 1.0 if item.template_key in LOWER_IS_BETTER else -1.0
        return sinal * item.criterion.value, item.tie_break()

    na_ordem = sorted(grupos, key=lambda g: (g[0], ordem_das_estruturas[g[1]]))
    return tuple(item for g in na_ordem for item in sorted(grupos[g], key=chave)[:limit])


def passes_liquidity(trades: int, spread_pct: float | None, settings: BookSettings) -> bool:
    """Negócios no pregão e spread do preset; sem os dois lados do book não há spread a medir."""
    return (
        trades >= settings.min_trades
        and spread_pct is not None
        and spread_pct <= settings.max_spread_pct
    )
