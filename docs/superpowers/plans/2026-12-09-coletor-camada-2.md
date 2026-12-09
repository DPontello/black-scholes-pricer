# Coletor Camada 2 (rodada 1: domínio e importação) — plano de implementação

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** contas puras de posicionamento (OI por strike, Max Pain, GEX, Walls, Gamma Flip) e a
importação do arquivo de Posições em Aberto da B3 pela biblioteca e pela pasta Downloads.

**Architecture:** pacote de domínio novo `domain/positioning/` (stdlib-only, sem I/O), um parser
no adapter `b3files/open_positions.py` que lê o CSV e liga cada linha às séries do cadastro, e um
tipo novo na `B3FileLibrary` (`POSICOES`), reconhecido pelo conteúdo. Serviço de aplicação, API e
telas ficam para a rodada 2.

**Tech Stack:** Python 3.12 stdlib, pytest, Hypothesis (já no projeto), mypy strict, ruff,
import-linter.

**Spec:** `docs/superpowers/specs/2026-12-09-coletor-camada-2-design.md`

## Global Constraints

- Domínio e aplicação são stdlib-only (import-linter); gregas só pelo `bs_outputs` do kernel.
- Lado/quantidade ausente é `None`, nunca `0` inventado; número sem fonte sai com motivo.
- Nada de dado real da B3 no repositório: os testes usam CSV sintético no layout do glossário.
- Layout do arquivo (glossário B3 "DerivativesOpenPosition", 05/10/2023), CSV, 17 colunas:
  `RptDt;TckrSymb;ISIN;Asst;XprtnCd;SgmtNm;OpnIntrst;VartnOpnIntrst;DstrbtnId;CvrdQty;TtlBlckdPos;UcvrdQty;TtlPos;BrrwrQty;LndrQty;CurQty;FwdPric`.
  O arquivo **não traz** tipo, strike nem vencimento: vêm do cadastro pelo `TckrSymb`.
- Quantidade em aberto da série = `OpnIntrst` quando preenchido e > 0; senão `TtlPos`
  (a brapi informa que em opções sobre ações o `OpnIntrst` vem vazio). Unidade: opções (1 ação
  cada); multiplicador do GEX = 1 (spec §3.2). A confirmar no arquivo real.
- Sem commits (regra do autor); mudanças ficam no working tree da branch `feat/coletor-camada-2`.
- Decisões pendentes da spec viram **parâmetro** com padrão provisório, registrado como
  "Ruling provisório" em `docs/superpowers/ledger-coletor-camada-2.md`.

## Rulings provisórios (autor ausente em 09/12; a confirmar)

1. Convenção de sinal do GEX: `GexConvention.DEALER_LONG_CALLS_SHORT_PUTS` (call +, put −), a
   usual no mercado; a outra (`DEALER_SHORT_ALL`, tudo −) fica disponível.
2. Gamma Flip: padrão `FlipMethod.SPOT_GRID` (GEX total reavaliado numa grade de spots);
   `CUMULATIVE_BY_STRIKE` disponível.
3. Walls pelo GEX por strike: Call Wall = strike ≥ spot de maior GEX de calls; Put Wall = strike
   ≤ spot de maior |GEX| de puts.
4. Descoberta/travada/coberta: lidas de `UcvrdQty`/`TtlBlckdPos`/`CvrdQty`; coluna vazia → `None`.

## Review Focus

1. Série do arquivo que não está no cadastro (ou é futuro/ação): fica fora, contada no motivo, sem derrubar a leitura.
2. Vencimento só com calls ou só com puts: Max Pain e Walls ainda saem (a Wall do lado vazio é `None`).
3. Strike com OI zero em todas as séries: não vira Wall nem candidato a Flip.
4. Nenhum cruzamento de zero do GEX na faixa: Flip é `None`, nunca extrapolado.
5. Arquivo com preâmbulo, `,` em vez de `;`, `cp1252`, números com `,` decimal ou vazios.

---

### Task 1: Modelo de posição e agregados de OI

**Files:**
- Create: `src/options_engine/domain/positioning/__init__.py`, `src/options_engine/domain/positioning/model.py`, `src/options_engine/domain/positioning/open_interest.py`
- Test: `tests/positioning/__init__.py`, `tests/positioning/test_open_interest.py`

