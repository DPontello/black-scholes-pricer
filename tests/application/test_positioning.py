"""``PositioningService``: OI, Max Pain e GEX do arquivo de posições sobre a cadeia de fim de dia.

A cadeia é a PETR4 a 30 com vol implícita de 30% em todas as séries (``cadeia_exata``): o GEX
esperado se conta com ``GammaInput`` a 30% e as funções do domínio.
"""

from dataclasses import replace
from datetime import date

import pytest

from options_engine.adapters.outbound.b3_calendar import B3_UTC_OFFSET
from options_engine.application.ports.inbound import (
    OiChange,
    PositioningUseCase,
    PositioningView,
)
from options_engine.application.ports.outbound import PositionsSnapshot
from options_engine.application.use_cases.positioning import PositioningService
from options_engine.domain.model.chain import OptionChain, OptionQuote
from options_engine.domain.model.enums import OptionType
from options_engine.domain.model.errors import InvalidDomainValueError, UnderlyingUnavailableError
from options_engine.domain.positioning.gex import (
    FlipMethod,
    GammaInput,
    GexConvention,
    call_wall,
    gamma_flip,
    gex_by_strike,
    put_wall,
    total_gex,
)
from options_engine.domain.positioning.max_pain import max_pain
from options_engine.domain.positioning.model import SeriesPosition
from options_engine.domain.positioning.open_interest import oi_by_strike
from tests.application._mercado_falso import (
    CALENDARIO,
    CDI,
    NOVEMBRO,
    PREGAO,
    SPOT,
    MercadoFalso,
    tau,
)
from tests.application._posicoes_falsas import (
    SIGMA_EXATA,
    PosicoesFalsas,
    cadeia_exata,
    oi_padrao,
    posicoes_da_cadeia,
    snapshot,
)
from tests.book._cadeias import DEZEMBRO

RATE = CDI.as_continuous()
CADEIA = cadeia_exata()
TODAS = posicoes_da_cadeia(CADEIA)
DE_NOVEMBRO = tuple(p for p in TODAS if p.expiry == NOVEMBRO)
DE_DEZEMBRO = tuple(p for p in TODAS if p.expiry == DEZEMBRO)
PADRAO = GexConvention.DEALER_LONG_CALLS_SHORT_PUTS


class _SemCotahist(MercadoFalso):
    def get_chain(self, underlying_symbol: str) -> OptionChain:
        raise UnderlyingUnavailableError("PETR4: sem COTAHIST na biblioteca")


def _servico(
    dado: PositionsSnapshot | str | None = None,
    mercado: MercadoFalso | None = None,
    *,
    convention: GexConvention = PADRAO,
    flip_method: FlipMethod = FlipMethod.SPOT_GRID,
) -> PositioningService:
    posicoes = snapshot(TODAS) if dado is None else dado
    return PositioningService(
        PosicoesFalsas({"PETR4": posicoes}),
        MercadoFalso(chains={"PETR4": CADEIA}) if mercado is None else mercado,
        CALENDARIO,
        B3_UTC_OFFSET,
        convention=convention,
        flip_method=flip_method,
    )


def _ver(
    dado: PositionsSnapshot | str | None = None,
    expiry: date | None = None,
    **parametros: object,
) -> PositioningView:
    return _servico(dado, **parametros).positioning("PETR4", expiry)  # type: ignore[arg-type]  # justificativa: kwargs de teste


def _entradas(posicoes: tuple[SeriesPosition, ...]) -> list[GammaInput]:
    return [GammaInput(p, SIGMA_EXATA, tau(p.expiry)) for p in posicoes if p.open_interest > 0]


def _posicao(
    simbolo: str,
    tipo: OptionType,
    strike: float,
    oi: int,
    vencimento: date = NOVEMBRO,
) -> SeriesPosition:
    return SeriesPosition(simbolo, tipo, strike, vencimento, oi)


def test_cumpre_o_protocolo() -> None:
    assert isinstance(_servico(), PositioningUseCase)


# --- vencimento ---------------------------------------------------------------------------------


def test_vencimento_padrao_e_o_mais_proximo_com_oi() -> None:
    view = _ver()
    assert view.expiries == (NOVEMBRO, DEZEMBRO)
    assert view.expiry == NOVEMBRO
    assert (view.symbol, view.reason, view.warnings) == ("PETR4", None, ())
    assert (view.report_date, view.chain_session, view.spot) == (PREGAO, PREGAO, SPOT)
    assert [(s.strike, s.call_oi, s.put_oi) for s in view.oi_by_strike] == [
        (26.0, 2200, 1100),
        (28.0, 2600, 1300),
        (30.0, 3000, 1500),
        (32.0, 2600, 1300),
        (34.0, 2200, 1100),
    ]


