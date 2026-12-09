"""Posições do ``PositioningService`` sobre a cadeia larga: PETR4 a 30, vol implícita de 30%.

A cadeia sai com bid = ask = preço de Black-Scholes exato (a de ``cadeia_larga`` arredonda para o
centavo), então a IV de cada série volta 30% e o GEX esperado se conta com a vol conhecida.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import date

from options_engine.application.ports.outbound import PositionsSnapshot
from options_engine.domain.model.chain import OptionChain, OptionQuote
from options_engine.domain.model.enums import OptionType
from options_engine.domain.positioning.model import SeriesPosition
from tests.application._mercado_falso import PREGAO, preco_bs
from tests.book._cadeias import cadeia_larga

__all__ = [
    "SIGMA_EXATA",
    "PosicoesFalsas",
    "cadeia_exata",
    "oi_padrao",
    "posicoes_da_cadeia",
    "snapshot",
]

SIGMA_EXATA = 0.30
_ATM = 30.0


@dataclass
class PosicoesFalsas:
    """``OpenPositionsPort`` em memória: o snapshot (ou o motivo) de cada ativo."""

    por_ativo: dict[str, PositionsSnapshot | str] = field(default_factory=dict)
    consultas: list[str] = field(default_factory=list)

    def latest(self, underlying: str) -> PositionsSnapshot | str:
        self.consultas.append(underlying)
        return self.por_ativo.get(underlying, f"{underlying}: nenhuma série em aberto")


def _exata(quote: OptionQuote) -> OptionQuote:
    termos = quote.contract.terms
    preco = preco_bs(termos.strike, termos.option_type, termos.expiry)
    return replace(quote, bid=preco, ask=preco, last=preco)


def cadeia_exata() -> OptionChain:
    """Novembro e dezembro, strikes de 26 a 34, cada série ao preço exato de vol 30%."""
    base = cadeia_larga()
    return replace(base, quotes=tuple(_exata(q) for q in base.quotes))


def oi_padrao(quote: OptionQuote) -> int:
    """Calls com o dobro do OI das puts, e menos OI quanto mais longe do dinheiro (30)."""
    termos = quote.contract.terms
    base = 1500 - 100 * round(abs(termos.strike - _ATM))
    return base * 2 if termos.option_type is OptionType.CALL else base


def posicoes_da_cadeia(
    chain: OptionChain,
    oi: Callable[[OptionQuote], int] = oi_padrao,
    vencimentos: frozenset[date] | None = None,
    **colunas: int | None,
) -> tuple[SeriesPosition, ...]:
    """Uma posição por série da cadeia (nos ``vencimentos``, se dados), com ``oi`` de OI."""
    posicoes = []
    for quote in chain.quotes:
        termos = quote.contract.terms
        if vencimentos is not None and termos.expiry not in vencimentos:
            continue
        posicoes.append(
            SeriesPosition(
                quote.contract.symbol,
                termos.option_type,
                termos.strike,
                termos.expiry,
                oi(quote),
                **colunas,
            )
        )
    return tuple(posicoes)


def snapshot(
    posicoes: tuple[SeriesPosition, ...],
    *,
    pregao: date = PREGAO,
    anterior: tuple[SeriesPosition, ...] = (),
    pregao_anterior: date | None = None,
    motivos: tuple[str, ...] = (),
) -> PositionsSnapshot:
    return PositionsSnapshot(pregao, posicoes, pregao_anterior, anterior, motivos)
