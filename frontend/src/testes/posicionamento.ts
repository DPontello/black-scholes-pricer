import type { PosicionamentoDoAtivo } from "../api/posicionamento";

export function posicionamentoFalso(
  extra: Partial<PosicionamentoDoAtivo> = {},
): PosicionamentoDoAtivo {
  return {
    ativo: "BOVA11",
    pregao_posicoes: "2026-12-08",
    pregao_anterior: "2026-12-05",
    pregao_cadeia: "2026-12-08",
    spot: 165.09,
    motivo: null,
    vencimentos: ["2026-12-18", "2027-01-15"],
    vencimento: "2026-12-18",
    oi: { calls: 120000, puts: 90000, cobertas: 70000, travadas: null, descobertas: 20000 },
    oi_por_strike: [
      { strike: 158, calls: 4000, puts: 26000 },
      { strike: 160, calls: 10000, puts: 30000 },
      { strike: 165, calls: 52000, puts: 24000 },
      { strike: 170, calls: 34000, puts: 8000 },
      { strike: 175, calls: 20000, puts: 2000 },
    ],
    max_pain: {
      strike: 165,
      zona: [165],
      pagamento: [
        { preco: 160, valor: 3100000 },
        { preco: 165, valor: 2400000 },
        { preco: 170, valor: 2900000 },
      ],
    },
    maiores_variacoes: [
      {
        ticker: "BOVAL165",
        tipo: "call",
        strike: 165,
        vencimento: "2026-12-18",
        oi: 52000,
        variacao: 4000,
      },
      {
        ticker: "BOVAX160",
        tipo: "put",
        strike: 160,
        vencimento: "2026-12-18",
        oi: 30000,
        variacao: -2500,
      },
    ],
    gex: {
      total: -69400000,
      convencao: "dealer_comprado_calls_vendido_puts",
      regime: "amplificador",
      por_strike: [
        { strike: 158, calls: 500000, puts: -12000000, total: -11500000 },
        { strike: 160, calls: 1000000, puts: -8000000, total: -7000000 },
        { strike: 165, calls: 20000000, puts: -6000000, total: 14000000 },
        { strike: 170, calls: 9000000, puts: -1000000, total: 8000000 },
        { strike: 175, calls: 30000000, puts: 0, total: 30000000 },
      ],
      call_wall: 175,
      put_wall: 158,
      flip: 166.16,
      metodo_flip: "grade_de_spots",
    },
    gex_motivo: null,
    avisos: [],
    ...extra,
  };
}