def test_vencimento_sem_oi_nao_e_candidato() -> None:
    sem_novembro = posicoes_da_cadeia(
        CADEIA, lambda q: 0 if q.contract.terms.expiry == NOVEMBRO else oi_padrao(q)
    )
    view = _ver(snapshot(sem_novembro))
    assert (view.expiries, view.expiry) == ((DEZEMBRO,), DEZEMBRO)


def test_vencimento_pedido_vale_no_lugar_do_padrao() -> None:
    view = _ver(expiry=DEZEMBRO)
    assert (view.expiries, view.expiry) == ((NOVEMBRO, DEZEMBRO), DEZEMBRO)
    assert view.oi_by_strike == oi_by_strike(DE_DEZEMBRO)
    assert view.max_pain == max_pain(DE_DEZEMBRO)


def test_vencimento_pedido_sem_oi_e_erro_de_dominio_que_lista_os_disponiveis() -> None:
    with pytest.raises(InvalidDomainValueError) as erro:
        _ver(expiry=date(2026, 11, 20))
    assert "20/11/2026" in str(erro.value)
    assert "19/11/2026, 18/12/2026" in str(erro.value)


def test_serie_vencida_antes_do_pregao_do_arquivo_fica_fora_de_tudo() -> None:
    vencida = _posicao("PETRJ300", OptionType.CALL, 30.0, 9000, vencimento=date(2026, 10, 16))
    view = _ver(snapshot((vencida, *TODAS)))
    assert view.expiries == (NOVEMBRO, DEZEMBRO)
    assert view.gex is not None and view.gex.total == pytest.approx(
        total_gex(_entradas(TODAS), SPOT, RATE, PADRAO), rel=1e-9
    )


# --- sem posições -------------------------------------------------------------------------------


def test_sem_posicoes_traz_o_motivo_e_o_resto_vazio() -> None:
    view = _ver("sem arquivo de Posições em Aberto importado")
    assert view == PositioningView(
        symbol="PETR4",
        report_date=None,
        previous_date=None,
        chain_session=None,
        spot=None,
        reason="sem arquivo de Posições em Aberto importado",
        expiries=(),
        expiry=None,
        oi=None,
        oi_by_strike=(),
        max_pain=None,
        top_changes=(),
        gex=None,
        gex_reason=None,
        warnings=(),
    )


def test_vencimento_pedido_sem_posicoes_nao_e_erro_so_o_motivo() -> None:
    view = _ver("sem arquivo de Posições em Aberto importado", expiry=DEZEMBRO)
    assert view.reason == "sem arquivo de Posições em Aberto importado"


def test_so_oi_zero_diz_por_que_com_a_data_do_arquivo() -> None:
    view = _ver(snapshot(posicoes_da_cadeia(CADEIA, lambda _q: 0)))
    assert (
        view.reason == "PETR4: nenhuma série com OI no arquivo de Posições em Aberto de 23/10/2026"
    )
    assert (view.expiries, view.expiry, view.oi, view.gex) == ((), None, None, None)


# --- OI e Max Pain ------------------------------------------------------------------------------


def test_oi_do_vencimento_soma_calls_puts_e_as_colunas_de_cobertura() -> None:
    posicoes = posicoes_da_cadeia(CADEIA, covered=10, blocked=20, uncovered=30)
    oi = _ver(snapshot(posicoes)).oi
    assert oi is not None
    assert (oi.calls, oi.puts) == (12600, 6300)
    assert (oi.covered, oi.blocked, oi.uncovered) == (100, 200, 300)  # 10 séries em novembro


def test_colunas_de_cobertura_ausentes_ficam_none_e_parciais_somam_as_que_existem() -> None:
    oi = _ver().oi
    assert oi is not None and (oi.covered, oi.blocked, oi.uncovered) == (None, None, None)
    uma = replace(DE_NOVEMBRO[0], covered=7)
    parcial = _ver(snapshot((uma, *DE_NOVEMBRO[1:], *DE_DEZEMBRO))).oi
    assert parcial is not None
    assert (parcial.covered, parcial.blocked, parcial.uncovered) == (7, None, None)


