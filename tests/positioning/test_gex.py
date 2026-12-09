"""GEX por série e por strike, Walls e Gamma Flip, contra a fórmula e contas feitas à mão."""

from datetime import date

import pytest

from options_engine.domain.kernel.black_scholes import bs_outputs
from options_engine.domain.model.enums import OptionType
from options_engine.domain.model.errors import InvalidDomainValueError
from options_engine.domain.positioning.gex import (
    FlipMethod,
    GammaInput,
    GexConvention,
    StrikeGex,
    call_wall,
    gamma_flip,
    gex_by_strike,
    put_wall,
    series_gex,
    total_gex,
)
from options_engine.domain.positioning.model import SeriesPosition
from tests._tolerances import ABS_REGRESSION_FLOOR, REL_REGRESSION, assert_close

VENCIMENTO = date(2026, 12, 18)
SPOT = 100.0
TAXA = 0.10
VOL = 0.30
ANOS = 0.25

PADRAO = GexConvention.DEALER_LONG_CALLS_SHORT_PUTS
TUDO_NEGATIVO = GexConvention.DEALER_SHORT_ALL


def _entrada(
    tipo: OptionType, strike: float, oi: int, vol: float = VOL, anos: float = ANOS
) -> GammaInput:
    posicao = SeriesPosition(f"{tipo.value}{strike}", tipo, strike, VENCIMENTO, oi)
    return GammaInput(posicao, vol, anos)


def _gamma(strike: float, spot: float = SPOT, vol: float = VOL, anos: float = ANOS) -> float:
    return bs_outputs(spot, strike, anos, TAXA, vol, 0.0, is_call=True).gamma


def _perto(atual: float, esperado: float) -> None:
    assert_close(atual, esperado, rel=REL_REGRESSION, abs_=ABS_REGRESSION_FLOOR)


# --- GammaInput ------------------------------------------------------------------------------


@pytest.mark.parametrize("vol", [0.0, -0.1, float("nan"), float("inf")])
def test_gamma_input_recusa_vol_invalida(vol: float) -> None:
    with pytest.raises(InvalidDomainValueError, match="vol"):
        _entrada(OptionType.CALL, 100.0, 10, vol=vol)


@pytest.mark.parametrize("anos", [-0.01, float("nan"), float("inf")])
def test_gamma_input_recusa_tempo_invalido(anos: float) -> None:
    with pytest.raises(InvalidDomainValueError, match="tempo"):
        _entrada(OptionType.CALL, 100.0, 10, anos=anos)


def test_gamma_input_aceita_tempo_zero() -> None:
    assert _entrada(OptionType.CALL, 100.0, 10, anos=0.0).years_to_expiry == 0.0


# --- GEX por série ---------------------------------------------------------------------------


def test_series_gex_bate_com_formula() -> None:
    """GEX da call = gamma do kernel x OI x S² x 0,01 (multiplicador 1)."""
    esperado = _gamma(100.0) * 500 * SPOT**2 * 0.01
    atual = series_gex(_entrada(OptionType.CALL, 100.0, 500), SPOT, TAXA, PADRAO)
    assert atual > 0.0
    _perto(atual, esperado)


def test_series_gex_usa_o_multiplicador() -> None:
    base = series_gex(_entrada(OptionType.CALL, 100.0, 500), SPOT, TAXA, PADRAO)
    dobro = series_gex(_entrada(OptionType.CALL, 100.0, 500), SPOT, TAXA, PADRAO, multiplier=2.0)
    _perto(dobro, 2.0 * base)


@pytest.mark.parametrize("multiplicador", [0.0, -1.0, float("nan"), float("inf")])
def test_series_gex_recusa_multiplicador_invalido(multiplicador: float) -> None:
    with pytest.raises(InvalidDomainValueError, match="multiplicador"):
        series_gex(
            _entrada(OptionType.CALL, 100.0, 500), SPOT, TAXA, PADRAO, multiplier=multiplicador
        )


