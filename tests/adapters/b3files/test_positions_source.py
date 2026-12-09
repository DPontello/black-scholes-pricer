"""``LibraryOpenPositions``: o último arquivo de posições e o anterior, ligados ao cadastro."""

from collections.abc import Iterable
from datetime import date
from pathlib import Path

from options_engine.adapters.outbound.b3files.library import B3FileLibrary, ImportedFile
from options_engine.adapters.outbound.b3files.loaded import LibraryLoader
from options_engine.adapters.outbound.b3files.positions_source import LibraryOpenPositions
from options_engine.application.ports.outbound import OpenPositionsPort, PositionsSnapshot
from options_engine.domain.model.enums import OptionType
from options_engine.domain.positioning.model import SeriesPosition
from tests.adapters._mercado import biblioteca, relogio
from tests.adapters.b3files._posicoes import arquivo_posicoes, linha_posicao

_VENCIMENTO = date(2026, 12, 18)
_CADASTRO = "\r\n".join(
    [
        "TckrSymb;Asst;XprtnDt;ExrcPric;OptnStyle;OptnTp;UndrlygTckrSymb1;AllcnRndLot",
        "BOVAL160;BOVA11;2026-12-18;160.00;EURO;CALL;BOVA11;1",
        "BOVAL165;BOVA11;2026-12-18;165.00;EURO;CALL;BOVA11;1",
        "BOVAX160;BOVA11;2026-12-18;160.00;EURO;PUT;BOVA11;1",
        "BOVAK170;BOVA11;2026-11-19;170.00;EURO;CALL;BOVA11;1",
        "PETRL300;PETR4;2026-12-18;30.00;AMER;CALL;PETR4;100",
    ]
).encode("utf-8-sig")


def _arquivo(dia: str, **oi: str) -> bytes:
    """Arquivo de posições de ``dia`` com o OI de cada ticker dado (``**oi``)."""
    return arquivo_posicoes(
        linha_posicao(simbolo, data=dia, oi=valor, coberta="1", travada="2", descoberta="3")
        for simbolo, valor in oi.items()
    ).encode("utf-8-sig")


def _biblioteca(raiz: Path, *, com_cadastro: bool = True) -> B3FileLibrary:
    return biblioteca(
        raiz / "mercado", cadastro=_CADASTRO, com_cotahist=False, com_cadastro=com_cadastro
    )


def _fonte(lib: B3FileLibrary) -> LibraryOpenPositions:
    return LibraryOpenPositions(lib, LibraryLoader(lib))


def _snapshot(resultado: PositionsSnapshot | str) -> PositionsSnapshot:
    assert isinstance(resultado, PositionsSnapshot), resultado
    return resultado


def _simbolos(posicoes: Iterable[SeriesPosition]) -> list[str]:
    return [p.symbol for p in posicoes]


def test_cumpre_a_porta(tmp_path: Path) -> None:
    assert isinstance(_fonte(_biblioteca(tmp_path)), OpenPositionsPort)


def test_sem_arquivo_de_posicoes_diz_por_que(tmp_path: Path) -> None:
    assert _fonte(_biblioteca(tmp_path)).latest("BOVA11") == (
        "sem arquivo de Posições em Aberto importado"
    )


def test_sem_cadastro_diz_por_que(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path, com_cadastro=False)
    lib.import_file(
        "DerivativesOpenPositionFile_20261208_1.csv", _arquivo("2026-12-08", BOVAL160="1")
    )
    assert _fonte(lib).latest("BOVA11") == "sem Cadastro de Instrumentos importado"