def test_max_pain_e_oi_por_strike_sao_do_vencimento_escolhido() -> None:
    view = _ver()
    assert view.oi_by_strike == oi_by_strike(DE_NOVEMBRO)
    assert view.max_pain == max_pain(DE_NOVEMBRO)
    assert view.max_pain is not None and view.max_pain.strike in {26.0, 28.0, 30.0, 32.0, 34.0}


# --- GEX ----------------------------------------------------------------------------------------


def test_gex_total_soma_todos_os_vencimentos_e_por_strike_so_o_escolhido() -> None:
    view = _ver()
    assert view.gex is not None and view.gex_reason is None
    esperado_total = total_gex(_entradas(TODAS), SPOT, RATE, PADRAO)
    so_novembro = total_gex(_entradas(DE_NOVEMBRO), SPOT, RATE, PADRAO)
    assert view.gex.total == pytest.approx(esperado_total, rel=1e-9)
    assert view.gex.total != pytest.approx(so_novembro, rel=1e-3)
    esperado = gex_by_strike(_entradas(DE_NOVEMBRO), SPOT, RATE, PADRAO)
    assert [s.strike for s in view.gex.by_strike] == [s.strike for s in esperado]
    assert [s.call_gex for s in view.gex.by_strike] == pytest.approx(
        [s.call_gex for s in esperado], rel=1e-9
    )
    assert [s.put_gex for s in view.gex.by_strike] == pytest.approx(
        [s.put_gex for s in esperado], rel=1e-9
    )
    assert (view.gex.convention, view.gex.flip_method) == (PADRAO, FlipMethod.SPOT_GRID)


def test_walls_saem_do_gex_por_strike_do_vencimento_escolhido() -> None:
    gex = _ver(expiry=DEZEMBRO).gex
    assert gex is not None
    por_strike = gex_by_strike(_entradas(DE_DEZEMBRO), SPOT, RATE, PADRAO)
    assert gex.call_wall == call_wall(por_strike, SPOT)
    assert gex.put_wall == put_wall(por_strike, SPOT)
    assert gex.call_wall is not None and gex.call_wall >= SPOT
    assert gex.put_wall is not None and gex.put_wall <= SPOT


def test_flip_usa_todos_os_vencimentos() -> None:
    # Put pesada no strike baixo e call pesada no alto: o GEX total troca de sinal perto do spot.
    def oi(q: OptionQuote) -> int:
        termos = q.contract.terms
        pesada = (termos.option_type is OptionType.PUT and termos.strike == 26.0) or (
            termos.option_type is OptionType.CALL and termos.strike == 34.0
        )
        return 50_000 if pesada else 0

    posicoes = posicoes_da_cadeia(CADEIA, oi)
    gex = _ver(snapshot(posicoes)).gex
    assert gex is not None and gex.flip is not None
    assert 26.0 < gex.flip < 34.0
    assert gex.flip == pytest.approx(gamma_flip(_entradas(posicoes), SPOT, RATE, PADRAO), rel=1e-9)


def test_flip_none_quando_o_gex_nao_cruza_zero_na_faixa() -> None:
    gex = _ver(snapshot(tuple(p for p in TODAS if p.option_type is OptionType.CALL))).gex
    assert gex is not None and gex.flip is None  # só calls: GEX sempre positivo


def test_metodo_do_flip_e_parametro_e_volta_na_resposta() -> None:
    def oi(q: OptionQuote) -> int:
        termos = q.contract.terms
        pesada = (termos.option_type is OptionType.PUT and termos.strike == 26.0) or (
            termos.option_type is OptionType.CALL and termos.strike == 34.0
        )
        return 50_000 if pesada else 0

    posicoes = posicoes_da_cadeia(CADEIA, oi)
    gex = _ver(snapshot(posicoes), flip_method=FlipMethod.CUMULATIVE_BY_STRIKE).gex
    assert gex is not None and gex.flip_method is FlipMethod.CUMULATIVE_BY_STRIKE
    esperado = gamma_flip(
        _entradas(posicoes), SPOT, RATE, PADRAO, method=FlipMethod.CUMULATIVE_BY_STRIKE
    )
    assert gex.flip == pytest.approx(esperado, rel=1e-9)


def test_regime_estabilizador_com_gex_total_positivo() -> None:
    gex = _ver().gex  # calls com o dobro do OI das puts
    assert gex is not None and gex.total > 0.0 and gex.regime == "estabilizador"


