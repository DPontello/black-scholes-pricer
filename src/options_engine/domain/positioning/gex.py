"""GEX, Walls e Gamma Flip (Camada 2, spec §3.2).

GEX da série = ``sinal x gamma x OI x multiplicador x S² x 0,01``: a exposição a gamma, em reais, a
um movimento de 1% do ativo. O gamma vem só do ``bs_outputs`` do kernel (``q = 0``). O ``sinal`` é
a convenção de posicionamento do dealer (``GexConvention``) e o Gamma Flip tem duas definições
(``FlipMethod``): as duas decisões são parâmetros, e a usada deve ser rotulada na tela.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import Enum, unique
from itertools import pairwise
from math import fsum, isfinite

from options_engine.domain.kernel.black_scholes import bs_outputs
from options_engine.domain.model.enums import OptionType
from options_engine.domain.model.errors import InvalidDomainValueError
from options_engine.domain.positioning.model import SeriesPosition

__all__ = [
    "FlipMethod",
    "GammaInput",
    "GexConvention",
    "StrikeGex",
    "call_wall",
    "gamma_flip",
    "gex_by_strike",
    "put_wall",
    "series_gex",
    "total_gex",
]

_ONE_PERCENT = 0.01


@unique
class GexConvention(Enum):
    """Quem está de que lado: define o sinal do GEX de cada série."""

    DEALER_LONG_CALLS_SHORT_PUTS = "dealer_comprado_calls_vendido_puts"  # call +, put -
    DEALER_SHORT_ALL = "dealer_vendido_em_tudo"  # call -, put -


@unique
class FlipMethod(Enum):
    """Definição do Gamma Flip: GEX total reavaliado numa grade de spots, ou o GEX por strike
    acumulado em ordem de strike."""

    SPOT_GRID = "grade_de_spots"
    CUMULATIVE_BY_STRIKE = "acumulado_por_strike"


@dataclass(frozen=True, slots=True)
class GammaInput:
    """Série com o que o gamma precisa: a IV da série e o prazo, em anos, até o vencimento."""

    position: SeriesPosition
    implied_vol: float
    years_to_expiry: float

    def __post_init__(self) -> None:
        if not (isfinite(self.implied_vol) and self.implied_vol > 0.0):
            raise InvalidDomainValueError(
                f"vol implícita deve ser finita e > 0; recebido {self.implied_vol!r}"
            )
        if not (isfinite(self.years_to_expiry) and self.years_to_expiry >= 0.0):
            raise InvalidDomainValueError(
                f"tempo até o vencimento deve ser finito e >= 0; recebido {self.years_to_expiry!r}"
            )


@dataclass(frozen=True, slots=True)
class StrikeGex:
    """GEX de calls e de puts de um strike (já com o sinal da convenção); ``total`` é a soma."""

    strike: float
    call_gex: float
    put_gex: float

    def __post_init__(self) -> None:
        if not (isfinite(self.strike) and self.strike > 0.0):
            raise InvalidDomainValueError(f"strike deve ser finito e > 0; recebido {self.strike!r}")
        if not (isfinite(self.call_gex) and isfinite(self.put_gex)):
            raise InvalidDomainValueError(
                f"GEX deve ser finito; recebido {self.call_gex!r} e {self.put_gex!r}"
            )

    @property
    def total(self) -> float:
        return self.call_gex + self.put_gex


def _sinal(option_type: OptionType, convention: GexConvention) -> float:
    if convention is GexConvention.DEALER_SHORT_ALL or option_type is OptionType.PUT:
        return -1.0
    return 1.0


def series_gex(
    item: GammaInput,
    spot: float,
    rate: float,
    convention: GexConvention,
    multiplier: float = 1.0,
) -> float:
    """GEX da série no ``spot``: ``sinal x gamma x OI x multiplicador x spot² x 0,01``."""
    if not (isfinite(multiplier) and multiplier > 0.0):
        raise InvalidDomainValueError(
            f"multiplicador deve ser finito e > 0; recebido {multiplier!r}"
        )
    posicao = item.position
    gamma = bs_outputs(
        spot,
        posicao.strike,
        item.years_to_expiry,
        rate,
        item.implied_vol,
        0.0,
        is_call=posicao.option_type.is_call,
    ).gamma
    sinal = _sinal(posicao.option_type, convention)
    return sinal * gamma * posicao.open_interest * multiplier * spot * spot * _ONE_PERCENT


def gex_by_strike(
    items: Iterable[GammaInput],
    spot: float,
    rate: float,
    convention: GexConvention,
    multiplier: float = 1.0,
) -> tuple[StrikeGex, ...]:
    """GEX por strike, calls e puts à parte, em ordem de strike; strike sem OI não aparece."""
    calls: defaultdict[float, float] = defaultdict(float)
    puts: defaultdict[float, float] = defaultdict(float)
    for item in items:
        posicao = item.position
        if posicao.open_interest == 0:
            continue
        lado = calls if posicao.option_type is OptionType.CALL else puts
        lado[posicao.strike] += series_gex(item, spot, rate, convention, multiplier)
    return tuple(
        StrikeGex(strike, calls.get(strike, 0.0), puts.get(strike, 0.0))
        for strike in sorted(calls.keys() | puts.keys())
    )


def total_gex(
    items: Iterable[GammaInput],
    spot: float,
    rate: float,
    convention: GexConvention,
    multiplier: float = 1.0,
) -> float:
    """GEX total: a soma do GEX de todas as séries no ``spot``."""
    return fsum(series_gex(item, spot, rate, convention, multiplier) for item in items)


def call_wall(strikes: Sequence[StrikeGex], spot: float) -> float | None:
    """Strike >= spot de maior |GEX| de calls (ignora GEX zero); empate fica com o mais perto do
    spot; ``None`` sem call acima do spot."""
    candidatos = [s for s in strikes if s.strike >= spot and s.call_gex != 0.0]
    if not candidatos:
        return None
    return min(candidatos, key=lambda s: (-abs(s.call_gex), s.strike - spot)).strike


def put_wall(strikes: Sequence[StrikeGex], spot: float) -> float | None:
    """Strike <= spot de maior |GEX| de puts (ignora GEX zero); empate fica com o mais perto do
    spot; ``None`` sem put abaixo do spot."""
    candidatos = [s for s in strikes if s.strike <= spot and s.put_gex != 0.0]
    if not candidatos:
        return None
    return min(candidatos, key=lambda s: (-abs(s.put_gex), spot - s.strike)).strike


def _cruzamento_mais_perto(pontos: Sequence[tuple[float, float]], spot: float) -> float | None:
    """Interpola linearmente cada troca de sinal entre pontos vizinhos (x, y) e devolve o
    cruzamento mais perto do ``spot``; ``None`` sem troca de sinal."""
    cruzamentos = [
        x0 + (0.0 - y0) * (x1 - x0) / (y1 - y0)
        for (x0, y0), (x1, y1) in pairwise(pontos)
        if (y0 < 0.0 <= y1) or (y0 > 0.0 >= y1)
    ]
    return min(cruzamentos, key=lambda x: (abs(x - spot), x), default=None)


def gamma_flip(
    items: Iterable[GammaInput],
    spot: float,
    rate: float,
    convention: GexConvention,
    method: FlipMethod = FlipMethod.SPOT_GRID,
    multiplier: float = 1.0,
    band: float = 0.20,
    steps: int = 200,
) -> float | None:
    """Preço em que o GEX troca de sinal; ``None`` quando não há cruzamento (nunca extrapola).

    ``SPOT_GRID``: o GEX total é recalculado (gamma reavaliado) em ``steps + 1`` spots uniformes de
    ``spot x (1 - band)`` a ``spot x (1 + band)``; o Flip é a interpolação linear do cruzamento
    mais perto do spot. ``CUMULATIVE_BY_STRIKE``: o GEX por strike, no spot, é acumulado em ordem
    de strike (strike sem GEX fica de fora); o Flip é a interpolação linear entre os dois strikes
    em que o acumulado troca de sinal, o cruzamento mais perto do spot.
    """
    if not (isfinite(band) and 0.0 < band < 1.0):
        raise InvalidDomainValueError(f"banda deve estar em (0, 1); recebido {band!r}")
    if steps < 1:
        raise InvalidDomainValueError(f"passos deve ser >= 1; recebido {steps!r}")
    itens = tuple(items)
    if method is FlipMethod.SPOT_GRID:
        grade = [spot * (1.0 - band + 2.0 * band * i / steps) for i in range(steps + 1)]
        pontos = [(s, total_gex(itens, s, rate, convention, multiplier)) for s in grade]
        return _cruzamento_mais_perto(pontos, spot)
    acumulado = 0.0
    pontos = []
    for strike in gex_by_strike(itens, spot, rate, convention, multiplier):
        if strike.total != 0.0:
            acumulado += strike.total
            pontos.append((strike.strike, acumulado))
    return _cruzamento_mais_perto(pontos, spot)