**Interfaces:**
- Produces:
  - `SeriesPosition(symbol: str, option_type: OptionType, strike: float, expiry: date, open_interest: int, covered: int | None = None, blocked: int | None = None, uncovered: int | None = None)` — frozen; valida strike finito > 0 e quantidades ≥ 0 (`InvalidDomainValueError`).
  - `StrikeOI(strike: float, call_oi: int, put_oi: int)` com `total` (property).
  - `oi_by_strike(positions: Iterable[SeriesPosition]) -> tuple[StrikeOI, ...]` — soma por strike, ordenado por strike.
  - `oi_change(today: Iterable[SeriesPosition], previous: Iterable[SeriesPosition]) -> dict[str, int]` — por símbolo, `hoje − ontem`; símbolo só de um lado conta como 0 do outro.

- [ ] **Step 1: testes** — `test_oi_by_strike_soma_calls_e_puts_do_mesmo_strike` (duas calls K=10 com 100 e 50, uma put K=10 com 30 → `StrikeOI(10, 150, 30)`, total 180); `test_oi_by_strike_ordena_por_strike`; `test_oi_change_series_novas_e_encerradas` (A: 100→150 = 50; B só ontem 40 → −40; C só hoje 10 → 10); `test_series_position_recusa_strike_invalido_e_quantidade_negativa`.
- [ ] **Step 2:** rodar `pytest tests/positioning -q` → falha por import.
- [ ] **Step 3:** implementar os tipos e funções acima.
- [ ] **Step 4:** rodar de novo → passa.

### Task 2: Max Pain

**Files:**
- Create: `src/options_engine/domain/positioning/max_pain.py`
- Test: `tests/positioning/test_max_pain.py`

**Interfaces:**
- Consumes: `SeriesPosition` (Task 1).
- Produces: `MaxPain(strike: float, zone: tuple[float, ...], payout_by_price: tuple[tuple[float, float], ...])`; `max_pain(positions: Iterable[SeriesPosition]) -> MaxPain | None` (`None` sem OI > 0).

Candidatos P = strikes com OI > 0 no conjunto. `payout(P) = Σ_calls OI·max(P−K,0) + Σ_puts OI·max(K−P,0)`. `zone` = todos os P com payout igual ao mínimo (tolerância relativa 1e-12), `strike` = o do meio da zona (o menor quando par).

- [ ] **Step 1: testes** — `test_max_pain_caso_a_mao`: calls K=10 OI 100, K=12 OI 300; puts K=8 OI 200, K=10 OI 100. Payouts esperados: P=8 → 200, P=10 → 0, P=12 → 200; `strike == 10`, `zone == (10,)`; `test_max_pain_zona_empatada` (simétrico com dois mínimos iguais → zone com os dois, strike o menor); `test_max_pain_sem_oi_e_none`; `test_max_pain_so_calls`.
- [ ] **Step 2–4:** falha → implementar → passa.

### Task 3: GEX, Walls e Gamma Flip

**Files:**
- Create: `src/options_engine/domain/positioning/gex.py`
- Test: `tests/positioning/test_gex.py`

**Interfaces:**
- Consumes: `SeriesPosition`; `bs_outputs` de `domain/kernel/black_scholes.py`.
- Produces:
  - `GexConvention(Enum)`: `DEALER_LONG_CALLS_SHORT_PUTS`, `DEALER_SHORT_ALL`.
  - `FlipMethod(Enum)`: `SPOT_GRID`, `CUMULATIVE_BY_STRIKE`.
  - `GammaInput(position: SeriesPosition, implied_vol: float, years_to_expiry: float)` — vol finita > 0, tempo ≥ 0.
  - `series_gex(item: GammaInput, spot: float, rate: float, convention: GexConvention, multiplier: float = 1.0) -> float` = `sinal · gamma · OI · multiplier · spot² · 0,01`; sinal: call +1 / put −1 em `DEALER_LONG_CALLS_SHORT_PUTS`; −1 sempre em `DEALER_SHORT_ALL`.
  - `StrikeGex(strike: float, call_gex: float, put_gex: float)` com `total`.
  - `gex_by_strike(items, spot, rate, convention, multiplier=1.0) -> tuple[StrikeGex, ...]` e `total_gex(...) -> float`.
  - `call_wall(strikes: Sequence[StrikeGex], spot: float) -> float | None`, `put_wall(...) -> float | None` (Ruling 3; ignora strikes com GEX 0).
  - `gamma_flip(items, spot, rate, convention, method=FlipMethod.SPOT_GRID, multiplier=1.0, band=0.20, steps=200) -> float | None`.
    `SPOT_GRID`: grade uniforme de `spot·(1−band)` a `spot·(1+band)`, `steps+1` pontos, GEX total recalculado em cada ponto (gamma reavaliado no novo spot); o Flip é a interpolação linear do primeiro cruzamento de sinal **mais perto do spot**; sem cruzamento → `None`.
    `CUMULATIVE_BY_STRIKE`: acumula `gex_by_strike(... spot)` em ordem de strike; o Flip é a interpolação linear entre os dois strikes onde o acumulado troca de sinal (o cruzamento mais perto do spot); sem troca → `None`.

