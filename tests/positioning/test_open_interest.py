"""Posição por série, OI somado por strike e variação de OI entre dois arquivos."""

from dataclasses import FrozenInstanceError
from datetime import date

import pytest

from options_engine.domain.model.enums import OptionType
from options_engine.domain.model.errors import InvalidDomainValueError
from options_engine.domain.positioning import SeriesPosition as SeriesPositionExportada
from options_engine.domain.positioning.model import SeriesPosition
from options_engine.domain.positioning.open_interest import StrikeOI, oi_by_strike, oi_change

VENCIMENTO = date(2026, 12, 18)


def _serie(
    simbolo: str,
    tipo: OptionType,
    strike: float,
    oi: int,
    **kwargs: int | None,
) -> SeriesPosition:
    return SeriesPosition(simbolo, tipo, strike, VENCIMENTO, oi, **kwargs)


def test_series_position_e_exportada_pelo_pacote() -> None:
    assert SeriesPositionExportada is SeriesPosition


def test_series_position_guarda_os_campos_e_o_lado_ausente_e_none() -> None:
    serie = _serie("PETRL300", OptionType.CALL, 30.0, 500)
    assert serie.symbol == "PETRL300"
    assert serie.option_type is OptionType.CALL
    assert serie.strike == 30.0
    assert serie.expiry == VENCIMENTO
    assert serie.open_interest == 500
    assert serie.covered is None
    assert serie.blocked is None
    assert serie.uncovered is None


def test_series_position_e_imutavel() -> None:
    serie = _serie("PETRL300", OptionType.CALL, 30.0, 500)
    with pytest.raises(FrozenInstanceError):
        serie.open_interest = 1  # type: ignore[misc]


def test_series_position_aceita_quantidades_zero() -> None:
    serie = _serie("PETRL300", OptionType.CALL, 30.0, 0, covered=0, blocked=0, uncovered=0)
    assert (serie.open_interest, serie.covered, serie.blocked, serie.uncovered) == (0, 0, 0, 0)


@pytest.mark.parametrize("strike", [0.0, -1.0, float("nan"), float("inf")])
def test_series_position_recusa_strike_invalido_e_quantidade_negativa(strike: float) -> None:
    with pytest.raises(InvalidDomainValueError, match="strike"):
        _serie("PETRL300", OptionType.CALL, strike, 10)


@pytest.mark.parametrize("campo", ["open_interest", "covered", "blocked", "uncovered"], ids=str)
def test_series_position_recusa_quantidade_negativa(campo: str) -> None:
    kwargs: dict[str, int | None] = {"covered": None, "blocked": None, "uncovered": None}
    oi = 10
    if campo == "open_interest":
        oi = -1
    else:
        kwargs[campo] = -1
    with pytest.raises(InvalidDomainValueError, match=campo):
        _serie("PETRL300", OptionType.PUT, 30.0, oi, **kwargs)


def test_oi_by_strike_soma_calls_e_puts_do_mesmo_strike() -> None:
    posicoes = [
        _serie("PETRL100", OptionType.CALL, 10.0, 100),
        _serie("PETRL101", OptionType.CALL, 10.0, 50),
        _serie("PETRX100", OptionType.PUT, 10.0, 30),
    ]
    resultado = oi_by_strike(posicoes)
    assert resultado == (StrikeOI(10.0, 150, 30),)
    assert resultado[0].total == 180


def test_oi_by_strike_ordena_por_strike() -> None:
    posicoes = [
        _serie("PETRL120", OptionType.CALL, 12.0, 5),
        _serie("PETRX080", OptionType.PUT, 8.0, 7),
        _serie("PETRL100", OptionType.CALL, 10.0, 3),
        _serie("PETRX100", OptionType.PUT, 10.0, 4),
    ]
    assert oi_by_strike(posicoes) == (
        StrikeOI(8.0, 0, 7),
        StrikeOI(10.0, 3, 4),
        StrikeOI(12.0, 5, 0),
    )


def test_oi_by_strike_vazio() -> None:
    assert oi_by_strike([]) == ()


def test_oi_by_strike_aceita_iterador() -> None:
    posicoes = iter([_serie("PETRL100", OptionType.CALL, 10.0, 3)])
    assert oi_by_strike(posicoes) == (StrikeOI(10.0, 3, 0),)


def test_strike_oi_recusa_strike_invalido_e_oi_negativo() -> None:
    with pytest.raises(InvalidDomainValueError, match="strike"):
        StrikeOI(0.0, 1, 1)
    with pytest.raises(InvalidDomainValueError, match="OI"):
        StrikeOI(10.0, -1, 0)
    with pytest.raises(InvalidDomainValueError, match="OI"):
        StrikeOI(10.0, 0, -1)


def test_oi_change_series_novas_e_encerradas() -> None:
    ontem = [
        _serie("A", OptionType.CALL, 10.0, 100),
        _serie("B", OptionType.PUT, 9.0, 40),
    ]
    hoje = [
        _serie("A", OptionType.CALL, 10.0, 150),
        _serie("C", OptionType.CALL, 11.0, 10),
    ]
    assert oi_change(hoje, ontem) == {"A": 50, "B": -40, "C": 10}


def test_oi_change_sem_variacao_fica_com_zero() -> None:
    posicoes = [_serie("A", OptionType.CALL, 10.0, 100)]
    assert oi_change(posicoes, posicoes) == {"A": 0}


def test_oi_change_dois_vazios() -> None:
    assert oi_change([], []) == {}
