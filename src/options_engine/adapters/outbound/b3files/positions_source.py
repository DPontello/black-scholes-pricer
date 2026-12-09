"""``LibraryOpenPositions``: as posições em aberto de um ativo, lidas dos arquivos da biblioteca.

O último arquivo de Posições em Aberto (pelo maior ``RptDt``) e o de pregão anterior mais
recente, ligados ao Cadastro de Instrumentos mais recente (``LibraryLoader``): tipo, strike e
vencimento da série vêm do cadastro (``option_positions``). Só as linhas do pregão do arquivo
(maior ``RptDt``) valem, e só as séries de vencimento >= esse pregão.

Como no ``LibraryLoader``, ``library.files()`` é comparada a cada consulta (a tupla inteira, que
muda a cada importação) e só então os arquivos são relidos. Arquivo que não abre não derruba a
consulta: o do último pregão vira o MOTIVO (``str``) e o anterior vira um aviso, sem comparação.
Sucesso e falha ficam guardados até a biblioteca mudar, para um arquivo estragado não ser relido
a cada consulta; o resultado de cada ativo também, até o cadastro mudar.
"""

import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Final

from options_engine.adapters.outbound.b3files.library import B3FileLibrary, ImportedFile
from options_engine.adapters.outbound.b3files.loaded import LibraryLoader, LoadedLibrary
from options_engine.adapters.outbound.b3files.open_positions import (
    OpenPositionRow,
    load_open_positions,
    option_positions,
)
from options_engine.adapters.outbound.cotahist.errors import SourceFileError
from options_engine.adapters.outbound.cotahist.instruments import InstrumentInfo
from options_engine.application.ports.outbound import PositionsSnapshot
from options_engine.domain.model.errors import DomainError
from options_engine.domain.positioning.model import SeriesPosition

__all__ = ["NO_POSITIONS_REASON", "LibraryOpenPositions"]

NO_POSITIONS_REASON: Final = "sem arquivo de Posições em Aberto importado"


@dataclass(frozen=True, slots=True)
class _Pregao:
    """O arquivo lido: o pregão dele (maior ``RptDt``) e só as linhas desse pregão."""

    report_date: date
    rows: tuple[OpenPositionRow, ...]


@dataclass(frozen=True, slots=True)
class _Lidos:
    """O último arquivo e o anterior; ``previous`` é o motivo (``str``) quando não abriu."""

    latest: _Pregao
    previous: _Pregao | str | None


@dataclass(slots=True)
class _Cache:
    files: tuple[ImportedFile, ...]
    lidos: _Lidos | str
    loaded: LoadedLibrary | None = None
    por_ativo: dict[str, PositionsSnapshot | str] = field(default_factory=dict)


class LibraryOpenPositions:
    """``OpenPositionsPort`` sobre a biblioteca; seguro para várias threads."""

    def __init__(self, library: B3FileLibrary, loader: LibraryLoader) -> None:
        self._library = library
        self._loader = loader
        self._lock = threading.Lock()
        self._cached: _Cache | None = None

    def latest(self, underlying: str) -> PositionsSnapshot | str:
        try:
            files = self._library.files()
        except (DomainError, OSError) as erro:  # índice ilegível: pasta fora do ar, arquivo em uso
            return f"biblioteca de arquivos da B3 ilegível: {erro}"
        with self._lock:
            if self._cached is None or self._cached.files != files:
                self._cached = _Cache(files, self._read())
            cache = self._cached
            if isinstance(cache.lidos, str):
                return cache.lidos
            loaded = self._loader.load()
            if isinstance(loaded, str):
                return loaded
            if cache.loaded is not loaded:
                cache.loaded, cache.por_ativo = loaded, {}
            if underlying not in cache.por_ativo:
                cache.por_ativo[underlying] = _snapshot(cache.lidos, loaded.instruments, underlying)
            return cache.por_ativo[underlying]

    def _read(self) -> _Lidos | str:
        try:
            ultimo = self._library.latest_positions()
            if ultimo is None:
                return NO_POSITIONS_REASON
            referencia = ultimo.reference_date or date.min
            anteriores = [
                f
                for f in self._library.positions_files()
                if (f.reference_date or date.min) < referencia
            ]
        except (DomainError, OSError) as erro:
            return f"biblioteca de arquivos da B3 ilegível: {erro}"
        try:
            lido = _ler(ultimo)
        except SourceFileError as erro:
            return f"arquivo de Posições em Aberto ilegível: {erro}"
        if not anteriores:
            return _Lidos(lido, None)
        try:
            return _Lidos(lido, _ler(anteriores[-1]))
        except SourceFileError as erro:
            return _Lidos(lido, f"arquivo anterior de Posições em Aberto ilegível: {erro}")


def _ler(arquivo: ImportedFile) -> _Pregao:
    linhas = load_open_positions(arquivo.path)
    dia = max(linha.report_date for linha in linhas)
    return _Pregao(dia, tuple(linha for linha in linhas if linha.report_date == dia))


def _vigentes(
    pregao: _Pregao, instruments: Mapping[str, InstrumentInfo], underlying: str
) -> tuple[tuple[SeriesPosition, ...], tuple[str, ...]]:
    """As séries do ativo de vencimento >= o pregão do arquivo, e os motivos do que ficou fora."""
    posicoes, motivos = option_positions(pregao.rows, instruments, underlying)
    return tuple(p for p in posicoes if p.expiry >= pregao.report_date), motivos


def _snapshot(
    lidos: _Lidos, instruments: Mapping[str, InstrumentInfo], underlying: str
) -> PositionsSnapshot | str:
    dia = lidos.latest.report_date
    posicoes, motivos = _vigentes(lidos.latest, instruments, underlying)
    if not posicoes:
        detalhe = f" ({'; '.join(motivos)})" if motivos else ""
        return (
            f"{underlying}: nenhuma série em aberto no arquivo de Posições em Aberto de"
            f" {dia:%d/%m/%Y}{detalhe}"
        )
    anterior = lidos.previous
    if isinstance(anterior, str):
        return PositionsSnapshot(dia, posicoes, None, (), (*motivos, anterior))
    if anterior is None:
        return PositionsSnapshot(dia, posicoes, None, (), motivos)
    do_anterior, _ = _vigentes(anterior, instruments, underlying)
    if not do_anterior:
        aviso = f"arquivo de {anterior.report_date:%d/%m/%Y} sem séries de {underlying}"
        return PositionsSnapshot(dia, posicoes, None, (), (*motivos, f"{aviso}: sem comparação"))
    return PositionsSnapshot(dia, posicoes, anterior.report_date, do_anterior, motivos)