- [ ] **Step 1: testes** — `test_series_gex_bate_com_formula` (uma call: GEX = gamma do `bs_outputs` · OI · S² · 0,01, tolerância 1e-12 relativa); `test_put_tem_sinal_oposto_na_convencao_padrao`; `test_dealer_short_all_tudo_negativo`; `test_call_wall_maior_gex_de_calls_acima_do_spot`; `test_put_wall_abaixo_do_spot`; `test_wall_none_sem_lado`; `test_flip_spot_grid_entre_put_wall_e_call_wall` (put pesada K=90, call pesada K=110, spot 100: Flip existe e 90 < Flip < 110, e o GEX total recalculado no Flip ≈ 0 com tolerância); `test_flip_cumulativo_interpola_entre_strikes`; `test_flip_none_sem_cruzamento` (só calls).
- [ ] **Step 2–4:** falha → implementar → passa.

### Task 4: Parser do arquivo de Posições em Aberto

**Files:**
- Create: `src/options_engine/adapters/outbound/b3files/open_positions.py`
- Modify: `src/options_engine/adapters/outbound/cotahist/errors.py` (nova `OpenPositionsFileError(SourceFileError)`, mesmo padrão de `InstrumentsFileError`)
- Test: `tests/adapters/b3files/test_open_positions.py`

**Interfaces:**
- Consumes: `InstrumentInfo` (cadastro), `SeriesPosition`.
- Produces:
  - `OpenPositionRow(report_date: date, symbol: str, open_interest: int | None, covered: int | None, blocked: int | None, uncovered: int | None, total: int | None)`.
  - `has_open_positions_header(text: str) -> bool` (cabeçalho com `RptDt`, `TckrSymb` e `TtlPos`).
  - `load_open_positions(path: Path) -> tuple[OpenPositionRow, ...]` — tolerante como `instruments.py` (preâmbulo, `;`/`,`, `utf-8-sig`/`cp1252`; inteiros com `.` de milhar ou vazios → `None`; `RptDt` em `AAAA-MM-DD` ou `DD/MM/AAAA`); sem cabeçalho ou sem linha → `OpenPositionsFileError`.
  - `option_positions(rows, instruments: Mapping[str, InstrumentInfo], underlying: str) -> tuple[tuple[SeriesPosition, ...], tuple[str, ...]]` — séries do ativo (cadastro: `underlying_symbol == underlying`) com tipo, strike e vencimento; quantidade = `open_interest` se > 0, senão `total`; sem quantidade → fora. Segundo item: motivos curtos das linhas descartadas por estarem fora do cadastro ou sem termos.

- [ ] **Step 1: testes** — CSV sintético (fixture em código) com as 17 colunas; casos: lê `;` com preâmbulo e `cp1252`; lê `,`; quantidade vem do `TtlPos` quando `OpnIntrst` vazio; série fora do cadastro vai para os motivos; arquivo sem cabeçalho → `OpenPositionsFileError`.
- [ ] **Step 2–4:** falha → implementar → passa.

### Task 5: Biblioteca e pasta Downloads reconhecem o arquivo

**Files:**
- Modify: `src/options_engine/adapters/outbound/b3files/library.py` (`B3FileKind.POSICOES = "posicoes"`, `_identify` pelo cabeçalho, `_validate_posicoes` devolvendo `(RptDt máximo, RptDt mínimo)`, `_LABEL`, mensagem de recusa citando o novo tipo, `latest_positions() -> ImportedFile | None` e `positions_files() -> tuple[ImportedFile, ...]` ordenados por data)
- Modify: `src/options_engine/adapters/outbound/b3files/downloads.py` (`_NOME_B3` aceita `DerivativesOpenPosition.*\.csv`; `_TIPOS["posicoes"] = "Posições em Aberto"`)
- Test: `tests/adapters/b3files/test_library.py`, `tests/adapters/b3files/test_downloads.py`

- [ ] **Step 1: testes** — importar o CSV sintético guarda em `posicoes/` com `reference_date` = RptDt; CSV com cabeçalho de posições mas sem linhas é recusado com mensagem; `latest_positions` devolve o de RptDt maior; o importador da pasta Downloads importa `DerivativesOpenPositionFile_20261208_1.csv`. Conferir que todo `match` / dict sobre `B3FileKind` no código (grep) cobre o tipo novo.
- [ ] **Step 2–4:** falha → implementar → passa.

