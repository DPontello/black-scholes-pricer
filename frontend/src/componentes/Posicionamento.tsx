import { useEffect, useState } from "react";

import { ErroApi } from "../api/cliente";
import { type Gex, type PosicionamentoDoAtivo, posicionamento } from "../api/posicionamento";
import {
  formatarData,
  formatarInteiro,
  formatarPreco,
  formatarReais,
  formatarReaisAbreviado,
} from "../formatacao";
import { Ajuda } from "./Ajuda";
import { GraficoGex, GraficoOi } from "./GraficoPosicionamento";

// O que a API manda em `convencao` e `metodo_flip` (o `.value` dos enums do domínio), em português.
const CONVENCOES: Record<string, string> = {
  dealer_comprado_calls_vendido_puts: "dealers comprados em calls e vendidos em puts",
  dealer_vendido_em_tudo: "dealers vendidos em calls e em puts",
};
const METODOS_FLIP: Record<string, string> = {
  grade_de_spots: "GEX total reavaliado numa grade de preços do ativo",
  acumulado_por_strike: "GEX acumulado por strike",
};
const REGIMES = {
  estabilizador: "os dealers tendem a segurar o preço",
  amplificador: "os dealers tendem a aumentar os movimentos",
};

type CartaoProps = { rotulo: string; valor: string; termo: string; detalhe?: string | undefined };

function Cartao({ rotulo, valor, termo, detalhe }: CartaoProps) {
  return (
    <div className="cartao">
      <span className="secundario">
        {rotulo} <Ajuda id={termo} />
      </span>
      <strong>{valor}</strong>
      {detalhe !== undefined && <span className="secundario">{detalhe}</span>}
    </div>
  );
}

function comSinal(v: number): string {
  return v > 0 ? `+${formatarInteiro(v)}` : formatarInteiro(v);
}

function textoDaOrigem(dados: PosicionamentoDoAtivo): string | null {
  if (dados.pregao_posicoes === null) return null;
  const comparado =
    dados.pregao_anterior === null ? "" : `, comparado com ${formatarData(dados.pregao_anterior)}`;
  return `Posições do pregão ${formatarData(dados.pregao_posicoes)} (arquivo da B3)${comparado}.`;
}

function textoDoGex(dados: PosicionamentoDoAtivo, gex: Gex): string {
  const convencao = CONVENCOES[gex.convencao] ?? gex.convencao;
  const metodo = METODOS_FLIP[gex.metodo_flip] ?? gex.metodo_flip;
  const preco =
    dados.spot === null || dados.pregao_cadeia === null
      ? ""
      : ` Preço do ativo ${formatarReais(dados.spot)}, da cadeia de fim de dia de ${formatarData(dados.pregao_cadeia)}.`;
  return `GEX pela convenção de ${convencao}; Gamma Flip pelo ${metodo}.${preco}`;
}

