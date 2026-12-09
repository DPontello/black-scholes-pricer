"""Arquivo de Posições em Aberto em Derivativos da B3 (``DerivativesOpenPositionFile``).

CSV de um pregão, baixado à mão (ADR-0006), no layout do glossário da B3: ``RptDt``, ``TckrSymb``,
``OpnIntrst`` (contratos em aberto), ``CvrdQty`` / ``TtlBlckdPos`` / ``UcvrdQty`` (posição coberta,
travada e descoberta) e ``TtlPos`` (posição total), entre outras. O arquivo NÃO traz tipo, strike
nem vencimento: ``option_positions`` os busca no Cadastro de Instrumentos pelo ``TckrSymb``.

Leitura tolerante, como a do cadastro: linhas de preâmbulo antes do cabeçalho, delimitador ``;``
ou ``,`` e encoding ``utf-8-sig`` ou ``cp1252``. O cabeçalho é a primeira linha que, partida por um
dos delimitadores, contém ``RptDt``, ``TckrSymb`` e ``TtlPos``. ``RptDt`` em ``AAAA-MM-DD`` ou
``DD/MM/AAAA``. As quantidades são inteiros >= 0, com ``.`` de milhar ou ``,`` decimal sem fração;
coluna ausente, vazia ou ilegível -> ``None``, nunca ``0`` presumido. O separador, o encoding e o
formato dos números são premissas a conferir com um arquivo real.

Em opções sobre ações o ``OpnIntrst`` pode vir vazio (a brapi usa o ``TtlPos``): a quantidade em
aberto da série é o ``OpnIntrst`` quando preenchido e > 0, senão o ``TtlPos``.
"""

import csv
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Final

from options_engine.adapters.outbound.cotahist.errors import OpenPositionsFileError
from options_engine.adapters.outbound.cotahist.instruments import InstrumentInfo
from options_engine.domain.positioning.model import SeriesPosition

__all__ = [
    "OpenPositionRow",
    "has_open_positions_header",
    "load_open_positions",
    "option_positions",
]

_ENCODINGS: Final = ("utf-8-sig", "cp1252")
_DELIMITERS: Final = (";", ",")
_REPORT_DATE: Final = "RptDt"
_SYMBOL: Final = "TckrSymb"
_TOTAL: Final = "TtlPos"
_OPEN_INTEREST: Final = "OpnIntrst"
_COVERED: Final = "CvrdQty"
_BLOCKED: Final = "TtlBlckdPos"
_UNCOVERED: Final = "UcvrdQty"
_REQUIRED: Final = (_REPORT_DATE, _SYMBOL, _TOTAL)
_DATE_FORMATS: Final = ("%Y-%m-%d", "%d/%m/%Y")
# ``1.234`` e ``1.234.567`` (grupos de 3 dígitos); ``1234.0`` e ``1.5`` são decimais.
_THOUSANDS: Final = re.compile(r"[0-9]{1,3}(\.[0-9]{3})+")
_NUMBER: Final = re.compile(r"[0-9]+(\.[0-9]+)?")  # sem sinal nem expoente: nada de ``1e999999``


@dataclass(frozen=True, slots=True)
class OpenPositionRow:
    """Uma linha do arquivo: o que a leitura usa; coluna ausente, vazia ou ilegível é ``None``."""

    report_date: date
    symbol: str
    open_interest: int | None
    covered: int | None
    blocked: int | None
    uncovered: int | None
    total: int | None


def _inteiro(bruto: str) -> int | None:
    """Quantidade inteira >= 0, com ``.`` de milhar ou ``,`` decimal; o resto é ``None``."""
    texto = bruto.strip()
    if not texto:
        return None
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif _THOUSANDS.fullmatch(texto):
        texto = texto.replace(".", "")
    if not _NUMBER.fullmatch(texto):
        return None
    valor = Decimal(texto)
    return int(valor) if valor == valor.to_integral_value() else None


def _data(bruto: str) -> date | None:
    for formato in _DATE_FORMATS:
        try:
            return datetime.strptime(bruto.strip(), formato).date()
        except ValueError:
            continue
    return None


def _celula(celulas: list[str], indice: int | None) -> str:
    """Texto da coluna opcional; vazio quando a coluna não existe ou a linha é curta."""
    if indice is None or indice >= len(celulas):
        return ""
    return celulas[indice]


def _decodificar(path: Path) -> str:
    try:
        bruto = path.read_bytes()
    except OSError as excecao:
        raise OpenPositionsFileError(
            path, None, f"não foi possível ler o arquivo: {excecao}"
        ) from excecao
    for encoding in _ENCODINGS:
        try:
            return bruto.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise OpenPositionsFileError(path, None, f"encoding fora de {_ENCODINGS!r}")


def _acha_cabecalho(linhas: list[str]) -> tuple[int, str, list[str]] | None:
    """(índice da linha, delimitador, colunas) do primeiro cabeçalho reconhecível, se houver."""
    for indice, linha in enumerate(linhas):
        for delimitador in _DELIMITERS:
            colunas = [c.strip() for c in next(csv.reader([linha], delimiter=delimitador), [])]
            if all(c in colunas for c in _REQUIRED):
                return indice, delimitador, colunas
    return None


