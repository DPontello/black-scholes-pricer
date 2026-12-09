"""API de posicionamento: ``GET /api/mercado/posicionamento/{ativo}`` e o contrato JSON da tela."""

from collections.abc import Collection, Sequence
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient

from options_engine.adapters.inbound.web.app import create_app
from options_engine.adapters.inbound.web.market import router_mercado
from options_engine.adapters.outbound.b3_calendar import B3_UTC_OFFSET
from options_engine.adapters.outbound.clock import FixedClock
from options_engine.application.ports.inbound import (
    ChainView,
    MarketStatus,
    PositioningUseCase,
    WatchRow,
)
from options_engine.application.ports.outbound import PositionsSnapshot
from options_engine.application.use_cases.positioning import PositioningService
from options_engine.application.use_cases.profiles import ProfileService
from options_engine.domain.model.enums import OptionType
from options_engine.domain.positioning.gex import FlipMethod, GexConvention
from options_engine.domain.positioning.model import SeriesPosition
from tests.application._fakes import FakeProfileRepository
from tests.application._mercado_falso import CALENDARIO, NOVEMBRO, PREGAO, MercadoFalso
from tests.application._posicoes_falsas import (
    PosicoesFalsas,
    cadeia_exata,
    posicoes_da_cadeia,
    snapshot,
)
from tests.book._cadeias import DEZEMBRO

AGORA = datetime(2026, 10, 28, 15, 0, tzinfo=UTC)
CADEIA = cadeia_exata()
TODAS = posicoes_da_cadeia(CADEIA, covered=10, blocked=20, uncovered=30)

CHAVES = {
    "ativo",
    "pregao_posicoes",
    "pregao_anterior",
    "pregao_cadeia",
    "spot",
    "motivo",
    "vencimentos",
    "vencimento",
    "oi",
    "oi_por_strike",
    "max_pain",
    "maiores_variacoes",
    "gex",
    "gex_motivo",
    "avisos",
}


class _SemMercado:
    """``MarketViewUseCase`` que a rota de posicionamento não toca."""

    def follow(
        self,
        watchlist: Sequence[str],
        chain_symbol: str | None,
        expiries: Collection[date] | None = None,
        *,
        portfolio_underlyings: Sequence[str] = (),
        portfolio_series: Sequence[str] = (),
    ) -> None:
        raise NotImplementedError

    def quotes(self, watchlist: Sequence[str]) -> tuple[WatchRow, ...]:
        raise NotImplementedError

    def chain(self, symbol: str, expiries: Collection[date] | None = None) -> ChainView:
        raise NotImplementedError

    def status(self) -> MarketStatus:
        raise NotImplementedError


def _servico(dado: PositionsSnapshot | str | None = None) -> PositioningService:
    return PositioningService(
        PosicoesFalsas({"PETR4": snapshot(TODAS) if dado is None else dado}),
        MercadoFalso(chains={"PETR4": CADEIA}),
        CALENDARIO,
        B3_UTC_OFFSET,
    )


def _cliente(dado: PositionsSnapshot | str | None = None, *, com_rota: bool = True) -> TestClient:
    perfis = ProfileService(FakeProfileRepository(), FixedClock(AGORA), "PC-TESTE")
    posicionamento: PositioningUseCase | None = _servico(dado) if com_rota else None
    return TestClient(
        create_app([router_mercado(_SemMercado(), perfis, positioning=posicionamento)])
    )


def _posicao(simbolo: str, strike: float, oi: int) -> SeriesPosition:
    return SeriesPosition(simbolo, OptionType.CALL, strike, NOVEMBRO, oi)


def test_contrato_completo_do_primeiro_vencimento() -> None:
    r = _cliente().get("/api/mercado/posicionamento/petr4")
    assert r.status_code == 200
    corpo = r.json()
    assert set(corpo) == CHAVES
    assert (corpo["ativo"], corpo["pregao_posicoes"], corpo["pregao_cadeia"]) == (
        "PETR4",
        PREGAO.isoformat(),
        PREGAO.isoformat(),
    )
    assert (corpo["pregao_anterior"], corpo["spot"], corpo["motivo"]) == (None, 30.0, None)
    assert corpo["vencimentos"] == [NOVEMBRO.isoformat(), DEZEMBRO.isoformat()]
    assert corpo["vencimento"] == NOVEMBRO.isoformat()
    assert corpo["oi"] == {
        "calls": 12600,
        "puts": 6300,
        "cobertas": 100,
        "travadas": 200,
        "descobertas": 300,
    }
    assert corpo["oi_por_strike"][0] == {"strike": 26.0, "calls": 2200, "puts": 1100}
    assert len(corpo["oi_por_strike"]) == 5
    assert corpo["maiores_variacoes"] == []
    assert (corpo["gex_motivo"], corpo["avisos"]) == (None, [])


def test_max_pain_com_a_zona_e_o_pagamento_por_preco() -> None:
    max_pain = _cliente().get("/api/mercado/posicionamento/PETR4").json()["max_pain"]
    assert set(max_pain) == {"strike", "zona", "pagamento"}
    assert max_pain["strike"] in max_pain["zona"]
    assert [p["preco"] for p in max_pain["pagamento"]] == [26.0, 28.0, 30.0, 32.0, 34.0]
    assert all(set(p) == {"preco", "valor"} for p in max_pain["pagamento"])


