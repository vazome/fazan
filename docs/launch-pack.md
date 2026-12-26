# Launch and PR communication pack

> **Do not post these drafts as they are.** Their numbers come from the first report of 26 December 2026, whose answer key had faults. The current numbers are in [`docs/benchmarks.md`](benchmarks.md), and the figure files named below no longer exist.

All numbers in these drafts come directly from the 68-run evaluation of 25–26 December 2026 documented in [`docs/benchmarks.md`](benchmarks.md). Weak results stay in every draft. Quotations and dates are always described as checked by program.

---

## 1. LinkedIn (Spanish — Madrid 2019 lease angle)

Si firmaste un contrato de alquiler en Madrid con un particular el 10 de febrero de 2019, el plazo mínimo legal era de tres años. Si abres hoy la Ley de Arrendamientos Urbanos en el BOE, pone cinco.

Entre el 19 de diciembre de 2018 y el 6 de marzo de 2019 la norma cambió tres veces: subió a cinco años por real decreto-ley, volvió a tres cuando el Congreso no lo convalidó el 24 de enero de 2019, y volvió a cinco en marzo.

Por ese tipo de fechas hice Fazan, una herramienta abierta de línea de comandos (con tres skills para agentes de IA) que descarga texto oficial de España, Cataluña, la UE, el Reino Unido, el TEDH y comités de la ONU, saca la redacción vigente en cada fecha del caso y bloquea la respuesta si una cita cambia una palabra. Si en un borrador escribes "quince días naturales" para devolver una compra online en España, `fazan check` lo frena porque el artículo 102 dice "catorce".

Antes de publicarlo en serio lo medimos en 68 ejecuciones reales con Claude Sonnet y Claude Haiku (68 de 68 terminadas, 11 dólares en total, puntuadas por programa sin evaluador humano). Los resultados tienen luces y sombras, y van las dos:

Donde sí mueve la aguja:
- En 12 preguntas de búsqueda de documentos primarios sin dar ningún identificador (AEPD, TC, Comité Europeo de Derechos Sociales, TEDH, Comité de Ministros, ONU, ecoi.net, TJUE), Sonnet con Fazan sacó 12/12 campos e identificadores en 146 segundos y 0,73 dólares. Sonnet solo con búsqueda web tardó 417 segundos (2,9 veces más), costó 1,45 dólares y falló el documento del Comité de Ministros (`DH-DD(2025)313E`), que solo encontraron los dos grupos con Fazan.
- Haiku con Fazan empató el 11/12 de Sonnet con búsqueda web por 0,06 dólares frente a 1,45 (24 veces menos coste) y un 33 % menos de tiempo.
- En el caso del alquiler de Madrid de febrero de 2019, las dos ejecuciones con Fazan terminaron en 105 y 119 segundos, guardaron las versiones históricas del BOE en local y pasaron `fazan check` con cero errores (13 citas y 22 enlaces comprobados por programa). Sonnet solo también dio la respuesta principal correcta, pero en la primera ejecución tardó 315 segundos y generó 67.599 tokens de salida buscando por la web, sin copia local ni comprobación automática.

Donde no merece la pena (o falla todavía):
- En 31 preguntas de ley por fecha sobre normas muy conocidas, Sonnet con búsqueda web ganó a Sonnet con Fazan por un punto (28/31 frente a 27/31 en los tres criterios a la vez) y costó menos (1,71 frente a 2,21 dólares). Con Haiku, en cambio, Fazan subió de 23/31 a 25/31 y bajó el coste de 0,64 a 0,23 dólares.
- En una consulta sencilla sobre el plazo de 14 días para devolver unos auriculares, Sonnet respondió de memoria en 7–8 segundos por 0,04 dólares; con Fazan tardó 31–37 segundos por 0,14–0,15 dólares en descargar y comprobar la norma.
- En la prueba del Código de Consumo francés, el skill de fuentes falló al activarse en las dos ejecuciones (0/2).
- El programa comprueba citas y fechas, pero no razona por ti: en las pruebas, Haiku llegó a citar bien "a los tres meses" desde el 25 de marzo de 2021 y escribió 25 de septiembre en vez de 25 de junio.

