import { BarChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  TooltipComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useMemo } from "react";

import type { Gex, GexPorStrike, OiPorStrike } from "../api/posicionamento";
import {
  formatarData,
  formatarInteiro,
  formatarPreco,
  formatarReaisAbreviado,
  formatarVolume,
} from "../formatacao";
import { useGrafico } from "./useGrafico";

echarts.use([
  BarChart,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  TooltipComponent,
  CanvasRenderer,
]);

const COR_CALLS = "#5fbfb4";
const COR_PUTS = "#e5807e";
const COR_TEXTO = "#9aa3b2";

/** Uma linha vertical no gráfico, no preço `valor`; o rótulo leva o número exato. */
export type Marca = {
  valor: number;
  rotulo: string;
  cor: string;
  tracejado: "solid" | "dashed" | "dotted";
  rotuloEmbaixo: boolean;
};

export function marcasDoOi(spot: number | null, maxPain: number | null): Marca[] {
  const marcas: Marca[] = [];
  if (spot !== null)
    marcas.push({
      valor: spot,
      rotulo: `Preço do ativo ${formatarPreco(spot)}`,
      cor: "#e6e8ee",
      tracejado: "solid",
      rotuloEmbaixo: false,
    });
  if (maxPain !== null)
    marcas.push({
      valor: maxPain,
      rotulo: `Max Pain ${formatarPreco(maxPain)}`,
      cor: "#f9a825",
      tracejado: "dashed",
      rotuloEmbaixo: true,
    });
  return marcas;
}

export function marcasDoGex(spot: number | null, gex: Gex): Marca[] {
  const marcas: Marca[] = [];
  if (spot !== null)
    marcas.push({
      valor: spot,
      rotulo: `Preço do ativo ${formatarPreco(spot)}`,
      cor: "#e6e8ee",
      tracejado: "solid",
      rotuloEmbaixo: false,
    });
  if (gex.flip !== null)
    marcas.push({
      valor: gex.flip,
      rotulo: `Gamma Flip ${formatarPreco(gex.flip)}`,
      cor: "#1e88e5",
      tracejado: "dashed",
      rotuloEmbaixo: true,
    });
  if (gex.call_wall !== null)
    marcas.push({
      valor: gex.call_wall,
      rotulo: `Call Wall ${formatarPreco(gex.call_wall)}`,
      cor: "#b39ddb",
      tracejado: "dotted",
      rotuloEmbaixo: false,
    });
  if (gex.put_wall !== null)
    marcas.push({
      valor: gex.put_wall,
      rotulo: `Put Wall ${formatarPreco(gex.put_wall)}`,
      cor: "#f48fb1",
      tracejado: "dotted",
      rotuloEmbaixo: true,
    });
  return marcas;
}

/** Eixo dos preços: abre uma barra de folga em volta dos strikes e das linhas, para nenhuma ficar
 * cortada na borda. */
export function faixaDoEixo(strikes: number[], marcas: Marca[]): [number, number] {
  const ordenados = [...new Set(strikes)].sort((a, b) => a - b);
  let passo = Infinity;
  for (let i = 1; i < ordenados.length; i++)
    passo = Math.min(passo, (ordenados[i] as number) - (ordenados[i - 1] as number));
  if (!Number.isFinite(passo)) passo = 1;
  const todos = [...strikes, ...marcas.map((m) => m.valor)];
  const duasCasas = (v: number) => Math.round(v * 100) / 100;
  return [duasCasas(Math.min(...todos) - passo), duasCasas(Math.max(...todos) + passo)];
}

const POSICOES_ROTULO = ["insideEndTop", "insideMiddleTop", "insideStartTop"] as const;
type PosicaoRotulo = (typeof POSICOES_ROTULO)[number];

/** Posição do rótulo de cada linha, na ordem de ``marcas``: linhas a menos de 4% da faixa do eixo
 * uma da outra alternam topo, meio e base, para os rótulos não se sobreporem. */
export function posicoesDosRotulos(marcas: Marca[], faixa: [number, number]): PosicaoRotulo[] {
  const posicoes: PosicaoRotulo[] = marcas.map((m) =>
    m.rotuloEmbaixo ? "insideStartTop" : "insideEndTop",
  );
  const perto = (faixa[1] - faixa[0]) * 0.04;
  const ordem = marcas.map((_, i) => i).sort((a, b) => marcas[a]!.valor - marcas[b]!.valor);
  for (let k = 1; k < ordem.length; k++) {
    const anterior = ordem[k - 1]!;
    const atual = ordem[k]!;
    if (marcas[atual]!.valor - marcas[anterior]!.valor < perto) {
      const usada = POSICOES_ROTULO.indexOf(posicoes[anterior]!);
      posicoes[atual] = POSICOES_ROTULO[(usada + 1) % POSICOES_ROTULO.length]!;
    }
  }
  return posicoes;
}

