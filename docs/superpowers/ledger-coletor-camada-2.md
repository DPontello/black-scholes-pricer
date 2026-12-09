# Ledger — Coletor Camada 2 (Open Interest, GEX, Max Pain)

Branch `feat/coletor-camada-2`, a partir da `development` (`6e4520b`). Spec:
[`specs/2026-12-09-coletor-camada-2-design.md`](specs/2026-12-09-coletor-camada-2-design.md).
Plano: [`plans/2026-12-09-coletor-camada-2.md`](plans/2026-12-09-coletor-camada-2.md).

## Sprint 0 — o layout do arquivo (09/12)

- Fonte: glossário oficial da B3 "Posições em Aberto em Derivativos (Listado)"
  (`DerivativesOpenPositionFile 2023.pdf`, versão 1.1 de 05/10/2023), na página de glossários
  <https://www.b3.com.br/pt_br/market-data-e-indices/servicos-de-dados/market-data/consultas/boletim-diario/dados-publicos-de-produtos-listados-e-de-balcao/>.
- O arquivo é **CSV, um por pregão**, divulgado depois do pregão, com 17 colunas:
  `RptDt`, `TckrSymb`, `ISIN`, `Asst`, `XprtnCd`, `SgmtNm`, `OpnIntrst`, `VartnOpnIntrst`,
  `DstrbtnId`, `CvrdQty` (coberta), `TtlBlckdPos` (travada), `UcvrdQty` (descoberta), `TtlPos`,
  `BrrwrQty`, `LndrQty`, `CurQty`, `FwdPric`.
- **A separação descoberta/travada/coberta vem no próprio arquivo** (spec §5, itens 2 e 3
  resolvidos: não precisa de segundo boletim).
- O arquivo **não traz tipo, strike nem vencimento** da opção: vêm do Cadastro de Instrumentos
  pelo `TckrSymb`.
- Não conferido: nenhum arquivo real neste PC (a pasta Downloads só tem COTAHIST e cadastro de
  28/10). Separador, encoding, nome do arquivo e se `OpnIntrst` vem vazio em opções sobre ações
  (a brapi diz que sim, e usa `TtlPos`) ficam a conferir no primeiro arquivo real.

## Rulings provisórios (Claude, 09/12 — autor ausente, pediu para não perguntar)

Cada um é parâmetro no código; trocar é mudar o padrão, sem refazer conta.

- Ruling provisório (sinal do GEX, spec §3.2 e §5.1): padrão `DEALER_LONG_CALLS_SHORT_PUTS`
  (call +, put −), a convenção usual; `DEALER_SHORT_ALL` disponível. Custo se errado: o sinal do
  GEX total e o "regime" invertem nas puts.
- Ruling provisório (Gamma Flip, spec §3.2 e §5.5): padrão `SPOT_GRID` (GEX total reavaliado
  numa grade de ±20% do spot, 200 passos; o cruzamento mais perto do spot); `CUMULATIVE_BY_STRIKE`
  disponível. Sem cruzamento, `None`. Custo se errado: o Flip muda de lugar.
- Ruling provisório (Walls): pelo GEX por strike. Call Wall = strike ≥ spot de maior GEX de
  calls; Put Wall = strike ≤ spot de maior |GEX| de puts.
- Ruling provisório (quantidade): `OpnIntrst` quando > 0; senão `TtlPos`. Multiplicador 1
  (cada opção vale 1 ação).
- Ruling provisório (ledger): este ledger é próprio da branch, para não conflitar com o
  `ledger-melhorias.md` da `feat/book-sinal-de-vol`, ainda não mergeada.

## Rodada 1 — domínio e importação

Feito em 09/12, sem commit (regra do autor), no working tree da `feat/coletor-camada-2`:

- Tasks 1–3, domínio (`domain/positioning/`): `SeriesPosition`; `oi_by_strike` e `oi_change`;
  `max_pain` (zona de empate, pagamento por preço); `series_gex`, `gex_by_strike`, `total_gex`,
  `call_wall`, `put_wall` e `gamma_flip` (os dois métodos). 79 testes, 100% de cobertura.
  - Ruling (implementação): as Walls usam |GEX|, para valer também em `DEALER_SHORT_ALL`; empate
    fica com o strike mais perto do spot; strike sem OI não aparece no GEX por strike.
  - Ruling (implementação): o Max Pain não filtra vencimento: quem chama passa as séries de um
    vencimento só.
- Task 4, parser (`b3files/open_positions.py`): `load_open_positions` (leitura tolerante, como o
  cadastro) e `option_positions` (liga ao cadastro pelo ticker). 41 testes.
  - Ruling (implementação): ticker repetido com quantidades divergentes fica fora, com motivo
    (mesmo critério do cadastro); linhas idênticas valem uma.
  - Os motivos saem agregados por contagem ("séries fora do cadastro: N"); número alto indica
    cadastro velho em relação ao arquivo.