def test_regime_amplificador_com_gex_total_negativo_ou_zero() -> None:
    mais_puts = posicoes_da_cadeia(
        CADEIA, lambda q: 3000 if q.contract.terms.option_type is OptionType.PUT else 1000
    )
    gex = _ver(snapshot(mais_puts)).gex
    assert gex is not None and gex.total < 0.0 and gex.regime == "amplificador"


def test_convencao_dealer_vendido_em_tudo_e_parametro() -> None:
    gex = _ver(convention=GexConvention.DEALER_SHORT_ALL).gex
    assert gex is not None
    assert gex.convention is GexConvention.DEALER_SHORT_ALL
    assert gex.total == pytest.approx(
        total_gex(_entradas(TODAS), SPOT, RATE, GexConvention.DEALER_SHORT_ALL), rel=1e-9
    )
    assert gex.total < 0.0 and gex.regime == "amplificador"


# --- pregão e cadeia ----------------------------------------------------------------------------


def test_pregao_da_cadeia_diferente_do_arquivo_nao_calcula_gex_e_cita_as_duas_datas() -> None:
    view = _ver(snapshot(TODAS, pregao=date(2026, 10, 22)))
    assert view.gex is None
    assert view.gex_reason is not None
    assert "22/10/2026" in view.gex_reason and "23/10/2026" in view.gex_reason
    # O OI e o Max Pain do arquivo saem do mesmo jeito; o spot de outro dia não acompanha.
    assert (view.report_date, view.chain_session, view.spot) == (
        date(2026, 10, 22),
        PREGAO,
        None,
    )
    assert view.oi is not None and view.max_pain is not None and view.oi_by_strike


def test_cadeia_indisponivel_deixa_o_gex_com_o_motivo_e_o_resto_de_pe() -> None:
    view = _ver(mercado=_SemCotahist())
    assert (view.gex, view.gex_reason) == (None, "PETR4: sem COTAHIST na biblioteca")
    assert (view.chain_session, view.spot) == (None, None)
    assert view.oi is not None and view.max_pain is not None and view.reason is None


def test_ativo_desconhecido_da_cadeia_tambem_vira_motivo_do_gex() -> None:
    view = _ver(mercado=MercadoFalso(chains={}))
    assert view.gex is None and view.gex_reason == "desconhecido: 'PETR4'"


# --- avisos -------------------------------------------------------------------------------------


def test_serie_sem_iv_fica_fora_do_gex_com_aviso_da_contagem() -> None:
    fora_do_smile = (
        _posicao("PETRK500", OptionType.CALL, 50.0, 700),  # strike acima de todos os do smile
        _posicao("PETRW200", OptionType.PUT, 20.0, 800),  # strike abaixo
    )
    view = _ver(snapshot((*TODAS, *fora_do_smile)))
    assert view.gex is not None
    assert view.gex.total == pytest.approx(
        total_gex(_entradas(TODAS), SPOT, RATE, PADRAO), rel=1e-9
    )
    assert view.warnings == (
        "GEX sem 2 de 22 séries: sem volatilidade implícita no smile do vencimento",
    )
    assert 50.0 in {s.strike for s in view.oi_by_strike}  # o OI da série segue no gráfico


def test_nenhuma_serie_com_iv_deixa_o_gex_sem_conta_e_com_o_motivo() -> None:
    sem_book = replace(CADEIA, quotes=tuple(replace(q, bid=None, ask=None) for q in CADEIA.quotes))
    view = _ver(mercado=MercadoFalso(chains={"PETR4": sem_book}))
    assert view.gex is None
    assert view.gex_reason == "sem GEX: nenhuma série com volatilidade implícita na cadeia"
    assert view.warnings == (
        "GEX sem 20 de 20 séries: sem volatilidade implícita no smile do vencimento",
    )
    assert view.oi is not None


def test_vencimento_fora_do_calendario_fica_fora_do_gex_com_aviso() -> None:
    longo = _posicao("PETRA300", OptionType.CALL, 30.0, 500, vencimento=date(2028, 1, 21))
    view = _ver(snapshot((*TODAS, longo)))
    assert view.gex is not None
    assert view.gex.total == pytest.approx(
        total_gex(_entradas(TODAS), SPOT, RATE, PADRAO), rel=1e-9
    )
    assert view.warnings == ("GEX sem 1 de 21 séries: vencimento fora do calendário de feriados",)
    assert date(2028, 1, 21) in view.expiries  # o OI do vencimento longo continua à escolha


