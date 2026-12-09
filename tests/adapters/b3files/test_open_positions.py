"""Arquivo de Posições em Aberto — leitura tolerante e ligação das séries ao cadastro."""

from datetime import date
from pathlib import Path

import pytest

from options_engine.adapters.outbound.b3files.open_positions import (
    OpenPositionRow,
    has_open_positions_header,
    load_open_positions,
    option_positions,
)
from options_engine.adapters.outbound.cotahist.errors import OpenPositionsFileError
from options_engine.adapters.outbound.cotahist.instruments import InstrumentInfo
from options_engine.domain.model.enums import ExerciseStyle, OptionType
from options_engine.domain.positioning.model import SeriesPosition
from tests.adapters.b3files._posicoes import CABECALHO, arquivo_posicoes, linha_posicao

_DIA = date(2026, 12, 8)
_VENCIMENTO = date(2026, 12, 18)


def _gravar(tmp_path: Path, texto: str, encoding: str = "utf-8-sig") -> Path:
    caminho = tmp_path / "DerivativesOpenPositionFile_20261208_1.csv"
    caminho.write_bytes(texto.encode(encoding))
    return caminho


def _linha(
    simbolo: str,
    oi: int | None = None,
    total: int | None = None,
    **resto: int | None,
) -> OpenPositionRow:
    return OpenPositionRow(
        _DIA,
        simbolo,
        oi,
        resto.get("covered"),
        resto.get("blocked"),
        resto.get("uncovered"),
        total,
    )


def _opcao(
    simbolo: str,
    tipo: OptionType | None = OptionType.CALL,
    strike: float | None = 30.0,
    vencimento: date | None = _VENCIMENTO,
    objeto: str | None = "PETR4",
) -> InstrumentInfo:
    return InstrumentInfo(
        simbolo,
        ExerciseStyle.AMERICAN,
        objeto,
        option_type=tipo,
        strike=strike,
        expiry=vencimento,
    )


def _cadastro(*infos: InstrumentInfo) -> dict[str, InstrumentInfo]:
    return {i.symbol: i for i in infos}


# --- cabeçalho ----------------------------------------------------------------------------------


def test_cabecalho_de_posicoes_e_reconhecido_com_preambulo_virgula_e_bom() -> None:
    assert has_open_positions_header(CABECALHO + "\r\n")
    assert has_open_positions_header("Posições em Aberto\r\nData;2026-12-08\r\n" + CABECALHO)
    assert has_open_positions_header(CABECALHO.replace(";", ","))
    assert has_open_positions_header("﻿" + CABECALHO)


@pytest.mark.parametrize(
    "texto",
    [
        "",
        "TckrSymb;OptnStyle\r\nPETRK300;AMER\r\n",  # cadastro
        "RptDt;TckrSymb;Asst;OptnStyle\r\n",  # cadastro com data: sem TtlPos
        "RptDt;TckrSymb;TtlBlckdPos\r\n",  # TtlBlckdPos não é TtlPos
        "RptDt;TckrSymb;OpnIntrst\r\n",
    ],
)
def test_cabecalho_que_nao_e_de_posicoes_nao_e_reconhecido(texto: str) -> None:
    assert not has_open_positions_header(texto)


# --- leitura ------------------------------------------------------------------------------------


def test_le_ponto_e_virgula_com_preambulo_e_cp1252(tmp_path: Path) -> None:
    texto = arquivo_posicoes(
        [
            linha_posicao("PETRL300", oi="1500", coberta="1000", travada="200", descoberta="300"),
            linha_posicao("PETRX280", data="2026-12-08", total="40"),
        ],
        preambulo=["Posições em Aberto — arquivo sintético", "Gerado em;2026-12-08"],
    )
    linhas = load_open_positions(_gravar(tmp_path, texto, encoding="cp1252"))
    assert linhas == (
        OpenPositionRow(_DIA, "PETRL300", 1500, 1000, 200, 300, None),
        OpenPositionRow(_DIA, "PETRX280", None, None, None, None, 40),
    )


def test_le_virgula_e_data_dia_mes_ano(tmp_path: Path) -> None:
    texto = arquivo_posicoes(
        [linha_posicao("PETRL300", data="08/12/2026", oi="10", separador=",")], separador=","
    )
    assert load_open_positions(_gravar(tmp_path, texto)) == (
        OpenPositionRow(_DIA, "PETRL300", 10, None, None, None, None),
    )


