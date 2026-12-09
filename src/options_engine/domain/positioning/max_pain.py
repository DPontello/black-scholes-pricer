"""Max Pain (Camada 2, spec §3.1): o preço de vencimento que minimiza o que os titulares recebem.

Determinístico e sem premissa de sinal: só usa o OI e o strike de cada série. Quem chama passa as
séries de UM vencimento; a função não filtra por data.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from math import isclose

from options_engine.domain.model.errors import InvalidDomainValueError
from options_engine.domain.positioning.model import SeriesPosition
from options_engine.domain.positioning.open_interest import oi_by_strike

__all__ = ["MaxPain", "max_pain"]

_REL_TIE = 1e-12


@dataclass(frozen=True, slots=True)
class MaxPain:
    """``strike`` é o Max Pain; ``zone``, todos os strikes que empatam no pagamento mínimo;
    ``payout_by_price``, o pagamento total em cada preço candidato (strike, pagamento)."""

    strike: float
    zone: tuple[float, ...]
    payout_by_price: tuple[tuple[float, float], ...]

    def __post_init__(self) -> None:
        if self.strike not in self.zone:
            raise InvalidDomainValueError(
                f"o Max Pain {self.strike!r} deve estar na zona {self.zone!r}"
            )


def max_pain(positions: Iterable[SeriesPosition]) -> MaxPain | None:
    """Max Pain das séries; ``None`` quando nenhuma tem OI.

    Os preços candidatos são os strikes com OI > 0. ``zone`` junta os que empatam com o mínimo
    (tolerância relativa de 1e-12) e ``strike`` é o do meio da zona, o menor quando o número de
    strikes é par.
    """
    por_strike = oi_by_strike(positions)
    candidatos = [s for s in por_strike if s.total > 0]
    if not candidatos:
        return None
    pagamentos = tuple(
        (
            preco.strike,
            sum(
                s.call_oi * max(preco.strike - s.strike, 0.0)
                + s.put_oi * max(s.strike - preco.strike, 0.0)
                for s in por_strike
            ),
        )
        for preco in candidatos
    )
    minimo = min(pagamento for _, pagamento in pagamentos)
    zona = tuple(
        preco for preco, pagamento in pagamentos if isclose(pagamento, minimo, rel_tol=_REL_TIE)
    )
    return MaxPain(zona[(len(zona) - 1) // 2], zona, pagamentos)