### Task 6: Gates e ledger

- [ ] Rodar os gates do HANDOFF §2 (pytest completo com cobertura ≥ 95%, mypy, ruff check, ruff format --check, lint-imports).
- [ ] Criar `docs/superpowers/ledger-coletor-camada-2.md` com os Rulings provisórios acima, o que foi feito por tarefa e o que fica para a rodada 2 (serviço de aplicação com o COTAHIST do mesmo pregão, API, telas, Fluxo).

---

# Rodada 2 — serviço, API e telas

**Goal:** a aba "Posicionamento" no Mercado: OI, Max Pain, GEX, Walls e Flip do último arquivo de
posições, com o GEX calculado só quando a cadeia de fim de dia é do mesmo pregão do arquivo.

**Rulings provisórios desta rodada (registrar no ledger):**
5. A cadeia do GEX é a de fim de dia (`EndOfDayMarket`, como o Book): IV de cada série =
   `build_smile(...).vol_at(strike)` do vencimento; série sem IV no smile fica fora do GEX, com aviso.
6. Pregão da cadeia ≠ `RptDt` do arquivo → sem GEX, com o motivo; OI e Max Pain saem do mesmo jeito.
7. GEX total, Flip e regime usam **todos** os vencimentos; GEX por strike, Walls, OI por strike e
   Max Pain usam o vencimento escolhido (padrão: o mais próximo com OI, ≥ pregão do arquivo).
8. Regime: GEX total > 0 → `"estabilizador"`; ≤ 0 → `"amplificador"`.

### Task 7: Porta e adapter das posições

**Files:**
- Modify: `src/options_engine/application/ports/outbound.py` (+ `PositionsSnapshot`, `OpenPositionsPort`)
- Create: `src/options_engine/adapters/outbound/b3files/positions_source.py`
- Test: `tests/adapters/b3files/test_positions_source.py`

**Interfaces:**
- Produces:
  - `PositionsSnapshot(report_date: date, positions: tuple[SeriesPosition, ...], previous_date: date | None, previous: tuple[SeriesPosition, ...], reasons: tuple[str, ...])` (frozen).
  - `OpenPositionsPort(Protocol).latest(self, underlying: str) -> PositionsSnapshot | str` — `str` é o motivo: `"sem arquivo de Posições em Aberto importado"`, `"sem Cadastro de Instrumentos importado"`, ou nenhuma série do ativo no arquivo.
  - `LibraryOpenPositions(library: B3FileLibrary, loader: LibraryLoader)` implementa a porta: último arquivo (`latest_positions`) e o anterior (penúltimo de `positions_files`), cadastro pelo `loader.load()`; só séries com vencimento ≥ `report_date`; relê só quando `library.files()` muda (como o `LibraryLoader`); arquivo que não abre vira motivo, nunca exceção.

### Task 8: Serviço de aplicação

**Files:**
- Modify: `src/options_engine/application/ports/inbound.py` (+ tipos de saída e `PositioningUseCase`)
- Create: `src/options_engine/application/use_cases/positioning.py`
- Test: `tests/application/test_positioning.py` (portas falsas, como em `tests/application/test_book.py`)

**Interfaces:**
- Consumes: `OpenPositionsPort`, `OptionChainPort`, `TradingCalendar`, domínio `positioning`, `build_smile`/`SeriesMarket`, `resolve_time_to_expiry` (`BUSINESS_252`).
- Produces (inbound): `PositioningService(positions, chains, calendar, valuation_timezone)` com
  `positioning(symbol: str, expiry: date | None = None) -> PositioningView`:
  - `PositioningView(symbol, report_date: date | None, previous_date: date | None, chain_session: date | None, spot: float | None, reason: str | None, expiries: tuple[date, ...], expiry: date | None, oi: OiSummary | None, oi_by_strike: tuple[StrikeOI, ...], max_pain: MaxPain | None, top_changes: tuple[OiChange, ...], gex: GexView | None, gex_reason: str | None, warnings: tuple[str, ...])`
  - `OiSummary(calls: int, puts: int, covered: int | None, blocked: int | None, uncovered: int | None)` — somas do vencimento; `None` quando nenhuma série tem a coluna.
  - `OiChange(symbol, option_type, strike, expiry, open_interest, change)` — as 10 maiores |variação| do vencimento (vazio sem arquivo anterior).
  - `GexView(total: float, convention: GexConvention, regime: str, by_strike: tuple[StrikeGex, ...], call_wall: float | None, put_wall: float | None, flip: float | None, flip_method: FlipMethod)`.
  - Sem posições: `reason` preenchido e o resto vazio/`None`. Cadeia indisponível (`UnderlyingUnavailableError`/`DomainError`): `gex=None`, `gex_reason` com o motivo.