def test_put_tem_sinal_oposto_na_convencao_padrao() -> None:
    """Call e put do mesmo strike têm o mesmo gamma: o GEX difere só no sinal."""
    call = series_gex(_entrada(OptionType.CALL, 95.0, 300), SPOT, TAXA, PADRAO)
    put = series_gex(_entrada(OptionType.PUT, 95.0, 300), SPOT, TAXA, PADRAO)
    assert call > 0.0
    assert put < 0.0
    _perto(put, -call)


def test_dealer_short_all_tudo_negativo() -> None:
    esperado = -_gamma(95.0) * 300 * SPOT**2 * 0.01
    call = series_gex(_entrada(OptionType.CALL, 95.0, 300), SPOT, TAXA, TUDO_NEGATIVO)
    put = series_gex(_entrada(OptionType.PUT, 95.0, 300), SPOT, TAXA, TUDO_NEGATIVO)
    _perto(call, esperado)
    _perto(put, esperado)


def test_series_gex_no_vencimento_tem_gamma_zero() -> None:
    assert series_gex(_entrada(OptionType.CALL, 100.0, 500, anos=0.0), SPOT, TAXA, PADRAO) == 0.0


def test_series_gex_oi_zero_e_zero() -> None:
    assert series_gex(_entrada(OptionType.CALL, 100.0, 0), SPOT, TAXA, PADRAO) == 0.0


# --- GEX por strike e total ------------------------------------------------------------------


def test_gex_by_strike_soma_por_strike_e_separa_call_e_put() -> None:
    itens = [
        _entrada(OptionType.CALL, 110.0, 200),
        _entrada(OptionType.PUT, 90.0, 100),
        _entrada(OptionType.CALL, 90.0, 40),
        _entrada(OptionType.CALL, 110.0, 50),
    ]
    resultado = gex_by_strike(itens, SPOT, TAXA, PADRAO)
    assert [s.strike for s in resultado] == [90.0, 110.0]
    fator = SPOT**2 * 0.01
    _perto(resultado[0].call_gex, _gamma(90.0) * 40 * fator)
    _perto(resultado[0].put_gex, -_gamma(90.0) * 100 * fator)
    _perto(resultado[0].total, _gamma(90.0) * (40 - 100) * fator)
    _perto(resultado[1].call_gex, _gamma(110.0) * 250 * fator)
    assert resultado[1].put_gex == 0.0


def test_gex_by_strike_ignora_strike_sem_oi() -> None:
    itens = [_entrada(OptionType.CALL, 110.0, 0), _entrada(OptionType.PUT, 90.0, 10)]
    assert [s.strike for s in gex_by_strike(itens, SPOT, TAXA, PADRAO)] == [90.0]


def test_gex_by_strike_vazio() -> None:
    assert gex_by_strike([], SPOT, TAXA, PADRAO) == ()
    assert total_gex([], SPOT, TAXA, PADRAO) == 0.0


def test_gex_by_strike_aceita_iterador() -> None:
    itens = iter([_entrada(OptionType.CALL, 110.0, 10)])
    assert len(gex_by_strike(itens, SPOT, TAXA, PADRAO)) == 1


def test_total_gex_e_a_soma_das_series() -> None:
    itens = [
        _entrada(OptionType.CALL, 110.0, 200),
        _entrada(OptionType.PUT, 90.0, 100),
        _entrada(OptionType.CALL, 100.0, 40),
    ]
    esperado = sum(series_gex(i, SPOT, TAXA, PADRAO) for i in itens)
    _perto(total_gex(itens, SPOT, TAXA, PADRAO), esperado)
    _perto(
        total_gex(itens, SPOT, TAXA, PADRAO),
        sum(s.total for s in gex_by_strike(itens, SPOT, TAXA, PADRAO)),
    )


