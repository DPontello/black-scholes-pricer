"""OI somado por strike e variação de OI entre dois arquivos (Camada 2, spec §1)."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite

from options_engine.domain.model.enums import OptionType
from options_engine.domain.model.errors import InvalidDomainValueError
from options_engine.domain.positioning.model import SeriesPosition

__all__ = ["StrikeOI", "oi_by_strike", "oi_change"]


@dataclass(frozen=True, slots=True)
class StrikeOI:
    """OI de calls e de puts de um strike, somado entre as séries."""

    strike: float
    call_oi: int
    put_oi: int

    def __post_init__(self) -> None:
        if not (isfinite(self.strike) and self.strike > 0.0):
            raise InvalidDomainValueError(f"strike deve ser finito e > 0; recebido {self.strike!r}")
        if self.call_oi < 0 or self.put_oi < 0:
            raise InvalidDomainValueError(
                f"OI deve ser >= 0; recebido {self.call_oi!r} e {self.put_oi!r}"
            )

    @property
    def total(self) -> int:
        return self.call_oi + self.put_oi


def oi_by_strike(positions: Iterable[SeriesPosition]) -> tuple[StrikeOI, ...]:
    """Soma o OI por strike (calls e puts à parte), em ordem crescente de strike."""
    calls: defaultdict[float, int] = defaultdict(int)
    puts: defaultdict[float, int] = defaultdict(int)
    for posicao in positions:
        lado = calls if posicao.option_type is OptionType.CALL else puts
        lado[posicao.strike] += posicao.open_interest
    return tuple(
        StrikeOI(strike, calls[strike], puts[strike])
        for strike in sorted(calls.keys() | puts.keys())
    )


def oi_change(
    today: Iterable[SeriesPosition], previous: Iterable[SeriesPosition]
) -> dict[str, int]:
    """Variação do OI por símbolo, ``hoje - ontem``; série só de um lado conta 0 no outro."""
    hoje = {p.symbol: p.open_interest for p in today}
    ontem = {p.symbol: p.open_interest for p in previous}
    return {s: hoje.get(s, 0) - ontem.get(s, 0) for s in (*hoje, *ontem)}