- Testes: vencimento padrão; vencimento pedido inexistente → `DomainError` específico (`InvalidDomainValueError`); pregão diferente → `gex_reason` com as duas datas em `dd/mm/aaaa`; série sem IV → aviso com a contagem; GEX total soma todos os vencimentos e `by_strike` só o escolhido; `top_changes` ordenado por |variação|.

### Task 9: API e composição

**Files:**
- Modify: `src/options_engine/adapters/inbound/web/market.py` (parâmetro `positioning: PositioningUseCase | None = None` em `router_mercado`; rota `GET /mercado/posicionamento/{ativo}` com query `vencimento` opcional `AAAA-MM-DD`; erro de domínio → o tratamento que as outras rotas já usam)
- Modify: `src/options_engine/config/web_app.py` (`PositioningService(LibraryOpenPositions(library, loader), end_of_day, calendar, B3_UTC_OFFSET)`)
- Test: `tests/web/test_positioning_api.py`

**Contrato JSON (o frontend depende dele exatamente):**
```
{
  "ativo": "BOVA11", "pregao_posicoes": "2026-12-08" | null, "pregao_anterior": "..." | null,
  "pregao_cadeia": "..." | null, "spot": 165.09 | null, "motivo": null | "texto",
  "vencimentos": ["2026-12-18", ...], "vencimento": "2026-12-18" | null,
  "oi": {"calls": 0, "puts": 0, "cobertas": 0|null, "travadas": 0|null, "descobertas": 0|null} | null,
  "oi_por_strike": [{"strike": 160.0, "calls": 0, "puts": 0}],
  "max_pain": {"strike": 165.0, "zona": [165.0], "pagamento": [{"preco": 160.0, "valor": 0.0}]} | null,
  "maiores_variacoes": [{"ticker": "BOVAL165", "tipo": "call"|"put", "strike": 165.0,
                         "vencimento": "2026-12-18", "oi": 0, "variacao": 0}],
  "gex": {"total": -69.4e6, "convencao": "dealer_comprado_calls_vendido_puts",
          "regime": "estabilizador"|"amplificador",
          "por_strike": [{"strike": 160.0, "calls": 0.0, "puts": 0.0, "total": 0.0}],
          "call_wall": 175.0|null, "put_wall": 158.0|null, "flip": 166.16|null,
          "metodo_flip": "grade_de_spots"} | null,
  "gex_motivo": null | "texto", "avisos": ["texto"]
}
```
(`convencao`/`metodo_flip` = o `.value` dos enums do domínio.)

### Task 10: Tela "Posicionamento"

**Files:**
- Create: `frontend/src/api/posicionamento.ts` (tipos do contrato acima + `posicionamento(ativo, vencimento?)` via `pedir`)
- Create: `frontend/src/componentes/Posicionamento.tsx`, `frontend/src/componentes/Posicionamento.test.tsx`
- Modify: `frontend/src/paginas/Mercado.tsx` (terceira aba "Posicionamento", ao lado de "Análise")

Conteúdo, no estilo de `AnaliseAtivo.tsx` (cartões, `Termo`, gráficos com `useGrafico`/ECharts como `GraficoVol.tsx`):
- Rótulo de origem: "Posições do pregão dd/mm/aaaa (arquivo da B3)" e, se houver, "comparado com dd/mm/aaaa".
- Seletor de vencimento (`vencimentos`), recarregando com `?vencimento=`.
- Cartões: OI de calls e puts; cobertas/travadas/descobertas (ou "—"); Max Pain; GEX total (R$ abreviado: mil/mi/bi) e regime; Gamma Flip; Call Wall; Put Wall.
- Gráfico "OI por strike": barras de calls e puts, linhas verticais no spot e no Max Pain.
- Gráfico "GEX por strike": barras do total (positivo e negativo), linhas no spot, Flip e Walls.
- Tabela "Maiores variações de OI" (só com `pregao_anterior`).
- `motivo`, `gex_motivo` e `avisos` em texto, sem quebrar a tela.
- Testes (vitest, `fetch` falso como nos vizinhos): mostra os cartões com dados; mostra `gex_motivo` sem os cartões de GEX; mostra `motivo` sem dados; trocar o vencimento pede a URL com `?vencimento=`.