def test_gex_com_os_rotulos_da_convencao_e_do_metodo_do_flip() -> None:
    gex = _cliente().get("/api/mercado/posicionamento/PETR4").json()["gex"]
    assert set(gex) == {
        "total",
        "convencao",
        "regime",
        "por_strike",
        "call_wall",
        "put_wall",
        "flip",
        "metodo_flip",
    }
    assert gex["convencao"] == GexConvention.DEALER_LONG_CALLS_SHORT_PUTS.value
    assert gex["convencao"] == "dealer_comprado_calls_vendido_puts"
    assert gex["metodo_flip"] == FlipMethod.SPOT_GRID.value == "grade_de_spots"
    assert gex["regime"] == "estabilizador" and gex["total"] > 0.0
    assert [s["strike"] for s in gex["por_strike"]] == [26.0, 28.0, 30.0, 32.0, 34.0]
    primeiro = gex["por_strike"][0]
    assert set(primeiro) == {"strike", "calls", "puts", "total"}
    assert primeiro["total"] == pytest.approx(primeiro["calls"] + primeiro["puts"])
    assert gex["call_wall"] >= 30.0 >= gex["put_wall"]
    assert gex["flip"] is None  # calls com o dobro do OI: o GEX não cruza zero na faixa


def test_vencimento_pela_query_e_o_dos_dados() -> None:
    corpo = _cliente().get("/api/mercado/posicionamento/PETR4?vencimento=2026-12-18").json()
    assert corpo["vencimento"] == DEZEMBRO.isoformat()
    assert corpo["vencimentos"] == [NOVEMBRO.isoformat(), DEZEMBRO.isoformat()]


def test_vencimento_sem_posicoes_e_422_com_o_erro_de_dominio() -> None:
    r = _cliente().get("/api/mercado/posicionamento/PETR4?vencimento=2026-11-20")
    assert r.status_code == 422
    assert r.json()["erro"] == "InvalidDomainValueError"
    assert "20/11/2026" in r.json()["mensagem"]


def test_vencimento_que_nao_e_data_e_requisicao_invalida() -> None:
    r = _cliente().get("/api/mercado/posicionamento/PETR4?vencimento=amanha")
    assert (r.status_code, r.json()["erro"]) == (422, "RequisicaoInvalida")
    assert "vencimento" in r.json()["mensagem"]


def test_ticker_invalido_e_422() -> None:
    r = _cliente().get("/api/mercado/posicionamento/PE%20TR4")
    assert (r.status_code, r.json()["erro"]) == (422, "InvalidDomainValueError")


def test_sem_posicoes_so_o_motivo_e_o_resto_vazio() -> None:
    r = _cliente("sem arquivo de Posições em Aberto importado").get(
        "/api/mercado/posicionamento/PETR4"
    )
    corpo = r.json()
    assert (r.status_code, set(corpo)) == (200, CHAVES)
    assert corpo["motivo"] == "sem arquivo de Posições em Aberto importado"
    for chave in ("pregao_posicoes", "pregao_anterior", "pregao_cadeia", "spot"):
        assert corpo[chave] is None
    for chave in ("vencimento", "oi", "max_pain", "gex", "gex_motivo"):
        assert corpo[chave] is None
    for chave in ("vencimentos", "oi_por_strike", "maiores_variacoes", "avisos"):
        assert corpo[chave] == []


def test_pregao_da_cadeia_diferente_traz_o_gex_motivo_sem_o_gex() -> None:
    r = _cliente(snapshot(TODAS, pregao=date(2026, 10, 22))).get(
        "/api/mercado/posicionamento/PETR4"
    )
    corpo = r.json()
    assert corpo["gex"] is None
    assert "22/10/2026" in corpo["gex_motivo"] and "23/10/2026" in corpo["gex_motivo"]
    assert (corpo["pregao_posicoes"], corpo["pregao_cadeia"]) == ("2026-10-22", "2026-10-23")
    assert corpo["spot"] is None and corpo["oi"] is not None


def test_maiores_variacoes_e_avisos_no_contrato() -> None:
    hoje = (_posicao("PETRK300", 30.0, 150), _posicao("PETRK500", 50.0, 10))  # a 2ª sem IV
    ontem = (_posicao("PETRK300", 30.0, 100),)
    dado = snapshot(
        hoje,
        anterior=ontem,
        pregao_anterior=date(2026, 10, 22),
        motivos=("séries fora do cadastro: 2",),
    )
    corpo = _cliente(dado).get("/api/mercado/posicionamento/PETR4").json()
    assert corpo["pregao_anterior"] == "2026-10-22"
    assert corpo["maiores_variacoes"] == [
        {
            "ticker": "PETRK300",
            "tipo": "call",
            "strike": 30.0,
            "vencimento": NOVEMBRO.isoformat(),
            "oi": 150,
            "variacao": 50,
        },
        {
            "ticker": "PETRK500",
            "tipo": "call",
            "strike": 50.0,
            "vencimento": NOVEMBRO.isoformat(),
            "oi": 10,
            "variacao": 10,
        },
    ]
    assert corpo["avisos"] == [
        "séries fora do cadastro: 2",
        "GEX sem 1 de 2 séries: sem volatilidade implícita no smile do vencimento",
    ]


def test_sem_o_servico_a_rota_nao_existe() -> None:
    r = _cliente(com_rota=False).get("/api/mercado/posicionamento/PETR4")
    assert r.status_code == 404