def test_strike_gex_recusa_strike_invalido_e_gex_nao_finito() -> None:
    with pytest.raises(InvalidDomainValueError, match="strike"):
        StrikeGex(0.0, 1.0, 1.0)
    with pytest.raises(InvalidDomainValueError, match="GEX"):
        StrikeGex(10.0, float("nan"), 0.0)
    with pytest.raises(InvalidDomainValueError, match="GEX"):
        StrikeGex(10.0, 0.0, float("inf"))


# --- Walls -----------------------------------------------------------------------------------


def test_call_wall_maior_gex_de_calls_acima_do_spot() -> None:
    strikes = [
        StrikeGex(90.0, 900.0, 0.0),  # abaixo do spot: não vale, mesmo sendo o maior
        StrikeGex(100.0, 20.0, 0.0),  # no spot: vale
        StrikeGex(105.0, 30.0, -50.0),
        StrikeGex(110.0, 80.0, 0.0),
        StrikeGex(120.0, 10.0, 0.0),
    ]
    assert call_wall(strikes, SPOT) == 110.0


def test_put_wall_abaixo_do_spot() -> None:
    strikes = [
        StrikeGex(80.0, 0.0, -20.0),
        StrikeGex(90.0, 0.0, -70.0),
        StrikeGex(100.0, 0.0, -30.0),  # no spot: vale
        StrikeGex(110.0, 0.0, -900.0),  # acima do spot: não vale
    ]
    assert put_wall(strikes, SPOT) == 90.0


def test_wall_none_sem_lado() -> None:
    so_calls_acima = [StrikeGex(110.0, 50.0, 0.0)]
    so_puts_abaixo = [StrikeGex(90.0, 0.0, -50.0)]
    assert put_wall(so_calls_acima, SPOT) is None
    assert call_wall(so_puts_abaixo, SPOT) is None
    assert call_wall([], SPOT) is None
    assert put_wall([], SPOT) is None
    # Existe call, mas só abaixo do spot; existe put, mas só acima.
    assert call_wall([StrikeGex(90.0, 50.0, 0.0)], SPOT) is None
    assert put_wall([StrikeGex(110.0, 0.0, -50.0)], SPOT) is None


def test_wall_ignora_strike_com_gex_zero() -> None:
    strikes = [StrikeGex(110.0, 0.0, 0.0), StrikeGex(90.0, 0.0, 0.0)]
    assert call_wall(strikes, SPOT) is None
    assert put_wall(strikes, SPOT) is None


def test_wall_pela_magnitude_vale_para_a_outra_convencao() -> None:
    """Em DEALER_SHORT_ALL o GEX de calls é negativo: a Wall é o de maior módulo."""
    strikes = [StrikeGex(105.0, -30.0, 0.0), StrikeGex(110.0, -80.0, 0.0)]
    assert call_wall(strikes, SPOT) == 110.0
    strikes_put = [StrikeGex(90.0, 0.0, -70.0), StrikeGex(95.0, 0.0, -20.0)]
    assert put_wall(strikes_put, SPOT) == 90.0


def test_wall_empatada_fica_com_o_strike_mais_perto_do_spot() -> None:
    calls = [StrikeGex(120.0, 50.0, 0.0), StrikeGex(110.0, 50.0, 0.0)]
    puts = [StrikeGex(80.0, 0.0, -50.0), StrikeGex(90.0, 0.0, -50.0)]
    assert call_wall(calls, SPOT) == 110.0
    assert put_wall(puts, SPOT) == 90.0


def test_wall_em_gex_calculado_dos_dados() -> None:
    """Das séries até a Wall: a call de K=110 com OI alto domina as calls acima do spot."""
    itens = [
        _entrada(OptionType.CALL, 105.0, 100),
        _entrada(OptionType.CALL, 110.0, 400),
        _entrada(OptionType.PUT, 90.0, 300),
        _entrada(OptionType.PUT, 95.0, 50),
    ]
    por_strike = gex_by_strike(itens, SPOT, TAXA, PADRAO)
    assert call_wall(por_strike, SPOT) == 110.0
    assert put_wall(por_strike, SPOT) == 90.0