def has_open_positions_header(text: str) -> bool:
    """O texto tem um cabeçalho de Posições em Aberto (``RptDt``, ``TckrSymb`` e ``TtlPos``)."""
    return _acha_cabecalho(text.lstrip("﻿").splitlines()) is not None


def load_open_positions(path: Path) -> tuple[OpenPositionRow, ...]:
    """Linhas do arquivo, na ordem em que aparecem.

    Linha sem ticker ou com ``RptDt`` ilegível é ignorada. Arquivo sem cabeçalho reconhecível ou
    sem nenhuma linha utilizável é ``OpenPositionsFileError``.
    """
    linhas = _decodificar(path).splitlines()
    achado = _acha_cabecalho(linhas)
    if achado is None:
        raise OpenPositionsFileError(
            path, None, f"cabeçalho com as colunas {', '.join(_REQUIRED)} não encontrado"
        )
    indice, delimitador, colunas = achado
    i_data = colunas.index(_REPORT_DATE)
    i_simbolo = colunas.index(_SYMBOL)
    i_total = colunas.index(_TOTAL)
    i_oi = colunas.index(_OPEN_INTEREST) if _OPEN_INTEREST in colunas else None
    i_coberta = colunas.index(_COVERED) if _COVERED in colunas else None
    i_travada = colunas.index(_BLOCKED) if _BLOCKED in colunas else None
    i_descoberta = colunas.index(_UNCOVERED) if _UNCOVERED in colunas else None
    resultado: list[OpenPositionRow] = []
    for celulas in csv.reader(linhas[indice + 1 :], delimiter=delimitador):
        if len(celulas) <= max(i_data, i_simbolo):
            continue
        simbolo = celulas[i_simbolo].strip()
        dia = _data(celulas[i_data])
        if not simbolo or dia is None:
            continue
        resultado.append(
            OpenPositionRow(
                dia,
                simbolo,
                _inteiro(_celula(celulas, i_oi)),
                _inteiro(_celula(celulas, i_coberta)),
                _inteiro(_celula(celulas, i_travada)),
                _inteiro(_celula(celulas, i_descoberta)),
                _inteiro(_celula(celulas, i_total)),
            )
        )
    if not resultado:
        raise OpenPositionsFileError(
            path, None, "nenhuma linha com ticker e data de relatório legíveis"
        )
    return tuple(resultado)


def _quantidade(linha: OpenPositionRow) -> int | None:
    """``OpnIntrst`` quando > 0, senão ``TtlPos``; o ``OpnIntrst`` 0 vale se não há ``TtlPos``."""
    if linha.open_interest:
        return linha.open_interest
    return linha.total if linha.total is not None else linha.open_interest


def option_positions(
    rows: Iterable[OpenPositionRow],
    instruments: Mapping[str, InstrumentInfo],
    underlying: str,
) -> tuple[tuple[SeriesPosition, ...], tuple[str, ...]]:
    """Séries do ativo ``underlying`` com a quantidade em aberto, e os motivos do que ficou fora.

    Tipo, strike e vencimento vêm do cadastro (``underlying_symbol == underlying``); linha de
    outro ativo é ignorada em silêncio. Os motivos são contagens curtas, sem derrubar a leitura:
    série fora do cadastro (de qualquer ativo: o arquivo traz todos os derivativos), série do
    ativo sem tipo, strike ou vencimento no cadastro, sem quantidade no arquivo, ou repetida no
    arquivo com quantidades divergentes (entre valores contraditórios, nenhum é escolhido). As
    posições saem por vencimento, strike e símbolo.
    """
    por_simbolo: dict[str, OpenPositionRow | None] = {}
    for linha in rows:
        anterior = por_simbolo.get(linha.symbol, linha)
        por_simbolo[linha.symbol] = linha if anterior == linha else None
    posicoes: list[SeriesPosition] = []
    fora = sem_termos = sem_quantidade = repetidas = 0
    for simbolo, unica in por_simbolo.items():
        info = instruments.get(simbolo)
        if info is None:
            fora += 1
            continue
        if info.underlying_symbol != underlying:
            continue
        if unica is None:
            repetidas += 1
            continue
        if info.option_type is None or info.strike is None or info.expiry is None:
            sem_termos += 1
            continue
        quantidade = _quantidade(unica)
        if quantidade is None:
            sem_quantidade += 1
            continue
        posicoes.append(
            SeriesPosition(
                simbolo,
                info.option_type,
                info.strike,
                info.expiry,
                quantidade,
                unica.covered,
                unica.blocked,
                unica.uncovered,
            )
        )
    posicoes.sort(key=lambda p: (p.expiry, p.strike, p.symbol))
    motivos = (
        (fora, "séries fora do cadastro"),
        (sem_termos, "séries sem tipo, strike ou vencimento no cadastro"),
        (sem_quantidade, "séries sem quantidade no arquivo"),
        (repetidas, "séries repetidas com quantidades divergentes"),
    )
    return tuple(posicoes), tuple(f"{texto}: {n}" for n, texto in motivos if n)