function Corpo({
  dados,
  atualizando,
  onVencimento,
}: {
  dados: PosicionamentoDoAtivo;
  atualizando: boolean;
  onVencimento: (vencimento: string) => void;
}) {
  const { oi, max_pain: maxPain, gex, vencimento } = dados;
  const origem = textoDaOrigem(dados);
  return (
    <>
      {origem !== null && <p className="secundario">{origem}</p>}
      {dados.motivo !== null && <p className="aviso">{dados.motivo}</p>}
      {dados.avisos.length > 0 && (
        <ul className="avisos">
          {dados.avisos.map((aviso) => (
            <li key={aviso} className="aviso">
              {aviso}
            </li>
          ))}
        </ul>
      )}
      {dados.motivo === null && (
        <>
          {dados.vencimentos.length > 0 && (
            <div className="vencimentos" role="group" aria-label="Vencimento do posicionamento">
              <span className="secundario">Vencimento:</span>
              {dados.vencimentos.map((v) => (
                <button
                  key={v}
                  type="button"
                  aria-pressed={v === vencimento}
                  onClick={() => onVencimento(v)}
                >
                  {formatarData(v)}
                </button>
              ))}
              {atualizando && <span className="secundario">Atualizando…</span>}
            </div>
          )}
          <div className="cartoes">
            {oi !== null && (
              <>
                <Cartao rotulo="OI de calls" valor={formatarInteiro(oi.calls)} termo="open-interest" />
                <Cartao rotulo="OI de puts" valor={formatarInteiro(oi.puts)} termo="open-interest" />
                <Cartao
                  rotulo="Cobertas"
                  valor={formatarInteiro(oi.cobertas)}
                  termo="cobertas-travadas-descobertas"
                />
                <Cartao
                  rotulo="Travadas"
                  valor={formatarInteiro(oi.travadas)}
                  termo="cobertas-travadas-descobertas"
                />
                <Cartao
                  rotulo="Descobertas"
                  valor={formatarInteiro(oi.descobertas)}
                  termo="cobertas-travadas-descobertas"
                />
              </>
            )}
            {maxPain !== null && (
              <Cartao
                rotulo="Max Pain"
                valor={formatarReais(maxPain.strike)}
                termo="max-pain"
                detalhe={
                  maxPain.zona.length > 1
                    ? `empate entre ${maxPain.zona.map((s) => formatarPreco(s)).join(", ")}`
                    : undefined
                }
              />
            )}
          </div>
          {vencimento !== null && dados.oi_por_strike.length > 0 && (
            <>
              <h2>OI por strike</h2>
              <GraficoOi
                vencimento={vencimento}
                porStrike={dados.oi_por_strike}
                spot={dados.spot}
                maxPain={maxPain === null ? null : maxPain.strike}
              />
            </>
          )}
          {dados.gex_motivo !== null && <p className="aviso">{dados.gex_motivo}</p>}
          {gex !== null && (
            <>
              <div className="cartoes">
                <Cartao
                  rotulo="GEX total"
                  valor={formatarReaisAbreviado(gex.total)}
                  termo="gex"
                  detalhe="todos os vencimentos"
                />
                <Cartao
                  rotulo="Regime do GEX"
                  valor={gex.regime}
                  termo="gex"
                  detalhe={REGIMES[gex.regime]}
                />
                <Cartao
                  rotulo="Gamma Flip"
                  valor={gex.flip === null ? "—" : formatarReais(gex.flip)}
                  termo="gamma-flip"
                  detalhe={
                    gex.flip === null ? "sem cruzamento do zero na faixa" : "todos os vencimentos"
                  }
                />
                <Cartao
                  rotulo="Call Wall"
                  valor={gex.call_wall === null ? "—" : formatarReais(gex.call_wall)}
                  termo="call-wall"
                  detalhe="no vencimento escolhido"
                />
                <Cartao
                  rotulo="Put Wall"
                  valor={gex.put_wall === null ? "—" : formatarReais(gex.put_wall)}
                  termo="put-wall"
                  detalhe="no vencimento escolhido"
                />
              </div>
              <p className="secundario">{textoDoGex(dados, gex)}</p>
              {vencimento !== null && gex.por_strike.length > 0 && (
                <>
                  <h2>GEX por strike</h2>
                  <GraficoGex
                    vencimento={vencimento}
                    porStrike={gex.por_strike}
                    spot={dados.spot}
                    gex={gex}
                  />
                </>
              )}
            </>
          )}
          {dados.pregao_anterior !== null && (
            <>
              <h2>Maiores variações de OI</h2>
              {dados.maiores_variacoes.length === 0 ? (
                <p className="secundario">Sem variação de OI neste vencimento entre os dois pregões.</p>
              ) : (
                <table className="tabela-variacoes">
                  <thead>
                    <tr>
                      <th>Série</th>
                      <th>Tipo</th>
                      <th className="num">Strike</th>
                      <th>Vence</th>
                      <th className="num">OI</th>
                      <th className="num">Variação</th>
                    </tr>
                  </thead>
                  <tbody>
                    {dados.maiores_variacoes.map((v) => (
                      <tr key={v.ticker}>
                        <td>{v.ticker}</td>
                        <td>{v.tipo === "call" ? "Call" : "Put"}</td>
                        <td className="num">{formatarPreco(v.strike)}</td>
                        <td>{formatarData(v.vencimento)}</td>
                        <td className="num">{formatarInteiro(v.oi)}</td>
                        <td className="num">{comSinal(v.variacao)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </>
          )}
        </>
      )}
    </>
  );
}

function PosicionamentoCarregado({ ativo }: { ativo: string }) {
  const [dados, setDados] = useState<PosicionamentoDoAtivo | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [vencimento, setVencimento] = useState<string | undefined>(undefined);
  const [atualizando, setAtualizando] = useState(true);

  useEffect(() => {
    let cancelado = false;
    setAtualizando(true);
    posicionamento(ativo, vencimento)
      .then((novo) => {
        if (cancelado) return;
        setDados(novo);
        setErro(null);
        setAtualizando(false);
      })
      .catch((e: unknown) => {
        if (cancelado) return;
        setErro(e instanceof ErroApi ? e.mensagem : "Não foi possível ler o posicionamento do ativo.");
        setAtualizando(false);
      });
    return () => {
      cancelado = true;
    };
  }, [ativo, vencimento]);

  return (
    <section className="posicionamento" aria-label={`Posicionamento de ${ativo}`}>
      {erro !== null && (
        <p className="erro" role="alert">
          {erro}
        </p>
      )}
      {dados === null ? (
        erro === null && <p className="secundario">Lendo o posicionamento de {ativo}…</p>
      ) : (
        <Corpo dados={dados} atualizando={atualizando} onVencimento={setVencimento} />
      )}
    </section>
  );
}

// `key`: trocar de ativo recomeça do zero, sem herdar o vencimento escolhido no anterior.
export function Posicionamento({ ativo }: { ativo: string }) {
  return <PosicionamentoCarregado key={ativo} ativo={ativo} />;
}
