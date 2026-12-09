"""CSV sintético de Posições em Aberto no layout do glossário da B3 (17 colunas, ``;``).

Nenhum dado real: tickers, datas e quantidades são inventados para os testes.
"""

from collections.abc import Iterable
from typing import Final

__all__ = ["CABECALHO", "arquivo_posicoes", "linha_posicao"]

COLUNAS: Final = (
    "RptDt",
    "TckrSymb",
    "ISIN",
    "Asst",
    "XprtnCd",
    "SgmtNm",
    "OpnIntrst",
    "VartnOpnIntrst",
    "DstrbtnId",
    "CvrdQty",
    "TtlBlckdPos",
    "UcvrdQty",
    "TtlPos",
    "BrrwrQty",
    "LndrQty",
    "CurQty",
    "FwdPric",
)
CABECALHO: Final = ";".join(COLUNAS)


def linha_posicao(
    simbolo: str,
    *,
    data: str = "2026-12-08",
    oi: str = "",
    coberta: str = "",
    travada: str = "",
    descoberta: str = "",
    total: str = "",
    separador: str = ";",
) -> str:
    """Uma linha com as 17 colunas; só as que a leitura usa são parâmetros."""
    celulas = dict.fromkeys(COLUNAS, "")
    celulas.update(
        RptDt=data,
        TckrSymb=simbolo,
        Asst=simbolo[:4],
        SgmtNm="OPTIONS ON EQUITIES",
        OpnIntrst=oi,
        CvrdQty=coberta,
        TtlBlckdPos=travada,
        UcvrdQty=descoberta,
        TtlPos=total,
    )
    return separador.join(celulas.values())


def arquivo_posicoes(
    linhas: Iterable[str], *, preambulo: Iterable[str] = (), separador: str = ";"
) -> str:
    """Texto do arquivo: preâmbulo opcional, cabeçalho e as linhas (fim de linha CRLF)."""
    cabecalho = CABECALHO.replace(";", separador)
    return "\r\n".join([*preambulo, cabecalho, *linhas]) + "\r\n"