def test_motivos_da_leitura_do_arquivo_viram_avisos_antes_dos_do_gex() -> None:
    fora = (_posicao("PETRK500", OptionType.CALL, 50.0, 700),)
    view = _ver(snapshot((*TODAS, *fora), motivos=("séries fora do cadastro: 3",)))
    assert view.warnings == (
        "séries fora do cadastro: 3",
        "GEX sem 1 de 21 séries: sem volatilidade implícita no smile do vencimento",
    )


# --- maiores variações de OI --------------------------------------------------------------------


def _variacoes() -> PositionsSnapshot:
    hoje = (
        _posicao("PETRK300", OptionType.CALL, 30.0, 150),
        _posicao("PETRW300", OptionType.PUT, 30.0, 100),
        _posicao("PETRK320", OptionType.CALL, 32.0, 10),  # série nova
        _posicao("PETRK330", OptionType.CALL, 33.0, 60),  # não mudou
        _posicao("PETRL300", OptionType.CALL, 30.0, 999, vencimento=DEZEMBRO),  # outro vencimento
    )
    ontem = (
        _posicao("PETRK300", OptionType.CALL, 30.0, 100),
        _posicao("PETRW300", OptionType.PUT, 30.0, 300),
        _posicao("PETRK340", OptionType.CALL, 34.0, 40),  # saiu do arquivo
        _posicao("PETRK330", OptionType.CALL, 33.0, 60),
        _posicao("PETRL300", OptionType.CALL, 30.0, 1, vencimento=DEZEMBRO),
    )
    return snapshot(hoje, anterior=ontem, pregao_anterior=date(2026, 10, 22))


def test_maiores_variacoes_ordenadas_por_variacao_absoluta_so_do_vencimento() -> None:
    view = _ver(_variacoes())
    assert view.previous_date == date(2026, 10, 22)
    assert view.top_changes == (
        OiChange("PETRW300", OptionType.PUT, 30.0, NOVEMBRO, 100, -200),
        OiChange("PETRK300", OptionType.CALL, 30.0, NOVEMBRO, 150, 50),
        OiChange("PETRK340", OptionType.CALL, 34.0, NOVEMBRO, 0, -40),
        OiChange("PETRK320", OptionType.CALL, 32.0, NOVEMBRO, 10, 10),
    )


def test_maiores_variacoes_do_vencimento_pedido() -> None:
    view = _ver(_variacoes(), expiry=DEZEMBRO)
    assert view.top_changes == (OiChange("PETRL300", OptionType.CALL, 30.0, DEZEMBRO, 999, 998),)


def test_variacao_zero_nao_entra_e_o_empate_fica_com_o_ticker_menor() -> None:
    hoje = tuple(
        _posicao(f"PETRK{300 + i}", OptionType.CALL, 30.0 + i / 10, 100 + 10 * (i % 3))
        for i in range(12)
    )
    ontem = tuple(_posicao(p.symbol, OptionType.CALL, p.strike, 100) for p in hoje)
    view = _ver(snapshot(hoje, anterior=ontem, pregao_anterior=date(2026, 10, 22)))
    # Os 12 têm variação 0, 10 ou 20; os de 0 não contam: ficam os 8 de 10 e de 20.
    assert [(c.symbol, c.change) for c in view.top_changes] == [
        ("PETRK302", 20),
        ("PETRK305", 20),
        ("PETRK308", 20),
        ("PETRK311", 20),
        ("PETRK301", 10),
        ("PETRK304", 10),
        ("PETRK307", 10),
        ("PETRK310", 10),
    ]


def test_dez_maiores_variacoes_no_maximo() -> None:
    hoje = tuple(
        _posicao(f"PETRK{300 + i}", OptionType.CALL, 30.0 + i / 10, 200 + i) for i in range(14)
    )
    ontem = tuple(_posicao(p.symbol, OptionType.CALL, p.strike, 100) for p in hoje)
    view = _ver(snapshot(hoje, anterior=ontem, pregao_anterior=date(2026, 10, 22)))
    assert len(view.top_changes) == 10
    assert [c.change for c in view.top_changes] == [
        113,
        112,
        111,
        110,
        109,
        108,
        107,
        106,
        105,
        104,
    ]


def test_sem_arquivo_anterior_nao_ha_variacoes() -> None:
    view = _ver()
    assert (view.previous_date, view.top_changes) == (None, ())