def test_ultimo_arquivo_ligado_ao_cadastro_com_as_colunas_de_cobertura(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    lib.import_file(
        "DerivativesOpenPositionFile_20261208_1.csv",
        _arquivo("2026-12-08", BOVAL165="300", BOVAL160="100", BOVAX160="50", PETRL300="9"),
    )
    snapshot = _snapshot(_fonte(lib).latest("BOVA11"))
    assert snapshot.report_date == date(2026, 12, 8)
    assert snapshot.positions == (
        SeriesPosition("BOVAL160", OptionType.CALL, 160.0, _VENCIMENTO, 100, 1, 2, 3),
        SeriesPosition("BOVAX160", OptionType.PUT, 160.0, _VENCIMENTO, 50, 1, 2, 3),
        SeriesPosition("BOVAL165", OptionType.CALL, 165.0, _VENCIMENTO, 300, 1, 2, 3),
    )
    assert (snapshot.previous_date, snapshot.previous, snapshot.reasons) == (None, (), ())


def test_arquivo_anterior_traz_a_data_e_as_series_dele(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    lib.import_file("A.csv", _arquivo("2026-12-03", BOVAL160="10"))
    lib.import_file("C.csv", _arquivo("2026-12-07", BOVAL160="80", BOVAL165="20"))
    lib.import_file("B.csv", _arquivo("2026-12-08", BOVAL160="100"))
    snapshot = _snapshot(_fonte(lib).latest("BOVA11"))
    assert snapshot.report_date == date(2026, 12, 8)
    assert (snapshot.previous_date, _simbolos(snapshot.previous)) == (
        date(2026, 12, 7),
        ["BOVAL160", "BOVAL165"],
    )
    assert [p.open_interest for p in snapshot.previous] == [80, 20]


def test_arquivo_da_mesma_data_nao_e_o_anterior(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    lib.import_file("A.csv", _arquivo("2026-12-04", BOVAL160="10"))
    lib.import_file("B.csv", _arquivo("2026-12-08", BOVAL160="100"))
    lib.import_file("C.csv", _arquivo("2026-12-08", BOVAL160="100"))
    snapshot = _snapshot(_fonte(lib).latest("BOVA11"))
    assert snapshot.previous_date == date(2026, 12, 4)


def test_arquivo_com_varias_datas_usa_so_as_linhas_do_pregao_mais_novo(tmp_path: Path) -> None:
    texto = arquivo_posicoes(
        [
            linha_posicao("BOVAL160", data="2026-12-07", oi="10"),
            linha_posicao("BOVAL160", data="2026-12-08", oi="100"),
        ]
    )
    lib = _biblioteca(tmp_path)
    lib.import_file("juntos.csv", texto.encode("utf-8-sig"))
    snapshot = _snapshot(_fonte(lib).latest("BOVA11"))
    assert snapshot.report_date == date(2026, 12, 8)
    assert [p.open_interest for p in snapshot.positions] == [100]  # não vira "série repetida"


def test_serie_vencida_antes_do_pregao_do_arquivo_fica_fora(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    lib.import_file("A.csv", _arquivo("2026-12-07", BOVAK170="40", BOVAL160="10"))
    lib.import_file("B.csv", _arquivo("2026-12-08", BOVAK170="50", BOVAL160="100"))
    snapshot = _snapshot(_fonte(lib).latest("BOVA11"))
    assert _simbolos(snapshot.positions) == ["BOVAL160"]  # BOVAK170 venceu em 19/11
    assert _simbolos(snapshot.previous) == ["BOVAL160"]


def test_motivos_das_linhas_descartadas_vao_no_snapshot(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    lib.import_file(
        "B.csv", _arquivo("2026-12-08", BOVAL160="100", BOVAL999="7", BOVAX999="3")
    )  # as duas últimas não estão no cadastro
    snapshot = _snapshot(_fonte(lib).latest("BOVA11"))
    assert snapshot.reasons == ("séries fora do cadastro: 2",)


def test_ativo_sem_serie_no_arquivo_devolve_o_motivo(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    lib.import_file("B.csv", _arquivo("2026-12-08", PETRL300="9"))
    motivo = _fonte(lib).latest("BOVA11")
    assert (
        motivo == "BOVA11: nenhuma série em aberto no arquivo de Posições em Aberto de 08/12/2026"
    )


def test_ativo_so_com_series_vencidas_devolve_o_motivo_com_o_que_ficou_fora(
    tmp_path: Path,
) -> None:
    lib = _biblioteca(tmp_path)
    lib.import_file("B.csv", _arquivo("2026-12-08", BOVAK170="50", BOVAL999="7"))
    motivo = _fonte(lib).latest("BOVA11")
    assert motivo == (
        "BOVA11: nenhuma série em aberto no arquivo de Posições em Aberto de 08/12/2026"
        " (séries fora do cadastro: 1)"
    )


def test_anterior_sem_serie_do_ativo_nao_serve_de_comparacao(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    lib.import_file("A.csv", _arquivo("2026-12-07", PETRL300="9"))
    lib.import_file("B.csv", _arquivo("2026-12-08", BOVAL160="100"))
    snapshot = _snapshot(_fonte(lib).latest("BOVA11"))
    assert (snapshot.previous_date, snapshot.previous) == (None, ())
    assert snapshot.reasons == ("arquivo de 07/12/2026 sem séries de BOVA11: sem comparação",)


def test_arquivo_mais_recente_que_nao_abre_vira_motivo_e_nao_excecao(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    guardado = lib.import_file("B.csv", _arquivo("2026-12-08", BOVAL160="100"))
    guardado.path.write_bytes(b"isto nao e um arquivo de posicoes")
    motivo = _fonte(lib).latest("BOVA11")
    assert isinstance(motivo, str)
    assert motivo.startswith("arquivo de Posições em Aberto ilegível: ")
    assert "B.csv" in motivo


def test_arquivo_anterior_que_nao_abre_vira_aviso_e_o_ultimo_segue(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    antigo = lib.import_file("A.csv", _arquivo("2026-12-07", BOVAL160="10"))
    lib.import_file("B.csv", _arquivo("2026-12-08", BOVAL160="100"))
    antigo.path.write_bytes(b"isto nao e um arquivo de posicoes")
    snapshot = _snapshot(_fonte(lib).latest("BOVA11"))
    assert snapshot.report_date == date(2026, 12, 8)
    assert (snapshot.previous_date, snapshot.previous) == (None, ())
    (aviso,) = snapshot.reasons
    assert aviso.startswith("arquivo anterior de Posições em Aberto ilegível: ")
    assert "A.csv" in aviso


def test_indice_da_biblioteca_ilegivel_vira_motivo(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    (tmp_path / "mercado" / "biblioteca.json").write_text("{ não é json", encoding="utf-8")
    motivo = _fonte(lib).latest("BOVA11")
    assert isinstance(motivo, str)
    assert motivo.startswith("biblioteca de arquivos da B3 ilegível: ")


def test_biblioteca_que_falha_ao_escolher_o_arquivo_vira_motivo(tmp_path: Path) -> None:
    class _Instavel(B3FileLibrary):
        def latest_positions(self) -> ImportedFile | None:
            raise OSError("pasta fora do ar")

    lib = _biblioteca(tmp_path)
    lib.import_file("B.csv", _arquivo("2026-12-08", BOVAL160="100"))
    instavel = _Instavel(tmp_path / "mercado", relogio())
    motivo = LibraryOpenPositions(instavel, LibraryLoader(instavel)).latest("BOVA11")
    assert motivo == "biblioteca de arquivos da B3 ilegível: pasta fora do ar"


def test_so_rele_quando_a_biblioteca_muda(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    guardado = lib.import_file("A.csv", _arquivo("2026-12-07", BOVAL160="10"))
    fonte = _fonte(lib)
    primeiro = _snapshot(fonte.latest("BOVA11"))
    assert fonte.latest("BOVA11") is primeiro  # a mesma foto: nada foi relido

    guardado.path.write_bytes(b"estragado depois de lido")  # a biblioteca não mudou
    assert fonte.latest("BOVA11") is primeiro

    lib.import_file("B.csv", _arquivo("2026-12-08", BOVAL160="100"))  # agora mudou: relê tudo
    depois = _snapshot(fonte.latest("BOVA11"))
    assert depois is not primeiro
    assert (depois.report_date, depois.previous_date) == (date(2026, 12, 8), None)
    assert depois.reasons[0].startswith("arquivo anterior de Posições em Aberto ilegível: ")


def test_arquivo_ilegivel_nao_e_relido_a_cada_consulta(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    guardado = lib.import_file("B.csv", _arquivo("2026-12-08", BOVAL160="100"))
    guardado.path.write_bytes(b"isto nao e um arquivo de posicoes")
    fonte = _fonte(lib)
    motivo = fonte.latest("BOVA11")
    guardado.path.write_bytes(_arquivo("2026-12-08", BOVAL160="100"))  # consertado, sem reimportar
    assert fonte.latest("BOVA11") == motivo


def test_cadastro_novo_refaz_a_ligacao_das_series(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    lib.import_file("B.csv", _arquivo("2026-12-08", BOVAL160="100", BOVAL170="5"))
    fonte = _fonte(lib)
    assert _simbolos(_snapshot(fonte.latest("BOVA11")).positions) == ["BOVAL160"]
    cadastro = _CADASTRO + b"\r\nBOVAL170;BOVA11;2026-12-18;170.00;EURO;CALL;BOVA11;1"
    lib.import_file("InstrumentsConsolidatedFile_20261208_1.csv", cadastro)
    assert _simbolos(_snapshot(fonte.latest("BOVA11")).positions) == ["BOVAL160", "BOVAL170"]


def test_ativos_diferentes_leem_o_mesmo_arquivo_com_resultados_proprios(tmp_path: Path) -> None:
    lib = _biblioteca(tmp_path)
    lib.import_file("B.csv", _arquivo("2026-12-08", BOVAL160="100", PETRL300="9"))
    fonte = _fonte(lib)
    assert _simbolos(_snapshot(fonte.latest("BOVA11")).positions) == ["BOVAL160"]
    assert _simbolos(_snapshot(fonte.latest("PETR4")).positions) == ["PETRL300"]
    assert _simbolos(_snapshot(fonte.latest("BOVA11")).positions) == ["BOVAL160"]