@pytest.mark.parametrize(
    ("bruto", "esperado"),
    [
        ("1500", 1500),
        ("1.500", 1500),  # ponto de milhar
        ("1.234.567", 1234567),
        ("1500,0", 1500),  # vírgula decimal sem fração
        ("1.500,00", 1500),
        ("1500.0", 1500),
        (" 20 ", 20),
        ("0", 0),
        ("", None),
        ("abc", None),
        ("12,5", None),  # fração: não é quantidade de opções
        ("-5", None),  # quantidade negativa: ilegível, nunca vira número
        ("nan", None),
        ("inf", None),
        ("1e3", None),  # notação científica não é quantidade
        ("1e999999999", None),
    ],
)
def test_inteiros_tolerantes_e_ilegivel_vira_none(
    tmp_path: Path, bruto: str, esperado: int | None
) -> None:
    caminho = _gravar(tmp_path, arquivo_posicoes([linha_posicao("PETRL300", oi=bruto)]))
    (linha,) = load_open_positions(caminho)
    assert linha.open_interest == esperado


def test_linhas_sem_ticker_ou_com_data_ilegivel_sao_ignoradas(tmp_path: Path) -> None:
    texto = arquivo_posicoes(
        [
            "",
            "solta",
            linha_posicao("", oi="5"),
            linha_posicao("PETRX280", data="amanhã", oi="5"),
            linha_posicao("PETRL300", oi="7"),
        ]
    )
    assert [r.symbol for r in load_open_positions(_gravar(tmp_path, texto))] == ["PETRL300"]


def test_colunas_opcionais_ausentes_viram_none(tmp_path: Path) -> None:
    caminho = _gravar(tmp_path, "RptDt;TckrSymb;TtlPos\r\n2026-12-08;PETRL300;25\r\n")
    assert load_open_positions(caminho) == (
        OpenPositionRow(_DIA, "PETRL300", None, None, None, None, 25),
    )


def test_sem_cabecalho_reconhecivel(tmp_path: Path) -> None:
    caminho = _gravar(tmp_path, "TckrSymb;OptnStyle\r\nPETRK300;AMER\r\n")
    with pytest.raises(OpenPositionsFileError, match="TtlPos"):
        load_open_positions(caminho)


def test_cabecalho_sem_linhas_e_erro_de_arquivo(tmp_path: Path) -> None:
    caminho = _gravar(tmp_path, arquivo_posicoes([]))
    with pytest.raises(OpenPositionsFileError, match="nenhuma linha"):
        load_open_positions(caminho)


def test_arquivo_ausente_e_erro_de_arquivo(tmp_path: Path) -> None:
    with pytest.raises(OpenPositionsFileError, match="não foi possível ler"):
        load_open_positions(tmp_path / "nao_existe.csv")


def test_encoding_irreconhecivel(tmp_path: Path) -> None:
    caminho = tmp_path / "ruim.csv"
    caminho.write_bytes(CABECALHO.encode() + b"\r\n\x81\x8d\x8f\x90\x9d;PETRL300")
    with pytest.raises(OpenPositionsFileError, match="encoding"):
        load_open_positions(caminho)


# --- ligação ao cadastro ------------------------------------------------------------------------


def test_quantidade_vem_do_opnintrst_e_cai_no_ttlpos_quando_vazio() -> None:
    cadastro = _cadastro(
        _opcao("PETRL300"), _opcao("PETRX280", OptionType.PUT, 28.0), _opcao("PETRL320", strike=32)
    )
    linhas = (
        _linha("PETRL300", oi=1500, total=9999, covered=1000, blocked=200, uncovered=300),
        _linha("PETRX280", total=40),  # OpnIntrst vazio: vale o TtlPos
        _linha("PETRL320", oi=0, total=25),  # OpnIntrst 0: também cai no TtlPos
    )
    posicoes, motivos = option_positions(linhas, cadastro, "PETR4")
    assert motivos == ()
    assert posicoes == (
        SeriesPosition("PETRX280", OptionType.PUT, 28.0, _VENCIMENTO, 40),
        SeriesPosition("PETRL300", OptionType.CALL, 30.0, _VENCIMENTO, 1500, 1000, 200, 300),
        SeriesPosition("PETRL320", OptionType.CALL, 32.0, _VENCIMENTO, 25),
    )


def test_lado_que_o_arquivo_nao_traz_fica_none_nunca_zero() -> None:
    cadastro = _cadastro(_opcao("PETRL300"))
    (posicao,), _ = option_positions((_linha("PETRL300", oi=10, uncovered=4),), cadastro, "PETR4")
    assert (posicao.covered, posicao.blocked, posicao.uncovered) == (None, None, 4)


