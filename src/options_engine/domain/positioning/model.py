"""Posição em aberto de uma série de opção (Camada 2): o que o arquivo da B3 informa, já ligado ao
cadastro (tipo, strike e vencimento).

Lado ou quantidade que o arquivo não traz é ``None``, nunca ``0`` inventado.
"""

from dataclasses import dataclass
from datetime import date
from math import isfinite

from options_engine.domain.model.enums import OptionType
from options_engine.domain.model.errors import InvalidDomainValueError

__all__ = ["SeriesPosition"]


@dataclass(frozen=True, slots=True)
class SeriesPosition:
    """Quantidade em aberto de uma série, em opções (cada uma vale 1 ação).

    ``covered``, ``blocked`` e ``uncovered`` são a posição coberta, travada e descoberta quando o
    arquivo as informa; ``None`` quando a coluna veio vazia.
    """

    symbol: str
    option_type: OptionType
    strike: float
    expiry: date
    open_interest: int
    covered: int | None = None
    blocked: int | None = None
    uncovered: int | None = None

    def __post_init__(self) -> None:
        if not (isfinite(self.strike) and self.strike > 0.0):
            raise InvalidDomainValueError(f"strike deve ser finito e > 0; recebido {self.strike!r}")
        for nome, valor in (
            ("open_interest", self.open_interest),
            ("covered", self.covered),
            ("blocked", self.blocked),
            ("uncovered", self.uncovered),
        ):
            if valor is not None and valor < 0:
                raise InvalidDomainValueError(f"{nome} deve ser >= 0; recebido {valor!r}")
