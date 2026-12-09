"""Tarefas 2.2 e 2.3: a perna vendida mais perto do dinheiro, o risco e o sinal de vol."""

import pytest

from options_engine.domain.analytics.volatility import VolRegime, vol_context
from options_engine.domain.book.model import ShortLegRisk, VolSignal
from options_engine.domain.book.scan import LegRisk, nearest_short_leg, std_devs_to, vol_signal
from options_engine.domain.model.enums import Side
from options_engine.domain.model.errors import InvalidDomainValueError


def _perna(
    simbolo: str, strike: float, lado: Side, prob: float = 0.2, vol: float = 0.30
) -> LegRisk:
    return LegRisk(simbolo, strike, lado, prob, vol)


def test_escolhe_a_vendida_com_o_strike_mais_perto_do_spot() -> None:
    pernas = [
        _perna("PETRW260", 26.0, Side.BUY),
        _perna("PETRW280", 28.0, Side.SELL, prob=0.21, vol=0.31),
        _perna("PETRK340", 34.0, Side.SELL, prob=0.12, vol=0.28),
    ]
    # |ln(28/30)| = 0,069 < |ln(34/30)| = 0,125: a put vendida é a primeira a ser exercida.
    risco = nearest_short_leg(pernas, spot=30.0, business_days=21)
    assert risco == ShortLegRisk("PETRW280", 0.21, std_devs_to(28.0, 30.0, 0.31, 21))
    assert risco is not None and risco.std_devs == pytest.approx(0.7710, abs=1e-4)


def test_sem_perna_vendida_nao_tem_risco_de_exercicio() -> None:
    assert (
        nearest_short_leg([_perna("PETRK300", 30.0, Side.BUY)], spot=30.0, business_days=21) is None
    )


def test_mesma_distancia_em_reais_vale_a_distancia_em_log() -> None:
    pernas = [_perna("PETRW270", 27.0, Side.SELL), _perna("PETRK330", 33.0, Side.SELL)]
    # As duas a R$ 3,00 do spot, mas |ln(33/30)| = 0,095 < |ln(27/30)| = 0,105: a call está mais
    # perto em desvios-padrão.
    risco = nearest_short_leg(pernas, spot=30.0, business_days=21)
    assert risco is not None and risco.symbol == "PETRK330"


@pytest.mark.parametrize(
    ("prob", "dp"), [(-0.1, 1.0), (1.1, 1.0), (0.5, -1.0), (0.5, float("nan"))]
)
def test_risco_incoerente_e_recusado(prob: float, dp: float) -> None:
    with pytest.raises(InvalidDomainValueError):
        ShortLegRisk("PETRW280", prob, dp)


# --- tarefa 2.3: a razão IV da série ÷ HV 21 e o selo do regime do ativo ---------------------

ALTA = vol_context("PETR4", 0.40, 0.25, [])
NEUTRA = vol_context("PETR4", 0.30, 0.30, [])


def _com_iv(
    simbolo: str, strike: float, lado: Side, iv: float | None, vol: float = 0.30
) -> LegRisk:
    return LegRisk(simbolo, strike, lado, 0.2, vol, implied_vol=iv)


def test_sinal_usa_a_iv_propria_da_vendida_mais_perto_contra_a_hv21() -> None:
    pernas = [
        _com_iv("PETRW280", 28.0, Side.SELL, 0.35),
        _com_iv("PETRK340", 34.0, Side.SELL, 0.28),
    ]
    sinal = vol_signal(pernas, 30.0, ALTA)
    assert sinal == VolSignal("PETRW280", 0.35, False, ALTA.hv21, VolRegime.ALTA)
    assert sinal is not None and sinal.ratio == pytest.approx(0.35 / 0.25)


def test_sem_vendida_vale_a_comprada_mais_perto() -> None:
    pernas = [_com_iv("PETRW260", 26.0, Side.BUY, 0.33), _com_iv("PETRW290", 29.0, Side.BUY, 0.31)]
    sinal = vol_signal(pernas, 30.0, NEUTRA)
    assert sinal is not None and (sinal.symbol, sinal.regime) == ("PETRW290", VolRegime.NEUTRA)


def test_sem_iv_propria_vale_a_do_smile_e_fica_marcado() -> None:
    sinal = vol_signal([_com_iv("PETRW280", 28.0, Side.SELL, None, vol=0.32)], 30.0, ALTA)
    assert sinal is not None and (sinal.implied_vol, sinal.from_smile) == (0.32, True)


def test_sem_contexto_de_vol_nao_ha_sinal() -> None:
    assert vol_signal([_com_iv("PETRW280", 28.0, Side.SELL, 0.35)], 30.0, None) is None


@pytest.mark.parametrize(("iv", "hv"), [(0.0, 0.3), (0.3, 0.0), (float("inf"), 0.3)])
def test_sinal_incoerente_e_recusado(iv: float, hv: float) -> None:
    with pytest.raises(InvalidDomainValueError):
        VolSignal("PETRW280", iv, False, hv, VolRegime.ALTA)