function linhas(marcas: Marca[], faixa: [number, number]) {
  const posicoes = posicoesDosRotulos(marcas, faixa);
  return {
    symbol: "none",
    silent: true,
    data: marcas.map((m, i) => ({
      xAxis: m.valor,
      name: m.rotulo,
      lineStyle: { color: m.cor, type: m.tracejado, width: 1.5 },
      label: {
        show: true,
        formatter: m.rotulo,
        color: m.cor,
        // O fundo mantém o texto legível por cima das barras.
        backgroundColor: "#0f1115",
        padding: [2, 4],
        borderRadius: 3,
        position: posicoes[i],
      },
    })),
  };
}

type ParametroItem = { value: [number, number] };

function eixoDosPrecos(faixa: [number, number]) {
  return {
    type: "value",
    min: faixa[0],
    max: faixa[1],
    axisLabel: { formatter: (v: number) => formatarPreco(v), showMinLabel: false, showMaxLabel: false },
  };
}

export function opcoesOi(porStrike: OiPorStrike[], marcas: Marca[]): echarts.EChartsCoreOption {
  const faixa = faixaDoEixo(
    porStrike.map((p) => p.strike),
    marcas,
  );
  return {
    backgroundColor: "transparent",
    tooltip: {
      trigger: "item",
      confine: true,
      formatter: (parametro: unknown) => {
        const strike = (parametro as ParametroItem).value[0];
        const linha = porStrike.find((p) => p.strike === strike);
        if (linha === undefined) return "";
        return [
          `Strike R$ ${formatarPreco(strike)}`,
          `Calls: ${formatarInteiro(linha.calls)}`,
          `Puts: ${formatarInteiro(linha.puts)}`,
        ].join("<br/>");
      },
    },
    legend: { top: 0, textStyle: { color: COR_TEXTO } },
    grid: { left: 64, right: 24, top: 32, bottom: 32 },
    xAxis: eixoDosPrecos(faixa),
    yAxis: { type: "value", axisLabel: { formatter: (v: number) => formatarVolume(v) } },
    series: [
      {
        name: "Calls",
        type: "bar",
        itemStyle: { color: COR_CALLS },
        data: porStrike.map((p) => [p.strike, p.calls]),
        markLine: linhas(marcas, faixa),
      },
      {
        name: "Puts",
        type: "bar",
        itemStyle: { color: COR_PUTS },
        data: porStrike.map((p) => [p.strike, p.puts]),
      },
    ],
  };
}

export function opcoesGex(porStrike: GexPorStrike[], marcas: Marca[]): echarts.EChartsCoreOption {
  const faixa = faixaDoEixo(
    porStrike.map((p) => p.strike),
    marcas,
  );
  return {
    backgroundColor: "transparent",
    tooltip: {
      trigger: "item",
      confine: true,
      formatter: (parametro: unknown) => {
        const strike = (parametro as ParametroItem).value[0];
        const linha = porStrike.find((p) => p.strike === strike);
        if (linha === undefined) return "";
        return [
          `Strike R$ ${formatarPreco(strike)}`,
          `GEX das calls: ${formatarReaisAbreviado(linha.calls)}`,
          `GEX das puts: ${formatarReaisAbreviado(linha.puts)}`,
          `Total: ${formatarReaisAbreviado(linha.total)}`,
        ].join("<br/>");
      },
    },
    legend: { top: 0, textStyle: { color: COR_TEXTO } },
    grid: { left: 72, right: 24, top: 32, bottom: 32 },
    xAxis: eixoDosPrecos(faixa),
    yAxis: { type: "value", axisLabel: { formatter: (v: number) => formatarVolume(v) } },
    series: [
      {
        name: "GEX positivo (estabiliza)",
        type: "bar",
        barGap: "-100%",
        itemStyle: { color: COR_CALLS },
        data: porStrike.filter((p) => p.total > 0).map((p) => [p.strike, p.total]),
        markLine: linhas(marcas, faixa),
      },
      {
        name: "GEX negativo (amplifica)",
        type: "bar",
        barGap: "-100%",
        itemStyle: { color: COR_PUTS },
        data: porStrike.filter((p) => p.total < 0).map((p) => [p.strike, p.total]),
      },
    ],
  };
}

type PropsOi = {
  vencimento: string;
  porStrike: OiPorStrike[];
  spot: number | null;
  maxPain: number | null;
};

export function GraficoOi({ vencimento, porStrike, spot, maxPain }: PropsOi) {
  const div = useGrafico(
    useMemo(() => opcoesOi(porStrike, marcasDoOi(spot, maxPain)), [porStrike, spot, maxPain]),
  );
  return (
    <div
      ref={div}
      className="grafico-analise"
      role="img"
      aria-label={`OI por strike do vencimento ${formatarData(vencimento)}: barras de calls e puts, com o preço do ativo e o Max Pain`}
    />
  );
}

type PropsGex = {
  vencimento: string;
  porStrike: GexPorStrike[];
  spot: number | null;
  gex: Gex;
};

export function GraficoGex({ vencimento, porStrike, spot, gex }: PropsGex) {
  const div = useGrafico(
    useMemo(() => opcoesGex(porStrike, marcasDoGex(spot, gex)), [porStrike, spot, gex]),
  );
  return (
    <div
      ref={div}
      className="grafico-analise"
      role="img"
      aria-label={`GEX por strike do vencimento ${formatarData(vencimento)}: barras do total, com o preço do ativo, o Gamma Flip e as Walls`}
    />
  );
}
