import { expect, test } from "vitest";

import {
  formatarData,
  formatarDelta,
  formatarDiasUteis,
  formatarHora,
  formatarInstante,
  formatarInteiro,
  formatarMes,
  formatarPercentual,
  formatarPreco,
  formatarReaisAbreviado,
  formatarVol,
  formatarVolume,
} from "./formatacao";

test("formatação pt-BR", () => {
  expect(formatarPreco(52.51)).toBe("52,51");
  expect(formatarPreco(1234.5)).toBe("1.234,50");
  expect(formatarPreco(null)).toBe("—");
  expect(formatarPercentual(-0.0059)).toBe("-0,59%");
  expect(formatarPercentual(0.02)).toBe("+2,00%");
  expect(formatarPercentual(null)).toBe("—");
  expect(formatarVolume(679557741)).toBe("679,6 mi");
  expect(formatarVolume(1_250_000_000)).toBe("1,3 bi");
  expect(formatarVolume(48_400)).toBe("48,4 mil");
  expect(formatarVolume(812)).toBe("812");
  expect(formatarInteiro(22704)).toBe("22.704");
  expect(formatarData("2026-11-19")).toBe("19/11/2026");
  expect(formatarMes("2026-10")).toBe("out/2026");
  expect(formatarMes("2026-01")).toBe("jan/2026");
  expect(formatarDiasUteis(4)).toBe("4 dias úteis");
  expect(formatarDiasUteis(1)).toBe("1 dia útil");
  expect(formatarVol(0.312)).toBe("31,2%");
  expect(formatarDelta(-0.4512)).toBe("-0,45");
  expect(formatarDelta(null)).toBe("—");
});

test("reais abreviados em mil, mi e bi, com o sinal e o espaço que não quebra", () => {
  expect(formatarReaisAbreviado(48_400)).toBe("R$ 48,4 mil");
  expect(formatarReaisAbreviado(679_557_741)).toBe("R$ 679,6 mi");
  expect(formatarReaisAbreviado(-69_400_000)).toBe("R$ -69,4 mi");
  expect(formatarReaisAbreviado(-2_350_000_000)).toBe("R$ -2,4 bi");
  expect(formatarReaisAbreviado(812)).toBe("R$ 812");
  expect(formatarReaisAbreviado(0)).toBe("R$ 0");
  expect(formatarReaisAbreviado(null)).toBe("—");
});

test("hora no fuso da B3, com a data quando não é de hoje", () => {
  const hoje = new Date("2026-10-28T15:00:00Z");
  expect(formatarHora("2026-10-28T13:05:09-03:00", hoje)).toBe("13:05:09");
  expect(formatarHora("2026-10-23T21:00:00+00:00", hoje)).toBe("23/10 18:00:00");
  expect(formatarHora(null, hoje)).toBe("—");
});

test("instante em UTC vira data e hora de São Paulo (01h UTC de 29/10 ainda é 28/10)", () => {
  expect(formatarInstante("2026-10-29T01:15:00+00:00")).toBe("28/10/2026 22:15");
});
