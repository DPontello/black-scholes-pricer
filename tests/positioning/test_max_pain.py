"""Max Pain e zona de strikes empatados, contra contas feitas à mão."""

from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from options_engine.domain.model.enums import OptionType
from options_engine.domain.model.errors import InvalidDomainValueError
from options_engine.domain.positioning.max_pain import MaxPain, max_pain
from options_engine.domain.positioning.model import SeriesPosition

VENCIMENTO = date(2026, 12, 18)


def _call(strike: float, oi: int) -> SeriesPosition:
    return SeriesPosition(f"C{strike}", OptionType.CALL, strike, VENCIMENTO, oi)


def _put(strike: float, oi: int) -> SeriesPosition:
    return SeriesPosition(f"P{strike}", OptionType.PUT, strike, VENCIMENTO, oi)


def test_max_pain_caso_a_mao() -> None:
    """Calls K=10 (OI 100) e K=12 (OI 300); puts K=8 (OI 200) e K=10 (OI 100).

    P=8: só a put K=10 paga 100 x 2 = 200. P=10: ninguém paga, 0.
    P=12: só a call K=10 paga 100 x 2 = 200.
    """
    resultado = max_pain([_call(10.0, 100), _call(12.0, 300), _put(8.0, 200), _put(10.0, 100)])
    assert resultado == MaxPain(
        strike=10.0,
        zone=(10.0,),
        payout_by_price=((8.0, 200.0), (10.0, 0.0), (12.0, 200.0)),
    )


def test_max_pain_zona_empatada() -> None:
    """Call K=10 e put K=20 com o mesmo OI: P=10 paga 100 x 10 na put e P=20, 100 x 10 na call."""
    resultado = max_pain([_call(10.0, 100), _put(20.0, 100)])
    assert resultado is not None
    assert resultado.zone == (10.0, 20.0)
    assert resultado.strike == 10.0
    assert resultado.payout_by_price == ((10.0, 1000.0), (20.0, 1000.0))


def test_max_pain_so_calls() -> None:
    """Só calls (K=10 OI 100 e K=12 OI 50): P=10 não paga nada, P=12 paga 100 x 2."""
    resultado = max_pain([_call(10.0, 100), _call(12.0, 50)])
    assert resultado is not None
    assert resultado.strike == 10.0
    assert resultado.zone == (10.0,)
    assert resultado.payout_by_price == ((10.0, 0.0), (12.0, 200.0))


def test_max_pain_so_puts() -> None:
    """Só puts (K=10 OI 100 e K=12 OI 50): P=12 não paga nada, P=10 paga 50 x 2."""
    resultado = max_pain([_put(10.0, 100), _put(12.0, 50)])
    assert resultado is not None
    assert resultado.strike == 12.0
    assert resultado.zone == (12.0,)
    assert resultado.payout_by_price == ((10.0, 100.0), (12.0, 0.0))


def test_max_pain_sem_oi_e_none() -> None:
    assert max_pain([]) is None
    assert max_pain([_call(10.0, 0), _put(10.0, 0)]) is None


def test_max_pain_strike_sem_oi_nao_e_candidato() -> None:
    """K=11 tem OI zero: não é preço candidato (a série dele nem pagaria nada)."""
    resultado = max_pain([_call(10.0, 100), _call(11.0, 0), _put(12.0, 100)])
    assert resultado is not None
    assert [p for p, _ in resultado.payout_by_price] == [10.0, 12.0]


def test_max_pain_aceita_iterador() -> None:
    resultado = max_pain(iter([_call(10.0, 100)]))
    assert resultado is not None
    assert resultado.strike == 10.0


def test_max_pain_com_um_so_strike_paga_zero() -> None:
    resultado = max_pain([_call(10.0, 100), _put(10.0, 70)])
    assert resultado == MaxPain(strike=10.0, zone=(10.0,), payout_by_price=((10.0, 0.0),))


def test_max_pain_recusa_zona_vazia_e_strike_fora_da_zona() -> None:
    with pytest.raises(InvalidDomainValueError, match="zona"):
        MaxPain(strike=10.0, zone=(), payout_by_price=())
    with pytest.raises(InvalidDomainValueError, match="zona"):
        MaxPain(strike=11.0, zone=(10.0,), payout_by_price=((10.0, 0.0),))


_STRIKES = st.sampled_from([8.0, 9.0, 10.0, 11.0, 12.0, 13.0])
_POSICOES = st.lists(
    st.tuples(st.sampled_from(list(OptionType)), _STRIKES, st.integers(0, 1000)),
    min_size=1,
    max_size=12,
)


@given(_POSICOES)
def test_max_pain_minimiza_o_pagamento_total_entre_os_strikes_com_oi(
    sorteio: list[tuple[OptionType, float, int]],
) -> None:
    """Contra a conta direta, série a série: o strike devolvido paga o mínimo e a zona tem
    todos os candidatos que empatam com ele."""
    posicoes = [
        SeriesPosition(f"S{i}", tipo, strike, VENCIMENTO, oi)
        for i, (tipo, strike, oi) in enumerate(sorteio)
    ]

    def pagamento(preco: float) -> float:
        total = 0.0
        for p in posicoes:
            if p.option_type is OptionType.CALL:
                total += p.open_interest * max(preco - p.strike, 0.0)
            else:
                total += p.open_interest * max(p.strike - preco, 0.0)
        return total

    candidatos = sorted({p.strike for p in posicoes if p.open_interest > 0})
    resultado = max_pain(posicoes)
    if not candidatos:
        assert resultado is None
        return
    assert resultado is not None
    minimo = min(pagamento(c) for c in candidatos)
    assert pagamento(resultado.strike) == minimo
    assert resultado.zone == tuple(c for c in candidatos if pagamento(c) == minimo)
    assert resultado.strike in resultado.zone
    assert resultado.payout_by_price == tuple((c, pagamento(c)) for c in candidatos)