- Task 5, biblioteca e Downloads: `B3FileKind.POSICOES` reconhecido pelo cabeçalho
  (`RptDt`, `TckrSymb`, `TtlPos`), guardado em `posicoes/`, com `latest_positions()` e
  `positions_files()`; a pasta Downloads importa `DerivativesOpenPosition*.csv`; a tela de
  Arquivos da B3 mostra o tipo "Posições em Aberto".
- Checagens (09/12, Windows, Python 3.14 do venv): pytest completo 5932 passando, 23 pulados,
  cobertura 98,56%; mypy, ruff check, ruff format e import-linter limpos; frontend
  `verificar` (tsc + vitest) 325 passando.
- Não conferido: nenhum arquivo real da B3 (premissas da Sprint 0 acima).

## Pendências ao fim da rodada 1 (itens 1 e 2 feitos na rodada 2)

1. Serviço de aplicação: as posições do último arquivo + o COTAHIST do mesmo pregão (IV por
   série, spot, CDI do perfil) → OI por strike, Max Pain por vencimento, GEX, Walls e Flip;
   sem o COTAHIST do pregão, GEX com o motivo (spec §3.2).
2. API e telas (OI, GEX), com rótulo de origem e pregão; aviso dos dias faltantes (spec §0).
3. Fluxo por investidor: fonte ainda não localizada (spec §2).
4. Confirmar com o autor os Rulings provisórios e, com o primeiro arquivo real, as premissas
   da Sprint 0.

## Rodada 2 — serviço, API e tela (feita em 09/12, sem commit)

- Ruling provisório (cadeia do GEX): a de fim de dia (`EndOfDayMarket`, como o Book); IV de cada
  série = IV do smile do vencimento no strike. Série fora da faixa do smile fica fora do GEX, com
  aviso da contagem.
- Ruling provisório (pregão): cadeia de outro pregão que não o `RptDt` do arquivo → sem GEX, com
  as duas datas no motivo; OI e Max Pain seguem. Nesse caso o spot também não é mostrado.
- Ruling provisório (escopo): GEX total, regime e Flip com todos os vencimentos; GEX por strike,
  Walls, OI por strike e Max Pain no vencimento escolhido (padrão: o mais próximo com OI).
- Ruling provisório (regime): GEX total > 0 → "estabilizador"; ≤ 0 → "amplificador".
- Ruling (implementação): o arquivo "anterior" da variação de OI é o mais recente com pregão
  menor que o do último (reimportar o mesmo pregão com outro nome não zera a variação); dentro de
  um arquivo valem só as linhas do maior `RptDt`; anterior ilegível ou sem séries do ativo vira
  aviso, sem comparação.
- Ruling (implementação): convenção de sinal e método do Flip são parâmetros do
  `PositioningService`.
- Feito: porta `OpenPositionsPort` + `LibraryOpenPositions`; `PositioningService`; rota
  `GET /api/mercado/posicionamento/{ativo}?vencimento=AAAA-MM-DD`; aba "Posicionamento" no
  Mercado (origem, seletor de vencimento, cartões de OI e GEX, gráficos de OI e de GEX por strike
  com spot, Max Pain, Flip e Walls, maiores variações, motivos e avisos); sete termos novos no
  glossário do Aprender; frase da aba em "Telas do app".
- Ponta a ponta (09/12, app com pasta de configuração temporária, COTAHIST e cadastro reais de
  28/10 e um arquivo de posições **sintético** de 28/10 para BOVA11): a API e a tela mostram OI,
  coberta/travada/descoberta, Max Pain, GEX total, regime, Walls e os dois gráficos.
  - Achado: com um único pregão no COTAHIST, 140 de 292 séries ficaram sem IV no smile (fora da
    faixa dos strikes com cotação) e saíram do GEX. É o comportamento previsto (sem IV inventada),
    mas no uso real pode tirar strikes distantes do GEX; avaliar com o arquivo real.
  - Achado: rótulos das linhas do gráfico de GEX se sobrepõem quando spot e Walls estão a R$ 1
    entre si.
  - Corrigido no mesmo dia: linhas a menos de 4% da faixa do eixo alternam o rótulo entre topo,
    meio e base (`posicoesDosRotulos`, com teste); conferido na tela.
- Checagens finais (09/12): pytest completo 5998 passando, 23 pulados, cobertura 98,59%; mypy,
  ruff check, ruff format e import-linter limpos; frontend `verificar` 343 passando; build ok.
