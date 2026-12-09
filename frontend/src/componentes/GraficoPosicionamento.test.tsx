import { render, screen } from "@testing-library/react";
import * as echarts from "echarts/core";
import { expect, test, vi } from "vitest";

import { posicionamentoFalso } from "../testes/posicionamento";
import {
  faixaDoEixo,
  GraficoGex,
  GraficoOi,
  marcasDoGex,
  marcasDoOi,
  posicoesDosRotulos,
  opcoesGex,
  opcoesOi,
} from "./GraficoPosicionamento";

type Serie = { name: string; data: [number, number][]; markLine?: { data: { xAxis: number; name: string }[] } };
type Opcoes = { series: Serie[]; xAxis: { min: number; max: number } };

function ultimasOpcoes(): Opcoes {
  const instancia = vi.mocked(echarts.init).mock.results.at(-1)?.value as {
    setOption: ReturnType<typeof vi.fn>;
  };
  return instancia.setOption.mock.calls.at(-1)?.[0] as Opcoes;
}

test("o OI por strike tem uma barra de calls e uma de puts, com o spot e o Max Pain em linhas", () => {
  const dados = posicionamentoFalso();
  render(
    <GraficoOi vencimento="2026-12-18" porStrike={dados.oi_por_strike} spot={165.09} maxPain={165} />,
  );
  expect(screen.getByRole("img").getAttribute("aria-label")).toContain("18/12/2026");
  const opcoes = ultimasOpcoes();
  expect(opcoes.series.map((s) => s.name)).toEqual(["Calls", "Puts"]);
  expect(opcoes.series[0]!.data[2]).toEqual([165, 52000]);
  expect(opcoes.series[1]!.data[2]).toEqual([165, 24000]);
  expect(opcoes.series[0]!.markLine!.data.map((m) => [m.xAxis, m.name])).toEqual([
    [165.09, "Preço do ativo 165,09"],
    [165, "Max Pain 165,00"],
  ]);
});

test("o GEX por strike separa o total positivo do negativo e marca o spot, o Flip e as Walls", () => {
  const dados = posicionamentoFalso();
  const gex = dados.gex!;
  render(<GraficoGex vencimento="2026-12-18" porStrike={gex.por_strike} spot={165.09} gex={gex} />);
  const opcoes = ultimasOpcoes();
  expect(opcoes.series.map((s) => s.name)).toEqual([
    "GEX positivo (estabiliza)",
    "GEX negativo (amplifica)",
  ]);
  expect(opcoes.series[0]!.data).toEqual([
    [165, 14000000],
    [170, 8000000],
    [175, 30000000],
  ]);
  expect(opcoes.series[1]!.data).toEqual([
    [158, -11500000],
    [160, -7000000],
  ]);
  expect(opcoes.series[0]!.markLine!.data.map((m) => m.name)).toEqual([
    "Preço do ativo 165,09",
    "Gamma Flip 166,16",
    "Call Wall 175,00",
    "Put Wall 158,00",
  ]);
});

test("sem spot, Flip ou Walls, a linha não é desenhada", () => {
  expect(marcasDoOi(null, null)).toEqual([]);
  const gex = { ...posicionamentoFalso().gex!, flip: null, call_wall: null, put_wall: null };
  expect(marcasDoGex(null, gex)).toEqual([]);
  expect(marcasDoGex(165.09, gex).map((m) => m.valor)).toEqual([165.09]);
});

test("o eixo abre uma barra de folga em volta dos strikes e das linhas", () => {
  expect(faixaDoEixo([158, 160, 165, 170, 175], [])).toEqual([156, 177]);
  // uma linha fora dos strikes alarga o eixo para ela caber
  expect(faixaDoEixo([160, 165], marcasDoOi(180.5, null))).toEqual([155, 185.5]);
  // um strike só: folga de 1
  expect(faixaDoEixo([30], [])).toEqual([29, 31]);
});

test("a dica de cada barra mostra o strike e os dois lados", () => {
  const dados = posicionamentoFalso();
  const oi = opcoesOi(dados.oi_por_strike, []) as {
    tooltip: { formatter: (p: unknown) => string };
  };
  expect(oi.tooltip.formatter({ value: [165, 52000] })).toBe(
    "Strike R$ 165,00<br/>Calls: 52.000<br/>Puts: 24.000",
  );
  const gex = opcoesGex(dados.gex!.por_strike, []) as {
    tooltip: { formatter: (p: unknown) => string };
  };
  expect(gex.tooltip.formatter({ value: [165, 14000000] })).toBe(
    "Strike R$ 165,00<br/>GEX das calls: R$ 20,0 mi<br/>GEX das puts: R$ -6,0 mi<br/>Total: R$ 14,0 mi",
  );
  expect(oi.tooltip.formatter({ value: [999, 1] })).toBe("");
});

test("linhas próximas alternam a posição do rótulo, para não se sobreporem", () => {
  const marcas = marcasDoGex(168.47, {
    ...posicionamentoFalso().gex!,
    flip: null,
    call_wall: 169,
    put_wall: 168,
  });
  const posicoes = posicoesDosRotulos(marcas, [150, 210]);
  expect(new Set(posicoes).size).toBe(marcas.length);
});

test("linhas distantes mantêm a posição padrão do rótulo", () => {
  const marcas = marcasDoOi(150, 190);
  expect(posicoesDosRotulos(marcas, [140, 200])).toEqual(["insideEndTop", "insideStartTop"]);
});
