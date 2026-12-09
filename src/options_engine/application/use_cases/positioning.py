"""``PositioningService``: OI, Max Pain, GEX, Walls e Gamma Flip do último arquivo de posições
(Camada 2, spec §3).

OI por strike, Max Pain e as maiores variações saem só do arquivo, de UM vencimento (o pedido, ou o
mais próximo com OI). O GEX precisa da IV de cada série e do spot, que vêm da cadeia de fim de dia
(``EndOfDayMarket``, como o Book): a IV da série é a do smile do vencimento no strike dela, e a
série que o smile não cobre fica fora do GEX, com aviso. O GEX total, o Flip e o regime somam
TODOS os vencimentos; o GEX por strike e as Walls, o vencimento escolhido.

A cadeia tem de ser do pregão do arquivo: IV e spot de outro dia nunca entram na conta, e o GEX
sai com o motivo e as duas datas. A convenção de sinal e o método do Flip são parâmetros (rulings
provisórios do ledger), devolvidos no ``GexView`` para a tela rotulá-los.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, tzinfo
from typing import Final

from options_engine.application.ports.inbound import GexView, OiChange, OiSummary, PositioningView
from options_engine.application.ports.outbound import (
    OpenPositionsPort,
    OptionChainPort,
    TradingCalendar,
)
from options_engine.application.use_cases._time import resolve_time_to_expiry
from options_engine.domain.model.chain import OptionChain, OptionQuote
from options_engine.domain.model.conventions import DayCountConvention
from options_engine.domain.model.enums import OptionType
from options_engine.domain.model.errors import DomainError, InvalidDomainValueError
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
from options_engine.domain.positioning.open_interest import oi_by_strike, oi_change
from options_engine.domain.pricing.smile import SeriesMarket, build_smile

__all__ = ["PositioningService"]

_BASE = DayCountConvention.BUSINESS_252
_TOP_CHANGES: Final = 10
_STABILIZER: Final = "estabilizador"
_AMPLIFIER: Final = "amplificador"


@dataclass(frozen=True, slots=True)
class _Mercado:
    """O que a cadeia entrega: o pregão, o spot (só do pregão do arquivo) e o GEX ou o motivo."""

    session: date | None
    spot: float | None
    gex: GexView | None
    reason: str | None
    warnings: tuple[str, ...]


class PositioningService:
    def __init__(
        self,
        positions: OpenPositionsPort,
        chains: OptionChainPort,
        calendar: TradingCalendar,
        valuation_timezone: tzinfo,
        *,
        convention: GexConvention = GexConvention.DEALER_LONG_CALLS_SHORT_PUTS,
        flip_method: FlipMethod = FlipMethod.SPOT_GRID,
    ) -> None:
        self._positions = positions
        self._chains = chains
        self._calendar = calendar
        self._tz = valuation_timezone
        self._convention = convention
        self._flip_method = flip_method

    def positioning(self, symbol: str, expiry: date | None = None) -> PositioningView:
        snapshot = self._positions.latest(symbol)
        if isinstance(snapshot, str):
            return _sem_posicoes(symbol, snapshot)
        dia = snapshot.report_date
        com_oi = [p for p in snapshot.positions if p.expiry >= dia and p.open_interest > 0]
        vencimentos = tuple(sorted({p.expiry for p in com_oi}))
        if not vencimentos:
            return _sem_posicoes(
                symbol,
                f"{symbol}: nenhuma série com OI no arquivo de Posições em Aberto"
                f" de {dia:%d/%m/%Y}",
            )
        escolhido = _escolher(symbol, vencimentos, expiry)
        do_vencimento = [p for p in com_oi if p.expiry == escolhido]
        anteriores = [p for p in snapshot.previous if p.expiry == escolhido]
        mercado = self._mercado(symbol, com_oi, escolhido, dia)
        return PositioningView(
            symbol=symbol,
            report_date=dia,
            previous_date=snapshot.previous_date,
            chain_session=mercado.session,
            spot=mercado.spot,
            reason=None,
            expiries=vencimentos,
            expiry=escolhido,
            oi=_resumo(do_vencimento),
            oi_by_strike=oi_by_strike(do_vencimento),
            max_pain=max_pain(do_vencimento),
            top_changes=(
                _maiores_variacoes(do_vencimento, anteriores)
                if snapshot.previous_date is not None
                else ()
            ),
            gex=mercado.gex,
            gex_reason=mercado.reason,
            warnings=(*snapshot.reasons, *mercado.warnings),
        )

    def _mercado(
        self, symbol: str, posicoes: Sequence[SeriesPosition], escolhido: date, dia: date
    ) -> _Mercado:
        try:
            chain = self._chains.get_chain(symbol)
        except DomainError as erro:  # ativo desconhecido ou sem preço utilizável no pregão
            return _Mercado(None, None, None, str(erro), ())
        sessao = chain.underlying.timestamp.astimezone(self._tz).date()
        if sessao != dia:
            motivo = (
                f"sem GEX: a cadeia de fim de dia é do pregão {sessao:%d/%m/%Y} e as posições são"
                f" do pregão {dia:%d/%m/%Y}; o GEX só sai com os dois do mesmo pregão"
            )
            return _Mercado(sessao, None, None, motivo, ())
        spot = chain.underlying.spot
        taxa = chain.underlying.risk_free_rate.as_continuous()
        entradas, avisos = self._entradas(chain, posicoes, sessao)
        if not entradas:
            motivo = "sem GEX: nenhuma série com volatilidade implícita na cadeia"
            return _Mercado(sessao, spot, None, motivo, avisos)
        convencao = self._convention
        do_vencimento = [e for e in entradas if e.position.expiry == escolhido]
        por_strike = gex_by_strike(do_vencimento, spot, taxa, convencao)
        total = total_gex(entradas, spot, taxa, convencao)
        gex = GexView(
            total=total,
            convention=convencao,
            regime=_STABILIZER if total > 0.0 else _AMPLIFIER,
            by_strike=por_strike,
            call_wall=call_wall(por_strike, spot),
            put_wall=put_wall(por_strike, spot),
            flip=gamma_flip(entradas, spot, taxa, convencao, self._flip_method),
            flip_method=self._flip_method,
        )
        return _Mercado(sessao, spot, gex, None, avisos)

    def _entradas(
        self, chain: OptionChain, posicoes: Sequence[SeriesPosition], sessao: date
    ) -> tuple[list[GammaInput], tuple[str, ...]]:
        """Cada série com a IV do smile do vencimento no strike dela; as que o smile não cobre (ou
        de vencimento fora do calendário) ficam fora, contadas nos avisos."""
        snapshot = chain.underlying
        taxa = snapshot.risk_free_rate.as_continuous()
        cotacoes: defaultdict[date, list[OptionQuote]] = defaultdict(list)
        for cotacao in chain.quotes:
            cotacoes[cotacao.contract.terms.expiry].append(cotacao)
        por_vencimento: defaultdict[date, list[SeriesPosition]] = defaultdict(list)
        for posicao in posicoes:
            por_vencimento[posicao.expiry].append(posicao)
        entradas: list[GammaInput] = []
        sem_iv = fora_do_calendario = 0
        for vencimento in sorted(por_vencimento):
            series = por_vencimento[vencimento]
            try:
                prazo = resolve_time_to_expiry(vencimento, sessao, self._calendar, _BASE)
            except DomainError:  # fora da cobertura do calendário de feriados
                fora_do_calendario += len(series)
                continue
            mercado = SeriesMarket(snapshot.spot, taxa, prazo.year_fraction)
            smile = build_smile(vencimento, cotacoes[vencimento], mercado)
            for posicao in series:
                vol = smile.vol_at(posicao.strike)
                if vol is None:
                    sem_iv += 1
                else:
                    entradas.append(GammaInput(posicao, vol, prazo.year_fraction))
        total = len(posicoes)
        avisos = (
            (sem_iv, "sem volatilidade implícita no smile do vencimento"),
            (fora_do_calendario, "vencimento fora do calendário de feriados"),
        )
        return entradas, tuple(
            f"GEX sem {n} de {total} séries: {causa}" for n, causa in avisos if n
        )


def _sem_posicoes(symbol: str, motivo: str) -> PositioningView:
    return PositioningView(
        symbol=symbol,
        report_date=None,
        previous_date=None,
        chain_session=None,
        spot=None,
        reason=motivo,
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


def _escolher(symbol: str, vencimentos: tuple[date, ...], pedido: date | None) -> date:
    """O vencimento pedido, ou o mais próximo com OI; pedido sem OI é erro, com os disponíveis."""
    if pedido is None:
        return vencimentos[0]
    if pedido not in vencimentos:
        disponiveis = ", ".join(f"{v:%d/%m/%Y}" for v in vencimentos)
        raise InvalidDomainValueError(
            f"{symbol}: sem posições em aberto no vencimento {pedido:%d/%m/%Y};"
            f" vencimentos com OI: {disponiveis}"
        )
    return pedido


def _soma(valores: Iterable[int | None]) -> int | None:
    """Soma das séries que informam o valor; ``None`` quando nenhuma informa."""
    presentes = [v for v in valores if v is not None]
    return sum(presentes) if presentes else None


def _resumo(series: Sequence[SeriesPosition]) -> OiSummary:
    return OiSummary(
        calls=sum(p.open_interest for p in series if p.option_type is OptionType.CALL),
        puts=sum(p.open_interest for p in series if p.option_type is OptionType.PUT),
        covered=_soma(p.covered for p in series),
        blocked=_soma(p.blocked for p in series),
        uncovered=_soma(p.uncovered for p in series),
    )


def _maiores_variacoes(
    hoje: Sequence[SeriesPosition], ontem: Sequence[SeriesPosition]
) -> tuple[OiChange, ...]:
    """As séries de maior |variação| do OI contra o arquivo anterior; a que saiu do arquivo tem OI
    0 hoje. Empate fica com o ticker menor."""
    atuais = {p.symbol: p for p in hoje}
    por_simbolo = {**{p.symbol: p for p in ontem}, **atuais}
    mudancas = []
    for simbolo, variacao in oi_change(hoje, ontem).items():
        if variacao == 0:
            continue
        serie = por_simbolo[simbolo]
        quantidade = serie.open_interest if simbolo in atuais else 0
        mudancas.append(
            OiChange(simbolo, serie.option_type, serie.strike, serie.expiry, quantidade, variacao)
        )
    mudancas.sort(key=lambda m: (-abs(m.change), m.symbol))
    return tuple(mudancas[:_TOP_CHANGES])