def test_oi_zero_explicito_sem_ttlpos_e_zero_e_sem_nenhum_dos_dois_fica_fora() -> None:
    cadastro = _cadastro(_opcao("PETRL300"), _opcao("PETRL320", strike=32))
    posicoes, motivos = option_positions(
        (_linha("PETRL300", oi=0), _linha("PETRL320")), cadastro, "PETR4"
    )
    assert [(p.symbol, p.open_interest) for p in posicoes] == [("PETRL300", 0)]
    assert motivos == ("séries sem quantidade no arquivo: 1",)


def test_serie_fora_do_cadastro_vai_para_os_motivos_sem_derrubar_a_leitura() -> None:
    cadastro = _cadastro(_opcao("PETRL300"))
    linhas = (_linha("PETRL300", oi=10), _linha("PETRL999", oi=5), _linha("DOLZ26", oi=3))
    posicoes, motivos = option_positions(linhas, cadastro, "PETR4")
    assert [p.symbol for p in posicoes] == ["PETRL300"]
    assert motivos == ("séries fora do cadastro: 2",)


def test_so_as_series_do_ativo_pedido_e_o_resto_nao_vira_motivo() -> None:
    cadastro = _cadastro(
        _opcao("PETRL300"),
        _opcao("PETRL350", objeto="PETR3"),
        _opcao("VALEL600", strike=60, objeto="VALE3"),
        InstrumentInfo("PETR4", None, None),  # ação: sem ativo-objeto
    )
    linhas = (
        _linha("PETRL300", oi=10),
        _linha("PETRL350", oi=20),
        _linha("VALEL600", oi=30),
        _linha("PETR4", oi=40),
    )
    posicoes, motivos = option_positions(linhas, cadastro, "PETR4")
    assert [p.symbol for p in posicoes] == ["PETRL300"]
    assert motivos == ()


@pytest.mark.parametrize(
    "info",
    [
        _opcao("PETRL300", tipo=None),
        _opcao("PETRL300", strike=None),
        _opcao("PETRL300", vencimento=None),
    ],
)
def test_serie_sem_tipo_strike_ou_vencimento_no_cadastro_vai_para_os_motivos(
    info: InstrumentInfo,
) -> None:
    posicoes, motivos = option_positions((_linha("PETRL300", oi=10),), _cadastro(info), "PETR4")
    assert posicoes == ()
    assert motivos == ("séries sem tipo, strike ou vencimento no cadastro: 1",)


def test_ticker_repetido_identico_vale_um_e_divergente_fica_fora_com_motivo() -> None:
    cadastro = _cadastro(_opcao("PETRL300"), _opcao("PETRL320", strike=32))
    linhas = (
        _linha("PETRL300", oi=10),
        _linha("PETRL300", oi=10),
        _linha("PETRL320", oi=10),
        _linha("PETRL320", oi=11),
    )
    posicoes, motivos = option_positions(linhas, cadastro, "PETR4")
    assert [(p.symbol, p.open_interest) for p in posicoes] == [("PETRL300", 10)]
    assert motivos == ("séries repetidas com quantidades divergentes: 1",)


def test_varios_motivos_saem_juntos_e_o_resultado_vem_ordenado() -> None:
    cadastro = _cadastro(
        _opcao("PETRL320", strike=32),
        _opcao("PETRL300"),
        _opcao("PETRM300", vencimento=date(2027, 1, 15)),
        _opcao("PETRL340", strike=None),
    )
    linhas = (
        _linha("PETRM300", oi=1),
        _linha("PETRL320", oi=2),
        _linha("PETRL300", oi=3),
        _linha("PETRL340", oi=4),
        _linha("PETRZ999", oi=5),
    )
    posicoes, motivos = option_positions(linhas, cadastro, "PETR4")
    assert [p.symbol for p in posicoes] == ["PETRL300", "PETRL320", "PETRM300"]
    assert motivos == (
        "séries fora do cadastro: 1",
        "séries sem tipo, strike ou vencimento no cadastro: 1",
    )


def test_leitura_de_ponta_a_ponta_do_csv_ate_a_posicao(tmp_path: Path) -> None:
    texto = arquivo_posicoes(
        [linha_posicao("PETRL300", oi="1.500"), linha_posicao("XXXXL1", oi="9")]
    )
    linhas = load_open_positions(_gravar(tmp_path, texto))
    posicoes, motivos = option_positions(linhas, _cadastro(_opcao("PETRL300")), "PETR4")
    assert [(p.symbol, p.open_interest) for p in posicoes] == [("PETRL300", 1500)]
    assert motivos == ("séries fora do cadastro: 1",)
