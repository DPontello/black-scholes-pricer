import { pedir } from "./cliente";

/** Quantidades de opções (1 opção = 1 ação). Cobertas, travadas e descobertas são `null` quando o
 * arquivo não traz a coluna. */
export type ResumoOi = {
  calls: number;
  puts: number;
  cobertas: number | null;
  travadas: number | null;
  descobertas: number | null;
};

export type OiPorStrike = { strike: number; calls: number; puts: number };

/** `zona` são os strikes empatados no menor pagamento; `pagamento` é o total aos titulares em cada preço. */
export type MaxPain = {
  strike: number;
  zona: number[];
  pagamento: { preco: number; valor: number }[];
};

/** `variacao` é o OI de hoje menos o do arquivo anterior. */
export type VariacaoOi = {
  ticker: string;
  tipo: "call" | "put";
  strike: number;
  vencimento: string;
  oi: number;
  variacao: number;
};

/** GEX em reais por um movimento de 1% do ativo. */
export type GexPorStrike = { strike: number; calls: number; puts: number; total: number };

export type Gex = {
  total: number;
  convencao: string;
  regime: "estabilizador" | "amplificador";
  por_strike: GexPorStrike[];
  call_wall: number | null;
  put_wall: number | null;
  flip: number | null;
  metodo_flip: string;
};

/** Datas em AAAA-MM-DD. Sem posições, `motivo` vem preenchido e o resto vazio; sem GEX, `gex` é
 * `null` e `gex_motivo` diz por quê. */
export type PosicionamentoDoAtivo = {
  ativo: string;
  pregao_posicoes: string | null;
  pregao_anterior: string | null;
  pregao_cadeia: string | null;
  spot: number | null;
  motivo: string | null;
  vencimentos: string[];
  vencimento: string | null;
  oi: ResumoOi | null;
  oi_por_strike: OiPorStrike[];
  max_pain: MaxPain | null;
  maiores_variacoes: VariacaoOi[];
  gex: Gex | null;
  gex_motivo: string | null;
  avisos: string[];
};

export function posicionamento(ativo: string, vencimento?: string): Promise<PosicionamentoDoAtivo> {
  const consulta = vencimento === undefined ? "" : `?vencimento=${encodeURIComponent(vencimento)}`;
  return pedir(`/api/mercado/posicionamento/${encodeURIComponent(ativo)}${consulta}`);
}