# --- Gamma Flip ------------------------------------------------------------------------------


def _put_pesada_e_call_pesada() -> list[GammaInput]:
    return [_entrada(OptionType.PUT, 90.0, 1000), _entrada(OptionType.CALL, 110.0, 1000)]


def test_flip_spot_grid_entre_put_wall_e_call_wall() -> None:
    itens = _put_pesada_e_call_pesada()
    flip = gamma_flip(itens, SPOT, TAXA, PADRAO)
    assert flip is not None
    assert 90.0 < flip < 110.0
    # O GEX total reavaliado no Flip é ~0 frente ao das pontas da faixa (interpolação linear).
    ponta = abs(total_gex(itens, SPOT * 0.8, TAXA, PADRAO))
    assert abs(total_gex(itens, flip, TAXA, PADRAO)) < 1e-4 * ponta
    # E o sinal troca de um lado para o outro do Flip.
    assert (
        total_gex(itens, flip - 0.5, TAXA, PADRAO)
        < 0.0
        < total_gex(itens, flip + 0.5, TAXA, PADRAO)
    )


def test_flip_spot_grid_pega_o_cruzamento_mais_perto_do_spot() -> None:
    """Com uma put pesada em K=125 o GEX volta a ficar negativo no alto: a faixa tem dois
    cruzamentos (perto de 98,9 e de 125,6) e vale o que está mais perto do spot."""
    itens = [*_put_pesada_e_call_pesada(), _entrada(OptionType.PUT, 125.0, 500)]
    perto_de_baixo = gamma_flip(itens, 100.0, TAXA, PADRAO, band=0.30)
    perto_de_cima = gamma_flip(itens, 118.0, TAXA, PADRAO, band=0.30)
    assert perto_de_baixo is not None
    assert perto_de_cima is not None
    assert perto_de_baixo < 100.0
    assert perto_de_cima > 120.0


def test_flip_spot_grid_respeita_a_faixa_e_a_grade() -> None:
    itens = _put_pesada_e_call_pesada()
    fino = gamma_flip(itens, SPOT, TAXA, PADRAO, steps=2000)
    grosso = gamma_flip(itens, SPOT, TAXA, PADRAO, steps=50)
    assert fino is not None
    assert grosso is not None
    assert abs(fino - grosso) < 0.01
    # O Flip fica perto de 96: a faixa de 3% (97 a 103) não o alcança, e não se extrapola.
    assert gamma_flip(itens, SPOT, TAXA, PADRAO, band=0.03) is None
    assert gamma_flip(itens, SPOT, TAXA, PADRAO, band=0.05) is not None


def test_flip_cumulativo_interpola_entre_strikes() -> None:
    """Put K=90 (GEX -a) e call K=110 (GEX +b), b > a: o acumulado vai de -a a b - a e o
    cruzamento fica em 90 + 20 x a / b."""
    itens = [_entrada(OptionType.PUT, 90.0, 100), _entrada(OptionType.CALL, 110.0, 400)]
    fator = SPOT**2 * 0.01
    a = _gamma(90.0) * 100 * fator
    b = _gamma(110.0) * 400 * fator
    assert b > a
    flip = gamma_flip(itens, SPOT, TAXA, PADRAO, method=FlipMethod.CUMULATIVE_BY_STRIKE)
    assert flip is not None
    _perto(flip, 90.0 + 20.0 * a / b)


