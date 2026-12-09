import { fireEvent, render as renderBase, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { expect, test } from "vitest";

import type { PosicionamentoDoAtivo } from "../api/posicionamento";
import { simularFetch } from "../testes/fetchFalso";
import { posicionamentoFalso } from "../testes/posicionamento";
import { Posicionamento } from "./Posicionamento";

// Os "?" dos rótulos são links: o componente precisa de um roteador em volta.
function render(ui: ReactElement) {
  return renderBase(ui, { wrapper: MemoryRouter });
}

const URL_BOVA = "/api/mercado/posicionamento/BOVA11";

function api(dados: PosicionamentoDoAtivo = posicionamentoFalso()) {
  return simularFetch((url) => (url === URL_BOVA ? { corpo: dados } : undefined));
}

function cartao(rotulo: string): string | null | undefined {
  return screen.getByText(rotulo).parentElement?.querySelector("strong")?.textContent;
}

test("os cartões mostram o OI, o Max Pain, o GEX, o regime, o Gamma Flip e as Walls", async () => {
  api();
  render(<Posicionamento ativo="BOVA11" />);
  await screen.findByText("OI de calls");
  expect(screen.getByText("Posições do pregão 08/12/2026 (arquivo da B3), comparado com 05/12/2026.")).toBeTruthy();
  expect(cartao("OI de calls")).toBe("120.000");
  expect(cartao("OI de puts")).toBe("90.000");
  expect(cartao("Cobertas")).toBe("70.000");
  expect(cartao("Travadas")).toBe("—");
  expect(cartao("Descobertas")).toBe("20.000");
  expect(cartao("Max Pain")).toBe("R$ 165,00");
  expect(cartao("GEX total")).toBe("R$ -69,4 mi");
  expect(cartao("Regime do GEX")).toBe("amplificador");
  expect(cartao("Gamma Flip")).toBe("R$ 166,16");
  expect(cartao("Call Wall")).toBe("R$ 175,00");
  expect(cartao("Put Wall")).toBe("R$ 158,00");
  expect(screen.getByText(/dealers comprados em calls e vendidos em puts/)).toBeTruthy();
  // O Testing Library troca o espaço que não quebra por um espaço comum ao casar o texto.
  expect(screen.getByText(/Preço do ativo R\$ 165,09, da cadeia de fim de dia de 08\/12\/2026/)).toBeTruthy();
});

test("os dois gráficos e a tabela de maiores variações aparecem com o pregão anterior", async () => {
  api();
  render(<Posicionamento ativo="BOVA11" />);
  expect(await screen.findByRole("img", { name: /OI por strike do vencimento 18\/12\/2026/ })).toBeTruthy();
  expect(screen.getByRole("img", { name: /GEX por strike do vencimento 18\/12\/2026/ })).toBeTruthy();
  const tabela = within(screen.getByRole("table"));
  expect(tabela.getByText("BOVAL165")).toBeTruthy();
  const linhas = tabela.getAllByRole("row").map((l) => l.textContent);
  expect(linhas[1]).toContain("+4.000");
  expect(linhas[2]).toContain("-2.500");
  expect(linhas[2]).toContain("Put");
});

test("sem pregão anterior não há tabela de variações", async () => {
  api(posicionamentoFalso({ pregao_anterior: null, maiores_variacoes: [] }));
  render(<Posicionamento ativo="BOVA11" />);
  await screen.findByText("OI de calls");
  expect(screen.getByText("Posições do pregão 08/12/2026 (arquivo da B3).")).toBeTruthy();
  expect(screen.queryByRole("table")).toBeNull();
  expect(screen.queryByText("Maiores variações de OI")).toBeNull();
});

test("sem GEX, o motivo aparece no lugar dos cartões de GEX e o OI segue", async () => {
  api(
    posicionamentoFalso({
      gex: null,
      gex_motivo: "falta o COTAHIST de 08/12/2026: o GEX daquele pregão fica sem IV",
    }),
  );
  render(<Posicionamento ativo="BOVA11" />);
  expect(await screen.findByText(/falta o COTAHIST de 08\/12\/2026/)).toBeTruthy();
  expect(cartao("OI de calls")).toBe("120.000");
  expect(cartao("Max Pain")).toBe("R$ 165,00");
  expect(screen.queryByText("GEX total")).toBeNull();
  expect(screen.queryByText("Regime do GEX")).toBeNull();
  expect(screen.queryByText("Gamma Flip")).toBeNull();
  expect(screen.queryByRole("img", { name: /GEX por strike/ })).toBeNull();
  expect(screen.getByRole("img", { name: /OI por strike/ })).toBeTruthy();
});

test("Gamma Flip e Walls ausentes ficam em branco, sem número inventado", async () => {
  const base = posicionamentoFalso();
  api(posicionamentoFalso({ gex: { ...base.gex!, flip: null, call_wall: null, put_wall: null } }));
  render(<Posicionamento ativo="BOVA11" />);
  await screen.findByText("GEX total");
  expect(cartao("Gamma Flip")).toBe("—");
  expect(cartao("Call Wall")).toBe("—");
  expect(cartao("Put Wall")).toBe("—");
});

test("sem posições, só o motivo aparece", async () => {
  api(
    posicionamentoFalso({
      pregao_posicoes: null,
      pregao_anterior: null,
      pregao_cadeia: null,
      spot: null,
      motivo: "sem arquivo de Posições em Aberto importado",
      vencimentos: [],
      vencimento: null,
      oi: null,
      oi_por_strike: [],
      max_pain: null,
      maiores_variacoes: [],
      gex: null,
    }),
  );
  render(<Posicionamento ativo="BOVA11" />);
  expect(await screen.findByText("sem arquivo de Posições em Aberto importado")).toBeTruthy();
  expect(screen.queryByText("OI de calls")).toBeNull();
  expect(screen.queryByRole("group", { name: "Vencimento do posicionamento" })).toBeNull();
  expect(screen.queryByRole("img")).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("os avisos aparecem em lista, sem quebrar a tela", async () => {
  api(posicionamentoFalso({ avisos: ["2 séries sem IV ficaram fora do GEX"] }));
  render(<Posicionamento ativo="BOVA11" />);
  expect(await screen.findByText("2 séries sem IV ficaram fora do GEX")).toBeTruthy();
  expect(cartao("GEX total")).toBe("R$ -69,4 mi");
});

test("trocar o vencimento pede a API com ?vencimento=", async () => {
  const pedidos: string[] = [];
  simularFetch((url) => {
    pedidos.push(url);
    if (url === URL_BOVA) return { corpo: posicionamentoFalso() };
    if (url === `${URL_BOVA}?vencimento=2027-01-15`)
      return {
        corpo: posicionamentoFalso({
          vencimento: "2027-01-15",
          oi: { calls: 5000, puts: 7000, cobertas: null, travadas: null, descobertas: null },
        }),
      };
    return undefined;
  });
  render(<Posicionamento ativo="BOVA11" />);
  await screen.findByText("OI de calls");
  expect(screen.getByRole("button", { name: "18/12/2026" }).getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: "15/01/2027" }));
  await waitFor(() => expect(cartao("OI de calls")).toBe("5.000"));
  expect(pedidos).toEqual([URL_BOVA, `${URL_BOVA}?vencimento=2027-01-15`]);
  expect(screen.getByRole("button", { name: "15/01/2027" }).getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByRole("button", { name: "18/12/2026" }).getAttribute("aria-pressed")).toBe("false");
});

test("trocar de ativo não leva o vencimento escolhido junto", async () => {
  const pedidos: string[] = [];
  simularFetch((url) => {
    pedidos.push(url);
    return { corpo: posicionamentoFalso() };
  });
  const { rerender } = renderBase(<Posicionamento ativo="BOVA11" />, { wrapper: MemoryRouter });
  await screen.findByText("OI de calls");
  fireEvent.click(screen.getByRole("button", { name: "15/01/2027" }));
  await waitFor(() => expect(pedidos).toHaveLength(2));
  rerender(<Posicionamento ativo="PETR4" />);
  await waitFor(() => expect(pedidos).toHaveLength(3));
  expect(pedidos[2]).toBe("/api/mercado/posicionamento/PETR4");
});

test("erro da API aparece no lugar do posicionamento", async () => {
  simularFetch(() => ({
    status: 422,
    corpo: { erro: "InvalidDomainValueError", mensagem: "BOVA11: vencimento sem posições" },
  }));
  render(<Posicionamento ativo="BOVA11" />);
  expect((await screen.findByRole("alert")).textContent).toBe("BOVA11: vencimento sem posições");
  expect(screen.queryByText("OI de calls")).toBeNull();
});