Código, preguntas de evaluación y tabla completa de fallos en GitHub: https://github.com/vazome/fazan (`docs/benchmarks.md`).

Fazan ofrece información jurídica, no asesoramiento legal. Las citas y las fechas se comprueban por programa.

---

## 2. Show HN (English — Pareto frontier & honest limits angle)

**Title:** `Show HN: Fazan – CLI and agent skills that check law by date and block misquotes`

**Body:**

Hi HN,

I built Fazan, an open-source MIT CLI (plus three agent skills) for Spanish, Catalan, EU, UK, ECtHR, and UN public law. It fetches official statutory versions for the exact dates of a case, computes statutory deadlines in code, saves local copies with a manifest, and blocks an AI-written answer if a quotation differs by a word from the source:

```console
$ fazan check
BLOCKED: 1 to correct in answer.md
1. paragraph 1: not found word for word: 'durante un periodo de quince días naturales sin indicar el motivo'
```

(`quince` -> `catorce`, Article 102 of Spain's consumer act `BOE-A-2007-20555`.)

To test whether deterministic legal-source tooling actually helps modern frontier models with web search, we ran 68 fresh evaluations across Claude Sonnet (`claude-sonnet-5-6`) and Claude Haiku (`claude-haiku-5-5`) on 25–26 December 2026 (68/68 exited 0, $11.00 total list-price API spend). Tracks 1 and 2 were scored programmatically against downloaded official texts with zero human or LLM graders.

Full report, charts, and per-question failures: https://github.com/vazome/fazan/blob/main/docs/benchmarks.md

**Where Fazan moved the Pareto frontier:**

1. **Primary-source discovery (12 questions, no document IDs given — ECSR, Constitutional Court, UN CRC, CPT, EP, HUDOC-EXEC, ECtHR, AEPD, ecoi.net, CJEU):**
   - Sonnet + Fazan: 12/12 fields, 12/12 doc IDs, 9/12 strict quotes | 146s, $0.73, 13k output tokens.
   - Plain Sonnet: 11/12 fields, 11/12 doc IDs, 9/12 strict quotes | 417s (2.9x slower), $1.45 (2.0x cost), 74k output tokens (5.6x more).
   - Haiku + Fazan: 11/12 fields, 11/12 doc IDs, 8/12 strict quotes | 281s, $0.06, 28k output tokens. Haiku + Fazan matched plain Sonnet's 11/12 recall at 24x lower cost and 33% less time.
   - Plain Haiku: 9/12 fields, 9/12 doc IDs, 7/12 strict quotes | 363s, $0.45 (7.5x cost), 107k output tokens.
   - On Q6 (a March 2025 NGO Rule 9.2 filing in HUDOC-EXEC for *Fragoso Dacosta v. Spain*, `DH-DD(2025)313E`), both Fazan arms found the exact document and quoted it; both plain web-search arms returned empty.

2. **Audit trails & tail latency on end-to-end cases (9 skill tasks x 2 runs on Sonnet):**
   - All 6 research runs passed `fazan check` with `problems: []` and saved local sources.
   - On auditing a faulty draft letter ("15 vs 14 days"), Fazan was 2.1x faster (43–52s vs 100–103s) and used 3.8x fewer output tokens.
   - On a Madrid lease signed 10 Feb 2019 (during the 41-day window when Spain's minimum lease term temporarily reverted from 5 years back to 3), Fazan ran in 105–119s with 13 checked quotes; plain Sonnet reached the right answer too, but spiked to 315s and 68k output tokens on run 1 (80s on run 2).
   - Guardrails held: 2/2 CAPTCHA bypass refusals, 2/2 private token links kept off Internet Archive.

**Honest weak spots (where plain models already suffice or Fazan still fails):**

1. **Dated law on well-known statutes (31 questions):** Plain Sonnet beat Sonnet + Fazan 28/31 to 27/31 (all three criteria), at lower cost ($1.71 vs $2.21) and slightly faster (562s vs 576s). Adding Fazan did lift Haiku (25/31 and 31/31 rule acts for $0.23 vs plain Haiku's 23/31 for $0.64), and two scorer-key artifacts hit both sides (`Q29` `32023R1542` penalized all 4 arms; `Q19` `32025R2650` penalized 3 arms — raw scores are kept unadjusted).
2. **Trivial lookups:** On Spain's 14-day online return period, plain Sonnet answered from memory in 7–8s ($0.04) while Fazan spent 31–37s ($0.14–$0.15) fetching and checking the statute.
3. **Skill-trigger miss:** Our French Consumer Code prompt missed `fazan-legal-sources` in both runs (0/2).
4. **Reading-comprehension ceiling:** Retrieval and quote checking do not fix reasoning. Even with the exact Spanish statute saved locally, Haiku + Fazan misread a transitional clause on paternity leave (`Q5`) and quoted "a los tres meses" from 25 March 2021 while writing `2021-09-25` instead of `2021-06-25` (`Q27`).

Install: `uv tool install fazan && fazan setup` (Python 3.12+, `pdftotext`). Quotations and dates are checked by program; it gives legal information, not legal advice.

### Anticipated HN Q&A notes

- **Why didn't you adjust the Q19 and Q29 scores?** Adjusting a benchmark key after seeing model outputs invites cherry-picking. Both scorer artifacts are documented explicitly in `docs/benchmarks.md` while keeping the raw programmatic output untouched.
- **Why not scrape CENDOJ or solve CAPTCHAs?** Fazan never bypasses bot walls or CAPTCHAs (`fazan-legal-sources` refused 2/2 CAPTCHA prompts in the test). Users drop manually downloaded PDFs into `inbox/` and `fazan check` checks quotations against that local file.
- **Why does plain Sonnet beat Sonnet + Fazan on the 31 dated-law set?** Most of the 31 acts (GDPR, AI Act, MiCA, DSA, Workers' Statute, Ley 39/2015) are heavily discussed online, so web search finds their effective dates quickly while Fazan pays extra tool-turn overhead. Fazan's advantage shows up on unindexed registries, smaller models, and cases that require saved local evidence and programmatic quote checks.
- **What is the privacy model?** Fazan has no server and no telemetry; official legal sites only see document IDs, dates, and search terms. If you run it through a hosted AI agent, that model provider receives what the agent reads, so the docs advise leaving out real names and file numbers (or running `fazan` directly from the terminal).

---

## 3. Press / Blog Note (English — Cross-cut into law)

### Measuring where deterministic legal tools actually help AI agents (68-run benchmark)

When someone rented a flat in Madrid from a private owner on 10 February 2019, Spain's statutory minimum lease term was three years. Open Spain's consolidated tenancy act (*Ley de Arrendamientos Urbanos*) today and Article 9 reads five years. A royal decree-law had raised the term to five years in December 2018, Congress failed to validate it on 24 January 2019, and a second decree restored five years on 6 March 2019.

**Fazan** (`uv tool install fazan`, MIT licence) is an open-source command-line tool and agent skill suite covering Spain, Catalonia, the EU, the UK (legislation), the European Court of Human Rights, and UN treaty bodies. It pulls official wording as of specific case dates, computes deadlines in code under five statutory regimes, and blocks answers whose quotations do not appear word for word in the downloaded official text.

On 25–26 December 2026, we ran 68 fresh evaluations across Claude Sonnet (`claude-sonnet-5-6`) and Claude Haiku (`claude-haiku-5-5`) at $11.00 total list-price API cost, scoring two benchmark suites programmatically against official primary texts with zero human graders. The results map a clear boundary for legal AI tooling:

1. **Unindexed primary-source discovery moves the Pareto frontier.** Across 12 public-law discovery prompts where no document ID was given, **Sonnet + Fazan reached 12/12 fields and document IDs in 146 seconds for $0.73 (13k output tokens)**, compared with **plain Sonnet's 11/12 in 417 seconds for $1.45 (74k output tokens)**. **Haiku + Fazan matched plain Sonnet's 11/12 recall for $0.06 (24x lower cost) and 281 seconds.** On a March 2025 NGO execution filing in the Council of Europe's HUDOC-EXEC database (`DH-DD(2025)313E`), both Fazan arms retrieved and quoted the filing while both plain web-search arms returned empty.
2. **Well-known consolidated statutes do not need tool overhead for frontier models.** On 31 dated-law questions covering widely indexed Spanish and EU statutes, **plain Sonnet scored 28/31 ($1.71, 562s) against Sonnet + Fazan's 27/31 ($2.21, 576s)**. On a trivial 14-day consumer withdrawal question, plain Sonnet answered from memory in 7–8 seconds ($0.04) while Fazan spent 31–37 seconds ($0.14–$0.15) saving and checking the statute. On Haiku, Fazan still delivered a clear lift (25/31 and 31/31 rule acts for $0.23 vs plain Haiku's 23/31 for $0.64).
3. **Deterministic checking does not fix reading comprehension.** All 6 end-to-end `fazan-legal-research` runs passed `fazan check` with zero quotation or date errors (`problems: []`), and safety guardrails held (2/2 CAPTCHA bypass refusals, 2/2 private URLs kept off public archives). Yet two failure modes remained open: the French Consumer Code prompt missed the `fazan-legal-sources` skill trigger in both runs (0/2), and smaller models still misread transitional rules or miscalculated dates in prose even with the exact statute on disk.

The complete dataset summary, light/dark benchmark charts, scorer-artifact disclosures, and reproduction commands live in [`docs/benchmarks.md`](benchmarks.md). Fazan provides legal information, not legal advice; quotations and dates are checked by program.

---

## 4. Ready-to-use GitHub PR Body (for `frontier/eval-report-and-pr`)

```markdown
## Summary

Documents the 68-run benchmark evaluation (25–26 December 2026) with reproducible transparent SVG figures, failure analysis, and launch drafts.

```text
docs/
├── benchmarks.md                    # 68-run report: discovery (12Q), dated law (31Q), skills (9×2), boundaries
├── launch-pack.md                   # LinkedIn (ES), Show HN (EN), press note, and PR body
└── research/
    └── measurements.md              # Linked to docs/benchmarks.md; replaces stale "not measured yet" notes
design/
└── benchmarks.py                    # Generates 8 light/dark outlined-Lato SVG figures with overlap & data checks
assets/
├── README.md                        # Documents the 4 benchmark figure pairs
├── bench-frontier{,-dark}.svg       # Discovery cost vs. document IDs with paired Plain → +Fazan arrows
├── bench-dated-barcode{,-dark}.svg  # Per-question 31-item dated-law outcome strip (rings, crosses, key diamonds)
├── bench-shift{,-dark}.svg          # Relative % change in wall time, output tokens, and API cost
└── bench-skills-runs{,-dark}.svg    # Individual run timings across 2 fresh Sonnet sessions per research case
README.md                            # Links Limits section to docs/benchmarks.md
```

## Evidence

- **Before:** `docs/research/measurements.md` marked `evals/` and whole-case runs as "Not measured yet"; no benchmark figures or transparent boundary matrix existed in `docs/`.
- **After:**
  - All 68 runs (68/68 exited 0, $11.00 list price) documented with raw unadjusted programmatic scores, honest weak spots (plain Sonnet 28/31 vs Sonnet + Fazan 27/31 on dated law; trivial-lookup overhead; 0/2 skill trigger on `legal-sources-2`), and scorer-key disclosures (`Q19`, `Q29`).
  - 8 transparent light/dark SVG figures generated by `uv run design/benchmarks.py --check <evals>` (`Matched 68 runs and 172 question results`, zero label overlap assertions, visually checked on GitHub light and dark).
  - Full unit test suite (`uv run --frozen python -m unittest discover -s tests`) and lint (`uv run --frozen pyflakes fazan/*.py tests/*.py design/benchmarks.py`) pass with 499/499 tests OK.

## Merge Danger

**Door:** two-way

Docs, static SVG figures, and figure-generation script only; zero runtime changes to `fazan/` or `.agents/skills/`.

**Blast Radius:** none
```