def test_flip_cumulativo_pega_o_cruzamento_mais_perto_do_spot() -> None:
    """Acumulado -a, +, -, +: três cruzamentos; vale o mais perto do spot."""
    itens = [
        _entrada(OptionType.PUT, 80.0, 100),
        _entrada(OptionType.CALL, 90.0, 400),
        _entrada(OptionType.PUT, 100.0, 1000),
        _entrada(OptionType.CALL, 120.0, 5000),
    ]
    por_strike = gex_by_strike(itens, SPOT, TAXA, PADRAO)
    acumulado = 0.0
    cruzamentos: list[float] = []
    anterior: tuple[float, float] | None = None
    for s in por_strike:
        acumulado += s.total
        if anterior is not None and anterior[1] * acumulado < 0.0:
            x0, y0 = anterior
            cruzamentos.append(x0 + (0.0 - y0) * (s.strike - x0) / (acumulado - y0))
        anterior = (s.strike, acumulado)
    assert len(cruzamentos) == 3
    flip = gamma_flip(itens, SPOT, TAXA, PADRAO, method=FlipMethod.CUMULATIVE_BY_STRIKE)
    assert flip is not None
    _perto(flip, min(cruzamentos, key=lambda x: abs(x - SPOT)))


def test_flip_cumulativo_ignora_strike_sem_gex() -> None:
    """Strike sem OI, ou em que call e put se anulam, não vira ponta da interpolação."""
    base = [_entrada(OptionType.PUT, 90.0, 100), _entrada(OptionType.CALL, 110.0, 400)]
    sem_oi = [*base, _entrada(OptionType.CALL, 100.0, 0)]
    anulado = [*base, _entrada(OptionType.CALL, 100.0, 50), _entrada(OptionType.PUT, 100.0, 50)]
    metodo = FlipMethod.CUMULATIVE_BY_STRIKE
    esperado = gamma_flip(base, SPOT, TAXA, PADRAO, method=metodo)
    assert esperado is not None
    assert gamma_flip(sem_oi, SPOT, TAXA, PADRAO, method=metodo) == esperado
    assert gex_by_strike(anulado, SPOT, TAXA, PADRAO)[1].total == 0.0
    assert gamma_flip(anulado, SPOT, TAXA, PADRAO, method=metodo) == esperado


@pytest.mark.parametrize("metodo", list(FlipMethod))
def test_flip_none_sem_cruzamento(metodo: FlipMethod) -> None:
    """Só calls: o GEX é positivo em todo o domínio, não há o que cruzar."""
    itens = [_entrada(OptionType.CALL, 100.0, 300), _entrada(OptionType.CALL, 110.0, 200)]
    assert gamma_flip(itens, SPOT, TAXA, PADRAO, method=metodo) is None


@pytest.mark.parametrize("metodo", list(FlipMethod))
def test_flip_none_sem_itens(metodo: FlipMethod) -> None:
    assert gamma_flip([], SPOT, TAXA, PADRAO, method=metodo) is None


def test_flip_cumulativo_com_um_strike_so_nao_cruza() -> None:
    itens = [_entrada(OptionType.PUT, 90.0, 100)]
    assert gamma_flip(itens, SPOT, TAXA, PADRAO, method=FlipMethod.CUMULATIVE_BY_STRIKE) is None


def test_flip_dealer_short_all_nunca_cruza() -> None:
    """Na outra convenção todo GEX é negativo: sem cruzamento, Flip None (nunca extrapolado)."""
    itens = _put_pesada_e_call_pesada()
    assert gamma_flip(itens, SPOT, TAXA, TUDO_NEGATIVO) is None


@pytest.mark.parametrize("banda", [0.0, -0.1, 1.0, 1.5, float("nan")])
def test_flip_recusa_banda_invalida(banda: float) -> None:
    with pytest.raises(InvalidDomainValueError, match="banda"):
        gamma_flip(_put_pesada_e_call_pesada(), SPOT, TAXA, PADRAO, band=banda)


def test_flip_recusa_passos_invalidos() -> None:
    with pytest.raises(InvalidDomainValueError, match="passos"):
        gamma_flip(_put_pesada_e_call_pesada(), SPOT, TAXA, PADRAO, steps=0)
