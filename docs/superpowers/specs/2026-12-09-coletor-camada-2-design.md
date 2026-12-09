# Coletor Camada 2 — Open Interest, GEX, Max Pain e Fluxo — desenho (2026-12-09)

> Especificação para levar ao Claude Code. Cobre a "Camada 2" do painel: ler o
> arquivo de posições em aberto de derivativos da B3 e, a partir dele, calcular e
> exibir Open Interest (descoberta/travada/coberta), GEX e perfil de gamma,
> Gamma Flip, Call Wall, Put Wall, Max Pain, e o gráfico de Fluxo por tipo de
> investidor. Benchmark de referência: TradingHub (ver o Claude Doc "Benchmark
> TradingHub"; link a incluir aqui). As regras marcadas **(autor, 09/12)** foram decididas pelo autor;
> as marcadas **DECISÃO pendente** NÃO devem ser assumidas — viram enquete e
> Ruling no ledger antes de implementar.

## 0. Decisão do autor (09/12) — download fica manual

- **O download automático do arquivo de posições em aberto fica FORA do escopo.**
  O autor baixa o arquivo manualmente (na prática, toda semana). O coletor
  **só importa da pasta Downloads**, exatamente como o COTAHIST e o cadastro já
  fazem hoje (ADR-0006). **Sem tarefa no Agendador do Windows** para esse arquivo;
  sem contorno de CAPTCHA; sem requisição HTTP à B3.
- Consequência a registrar como extensão da ADR-0006: a vedação de coleta
  automatizada e o download manual, já decididos para COTAHIST e cadastro, passam
  a valer também para o arquivo de posições em aberto e para o de participação de
  investidores. **Ratificar como Ruling no ledger** (e, se o autor quiser, emendar
  a ADR-0006).
- **Risco assumido pelo autor, a deixar explícito na tela:** a B3 mantém só ~10
  dias de histórico desse arquivo (ADR-0006, link da B3). Download semanal dá o
  retrato **atual** (GEX, Walls, Max Pain do último arquivo) sem problema, mas a
  **série dia a dia** (variação de OI, "o que mudou desde ontem") terá buracos nos
  dias não baixados. O painel mostra o que tem e marca o buraco com o motivo,
  nunca inventa o dia faltante.
- **O buraco é evitável:** se cada pregão é um arquivo e a B3 guarda ~10 dias,
  baixar na semana os arquivos de **todos** os pregões dela (não só o mais
  recente) fecha a série dia a dia. O aviso da tela deve dizer isso. Confirmar na
  Sprint 0 que é um arquivo por pregão.

## 1. Escopo

Três entregas, todas sobre o arquivo de posições em aberto já na biblioteca:

1. **Open Interest:** OI por série e por strike, separação descoberta/travada/
   coberta, Max Pain, e a comparação com o arquivo anterior (variação de OI).
2. **GEX e perfil de gamma:** GEX total e por strike, Gamma Flip, Call Wall,
   Put Wall, decomposição Call/Put/Total. Usa as gregas que o motor já calcula.
3. **Fluxo:** saldo por tipo de investidor (estrangeiro, institucional, pessoa
   física, instituição financeira, outros), acumulado e diário, do arquivo de
   participação de investidores (defasagem D+2). **Fonte ainda não localizada**
   (§2): esta entrega não segura as outras duas; se a Sprint 0 não achar o
   arquivo, sai do escopo.

Fora do escopo: download automático (§0), mercado EUA, scanners de renda por CDI
(ficam para depois; ver o Benchmark). O simulador e as gregas já existem.

## 2. Entrada — arquivos da B3 (layout A CONFIRMAR)

Mesma disciplina da ADR-0006: **o layout se confirma no primeiro arquivo real**,
numa auditoria de leitura antes de escrever o parser.

- **Posições em Aberto em Derivativos (Listado).** Citado no aviso "Dados para
  download" da B3 (de 2019: gratuito, ~10 dias de histórico); em 09/12/2026 os
  boletins de contratos em aberto estavam na página "Pesquisa por pregão" (por
  exemplo, "Atualização de Contratos em Aberto"). Confirmar qual dos dois é o
  arquivo por série. **Sprint 0 (auditoria, só leitura):**
  abrir um arquivo real e registrar, com entrada → saída:
  - formato (CSV? largura fixa? zip?), encoding e identificação do pregão;
  - como a série de opção é identificada (ticker, ISIN) e ligada ao ativo-objeto;
  - o campo de quantidade em aberto e **a unidade** (opções, em que cada uma
    vale 1 ação, ou lotes): define o multiplicador do GEX (§3.2);
  - **se o arquivo traz a separação descoberta / travada / coberta** ou se ela
    vem de outro boletim. O TradingHub exibe as três, então é obtível — confirmar
    a fonte. **DECISÃO pendente** se precisar de um segundo arquivo.
- **Participação dos investidores.** Confirmar formato, os cinco grupos e a
  defasagem D+2. **Sprint 0.** Em 09/12/2026 o arquivo não foi achado nas páginas
  da B3 consultadas; o Fluxo do benchmark é do mercado à vista (contra o IBOV),
  não de opções. Pode não haver fonte: nesse caso o Fluxo sai do escopo (§1).

O importador novo segue o padrão do `DownloadsImporter`
(`adapters/outbound/b3files/downloads.py`): reconhece o nome pelo regex `_NOME_B3`
(estender), espera o arquivo parar de mudar antes de importar, e guarda na
`B3FileLibrary`. O cache é sqlite por arquivo, como o COTAHIST
(`cotahist/session.py`, `vol_history.py`). Nada de dado real da B3 no repositório.

## 3. Contas (fórmulas)

As gregas vêm do kernel já testado (`domain/kernel/black_scholes.py`); as contas
abaixo são módulos puros no domínio (`domain/`, stdlib-only, import-linter).

### 3.1 Max Pain
Para cada preço candidato P (os candidatos são os strikes do vencimento), o
pagamento total aos titulares no vencimento é
`soma_calls OI_c · max(P − K_c, 0)` + `soma_puts OI_p · max(K_p − P, 0)`,
somando todas as séries do vencimento, cada uma com o seu strike K_c ou K_p.
**Max Pain** é o P que minimiza esse total. Expor também a **zona** de K's
empatados (como o benchmark). Determinístico, sem premissa de sinal.

### 3.2 GEX e perfil de gamma — **DECISÃO pendente (convenção de sinal)**
GEX por série ≈ `gamma · OI · multiplicador · S² · 0,01` (exposição a um movimento
de 1%). O **sinal por série depende da convenção de posicionamento do dealer**
(ex.: dealer comprado em calls e vendido em puts, vs. dealer vendido em gamma).
O benchmark assume uma; o Painel **não deve assumir** — vira enquete, a escolhida
rotulada na tela, como todo número do Painel tem rótulo de origem.
- **GEX total** = soma por série.
- **Perfil de gamma e Gamma Flip — DECISÃO pendente (definição).** Duas leituras
  dão números diferentes:
  (a) GEX acumulado por strike, e o Flip onde o acumulado cruza zero (o Flip cai
  entre strikes);
  (b) GEX total recalculado para uma grade de preços hipotéticos do ativo (o
  gamma de cada série reavaliado em cada preço), e o Flip onde esse total cruza
  zero. É a definição mais comum, e o benchmark parece usá-la (Flip R$ 166,16 em
  08/12, que não é strike).
- **Call Wall** = strike de maior gamma/OI de calls acima do spot; **Put Wall** =
  maior gamma/OI de puts abaixo do spot.
- **Multiplicador:** cada opção da B3 vale 1 ação. Se a Sprint 0 confirmar que a
  quantidade em aberto vem em opções, o multiplicador é **1**. O `AllcnRndLot` do
  cadastro é o **lote de negociação** (100 em ações, 1 em ETF; ADR-0006), não o
  tamanho do contrato: usá-lo como multiplicador inflaria em 100 vezes o GEX das
  ações, e só BOVA11 sairia certo.
- **Insumos do mesmo pregão:** o gamma de cada série precisa da IV da série e do
  spot **no pregão do arquivo de posições**, ou seja, do COTAHIST desse pregão na
  biblioteca. Sem ele, o GEX daquele pregão sai com o motivo ("falta o COTAHIST
  de dd/mm"), nunca com IV ou spot de outro dia. O Max Pain e o OI não dependem
  disso.

### 3.3 Descoberta / travada / coberta
Conforme a fonte confirmada na Sprint 0. Se vier pronta no arquivo, só ler; se não,
derivar da regra do boletim correspondente e **rotular a origem**.

## 4. Saída

- O Painel **só lê o resultado pronto** do cache; o coletor calcula e guarda GEX,
  Flip, Walls, Max Pain e os agregados de OI ao importar. Isso é um padrão novo:
  hoje o cache (`vol_history.sqlite`) guarda a vol por pregão, mas o IV Rank e o
  percentil são calculados na hora da consulta (`MarketAnalysisService`).
- Telas espelhando o benchmark (sem copiar código dele): OI (cards + por strike +
  Max Pain + chain + variação), GEX (cards + perfil + decomposição + maiores
  strikes), Fluxo (saldo por investidor contra o IBOV). Cada número com rótulo de
  origem e o pregão do arquivo. Gráficos com a mesma lib do resto do app (ECharts).

## 5. Pontos a decidir antes de implementar (enquete → Ruling)

1. Convenção de sinal do GEX (§3.2).
2. Fonte da separação descoberta/travada/coberta (§2, §3.3).
3. Se o arquivo de posições em aberto exige um segundo boletim (§2).
4. Texto do aviso na tela quando faltam dias por download semanal (§0).
5. Definição do perfil de gamma e do Gamma Flip (§3.2).

## 6. Gates

Os de sempre, com o venv e `PYTHONPATH=src`:
`python -m pytest -q -p no:cacheprovider --cov && python -m mypy && python -m ruff check . && python -m ruff format --check . && lint-imports --no-cache`
e, nas telas, `npm --prefix frontend run verificar` e `npm --prefix frontend run build`.
Commits só com autorização do autor, um por tarefa, identidade
`Hugo Pontello <136363953+DPontello@users.noreply.github.com>`, sem coautoria de IA.
Branch a partir da `development`.
