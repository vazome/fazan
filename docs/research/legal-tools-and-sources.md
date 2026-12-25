# Legal tools and sources for Spain, the EU and the ECtHR

Cut-off 22 December 2026, before Fazan was built. Remarks on `law.py` and `stats.py` describe the code of that day. Research information, not legal advice.
Labels: **[D]** documented in the cited source; **[T]** tested here; **[I]** my inference; **[U]** unconfirmed.
Repo dates, licences and stars come from the GitHub and PyPI APIs on 2026-12-22. "Last" is the last commit unless a release is named. No third-party code was run; descriptions of it come from READMEs and, where stated, source files.

## 1. Existing tools

### 1.1 Spain: BOE

| Project | Licence | Last | What it does | Point in time |
|---|---|---|---|---|
| [davidbejar/boe-insights-mcp](https://github.com/davidbejar/boe-insights-mcp) | MIT | v0.3.0, 2026-12-09 | Python, FastMCP, httpx, on PyPI. 25 tools: read article, history, compare, `verify_citation`, trends. Separate client, text parser, version logic, tools | Yes: `as_of`, article states, block expiry |
| [legalize-dev/legalize-pipeline](https://github.com/legalize-dev/legalize-pipeline) and [legalize-es](https://github.com/legalize-dev/legalize-es) | Code MIT; data under BOE terms | 2026-12-18; 2026-12-21 | Law as Markdown, reform as git commit; about 35 country fetchers; hosted MCP with sign-in | Yes, through git history |
| [ComputingVictor/MCP-BOE](https://github.com/ComputingVictor/MCP-BOE) | MIT | 2026-08-27 | Python MCP, 31 tools; consolidated law, daily summaries, auxiliary tables | Compares a law between two dates |
| [jaimefgdev/boe](https://github.com/jaimefgdev/boe) | MIT | v0.1.1, 2026-10-08 (only day of activity) | Python client, on PyPI as `boe` | Exposes `fecha_vigencia`; selection by date [U] |
| [anamtb/boe-mcp](https://github.com/anamtb/boe-mcp) | MIT | 2026-02-21 | TypeScript MCP, BOE plus EUR-Lex | [U] |
| [QuantumBBoy/boe-mcp](https://github.com/QuantumBBoy/boe-mcp) | MIT | 2026-06-05 | Python MCP | [U] |
| [AnCode666/boe-mcp](https://github.com/AnCode666/boe-mcp) | MIT | 2025-06-15 | Python MCP | Looks abandoned [I] |
| [aplaceforallmystuff/spain-ai-kit](https://github.com/aplaceforallmystuff/spain-ai-kit) | MIT | 2026-11-04 | TypeScript MCP servers for Spanish open data | [U] |

Two caveats.
- legalize-es is popular (2,000 stars), but its own tracker lists open defects in the Spanish corpus: references cut at 20 on 334 laws, and dropped reference text, so a suspended article can look in force ([issue #106](https://github.com/legalize-dev/legalize-pipeline/issues/106), updated 2026-12-19). The pipeline README marks Spain "Pending re-issue".
- boe-insights-mcp keeps the best public notes on real BOE API behaviour that I found: [docs/api-notes.md](https://github.com/davidbejar/boe-insights-mcp/blob/main/docs/api-notes.md).

### 1.2 Spain: CENDOJ and multi-source

| Project | Licence | Last | Notes |
|---|---|---|---|
| [mclaramunt/PoderJudicialMCPServer](https://github.com/mclaramunt/PoderJudicialMCPServer) | README says MIT; GitHub reports NOASSERTION | 2026-12-17 | Live queries only. README states the CGPJ limits and leaves compliance to the user |
| [ComputingVictor/MCP-CENDOJ](https://github.com/ComputingVictor/MCP-CENDOJ) | None | 2026-11-15 | Playwright drives the site, accepts the legal notice and simulates typing. Avoid [I] |
| [luscitiosus/Hispanorum](https://github.com/luscitiosus/Hispanorum) | MIT | 2026-10-30 | BOE, regional gazettes, CENDOJ, TC, EUR-Lex, CJEU, HUDOC. Says CENDOJ full text hits a "Descargas masivas" CAPTCHA that it does not bypass |
| [jurisatlas/es-legal-mcp](https://github.com/jurisatlas/es-legal-mcp) | MIT | 2026-12-01 | Marks results as official record or unconfirmed web match |
| [fedec65/BetterCallClaudeMCP_Espana](https://github.com/fedec65/BetterCallClaudeMCP_Espana), [bettercallclaude-espana](https://github.com/fedec65/bettercallclaude-espana) | None; AGPL-3.0 | 2026-09-05; 2026-09-06 | MCP servers plus a Claude plugin with Spanish legal skills |
| [ricardodevis/verificador-legal](https://github.com/ricardodevis/verificador-legal) | Apache-2.0 | v1.0.3, 2026-05-19 | Citation auditor; needs Anthropic managed agents. Three days of history, then nothing |
| [Gasparms9/Project5-Cendoj-Scrapping-API](https://github.com/Gasparms9/Project5-Cendoj-Scrapping-API) | None | 2022-08-16 | Abandoned [I] |

`Crisdal16/iuris-mcp` appears in search results but returned 404 on 2026-12-22.

### 1.3 EU: CELLAR, EUR-Lex, CJEU

| Project | Licence | Last | Notes |
|---|---|---|---|
| [cyanheads/eur-lex-mcp-server](https://github.com/cyanheads/eur-lex-mcp-server) | Apache-2.0 | v0.21.5, 2026-12-22 | TypeScript MCP over CELLAR. CELEX/ELI/ECLI/OJ lookup, relations, cases, current consolidated version, bundled skill. Serves a dated version by its CELEX; no "as of date" argument found in the README |
| [maastrichtlawtech/cellar-extractor](https://github.com/maastrichtlawtech/cellar-extractor) | Apache-2.0 | v2.0.4, 2026-09-30 | Python. CJEU corpus and citation graph from SPARQL and InfoCuria; full text of consolidated versions |
| [niccoloridi/cjeu-py](https://github.com/niccoloridi/cjeu-py) | MIT | v0.6.0, 2026-08-13 | Python toolkit for CJEU research |
| [michalovadek/eurlex](https://github.com/michalovadek/eurlex) | GPL-3 | v0.5.1, 2026-10-22 | R package, on CRAN. The reference SPARQL query builder |
| [step21/eurlex](https://github.com/step21/eurlex) | AGPL-3.0 | v0.3.1, 2026-12-21 | Python port of the R queries |
| [tseidl/eurlex-builder](https://github.com/tseidl/eurlex-builder) | MIT | v0.4.0, 2026-12-15 | Dataset builder: articles, points, relations, in DuckDB |
| [kevin91nl/eurlex](https://github.com/kevin91nl/eurlex) | MIT | v0.1.12, 2026-04-03 | Parses an act into a pandas table |
| [morrieinmaas/eurlxp](https://github.com/morrieinmaas/eurlxp) | PyPI says MIT | 0.6.0, 2026-03-16 | Parser |
| [Kymylyy/cellar-wrapper](https://github.com/Kymylyy/cellar-wrapper) | MIT | 2026-11-27 | Library, CLI and MCP. README says `pip install`, but PyPI returned no such package |
| [Honeyfield-Org/eurlex-mcp-server](https://github.com/Honeyfield-Org/eurlex-mcp-server) | MIT | v2.5.4, 2026-12-20 | TypeScript MCP |

Look abandoned [I]: [noworneverev/eurlex-parser](https://github.com/noworneverev/eurlex-parser) (2024-08), [seljaseppala/eu_corpus_compiler](https://github.com/seljaseppala/eu_corpus_compiler) (2021), [mangiafico/eurlex-python](https://github.com/mangiafico/eurlex-python) (2017), [lobbyplag/eurlex-js](https://github.com/lobbyplag/eurlex-js) (2019). Archived: [maastrichtlawtech/extraction_libraries](https://github.com/maastrichtlawtech/extraction_libraries) (split into the two extractors).

### 1.4 HUDOC

| Project | Licence | Last | Notes |
|---|---|---|---|
| [niccoloridi/echr-py](https://github.com/niccoloridi/echr-py) | MIT | v0.2.7, 2026-12-16 | Library, CLI, MCP. Paragraph-level text, citations, checksums. Repository created 2026-08-20; one contributor |
| [maastrichtlawtech/echr-extractor](https://github.com/maastrichtlawtech/echr-extractor) | Apache-2.0 | v1.3.5, 2026-09-15 | Metadata, full text, citation network. pandas and requests |
| [lszoszk/mcp-echr](https://github.com/lszoszk/mcp-echr) | Apache-2.0 | v0.4.0, 2026-12-09 | Wrapper over a third-party index served from a bare IP address |
| [evidlabel/hudoc](https://github.com/evidlabel/hudoc) | MIT | v0.1.4, 2026-08-29 | CLI with a SKILL.md. Says HUDOC's Cloudflare front rejects python-requests but serves curl |
| [echr-od/ECHR-OD_process](https://github.com/echr-od/ECHR-OD_process) | MIT | release 2.2.0, 2023-11-13 | Dataset builder. Last default-branch commit 2024-02; looks dormant [I] |

Abandoned [I]: [UlmApi/echr-scraping](https://github.com/UlmApi/echr-scraping) (2016), [WillSkywalker/HUDOCcrawler](https://github.com/WillSkywalker/HUDOCcrawler) (2022).
HUDOC texts have no "as of" dimension. Finality and referral status matter instead, and `law.py` does not return them.

### 1.5 Skills and plugins

- [anthropics/claude-for-legal](https://github.com/anthropics/claude-for-legal), Apache-2.0: workflow plugins with research connectors. Those named in the README are US-centred.
- [jamarpl21/prawo-pl-eli](https://github.com/jamarpl21/prawo-pl-eli), MIT, v2.7.2, 2026-12-14: Polish, EU and court skills. The closest match to our format (official API, one script per source, a skill on top).

## 2. Architectures worth learning from

| Project | Design | Take |
|---|---|---|
| [juriscraper](https://github.com/freelawproject/juriscraper) (BSD-2, 4.0.9, 2026-12-16) | Scraper library only parses; the caller ([CourtListener](https://github.com/freelawproject/courtlistener)) downloads, stores and schedules | Adapters return data and never write files or exit |
| [legalize-pipeline](https://github.com/legalize-dev/legalize-pipeline) | Four interfaces per country (client, discovery, text parser, metadata parser) and one model: norm, block, version, paragraph | Copy the block/version model: separate publication and effective dates, block `expiry_date`, `text_state`, `source_warning` (read in [models.py](https://github.com/legalize-dev/legalize-pipeline/blob/main/src/legalize/models.py)). Skip the four-interface layer for three sources |
| [eyecite](https://github.com/freelawproject/eyecite) (BSD-2, 2.7.8) | Extract, resolve, annotate and clean as separate steps; reporter data lives in [reporters-db](https://github.com/freelawproject/reporters-db) | Same split if citation checking is built. US patterns do not fit Spain |
| [Indigo](https://github.com/laws-africa/indigo), [Cobalt](https://github.com/laws-africa/cobalt) (LGPLv3+) | Akoma Ntoso as the stored format | Suits a publisher that edits law, not a retrieval tool |
| [OLDP](https://github.com/openlegaldata/oldp) (MIT) | Django, Elasticsearch, REST | A platform; too large here |
| [opencaselaw](https://github.com/jonashertner/opencaselaw) (MIT) | 45 scrapers to JSONL to SQLite; answer audit covers case, statute and quote | The three checks are a good specification for a citation checker |
| [legi.py](https://github.com/Legilibre/legi.py) | Official French dump to SQLite, plus anomaly detection | Test the source data, not only the code |

## 3. Official access points and terms

### 3.1 Summary

| Source | Access | Licence and duties | Limits stated |
|---|---|---|---|
| BOE | [REST API](https://www.boe.es/datosabiertos/api/api.php), keyless, XML/JSON; [technical PDF, 2 Sept 2025](https://www.boe.es/datosabiertos/documentos/APIconsolidada.pdf) | [Reuse terms](https://www.boe.es/informacion/aviso_legal/index.php) (Resolution of 27 June 2024) | No rate limit seen in the pages read |
| CELLAR | [SPARQL](https://publications.europa.eu/webapi/rdf/sparql) and [REST](https://op.europa.eu/en/web/cellar/cellar-data), keyless | See EUR-Lex | No rate limit found; my keyword search of the user manual showed none |
| EUR-Lex web service | [SOAP, registration needed](https://eur-lex.europa.eu/content/help/data-reuse/webservice.html) | [Legal notice](https://eur-lex.europa.eu/content/legal-notice/legal-notice.html) | 10,000 results per search from 2026-01-01; sends large volumes to CELLAR |
| HUDOC | Undocumented JSON used by the site | [Copyright page](https://www.echr.coe.int/copyright-and-disclaimer) | None published |
| CENDOJ | Web search only | [Legal notice](https://www.poderjudicial.es/sede/es/Ayuda/Aviso-Legal) | No bulk download; [robots.txt](https://www.poderjudicial.es/robots.txt) sets Crawl-delay 5 |
| legislation.gov.uk | [REST](https://www.legislation.gov.uk/developer), keyless, XML; add a date to an address for the text of that day | [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/): cite the source | [Fair use](https://www.legislation.gov.uk/developer/fairuse): 1,500 requests in 5 minutes. Fazan sends one a second |
| Find Case Law (UK judgments) | Web, Atom feed | [Open Justice Licence](https://caselaw.nationalarchives.gov.uk/open-justice-licence) | robots.txt refuses AI agents by name: only a person opens it |
| Generalitat (DOGC) | [Socrata dataset n6hn-rmy7](https://analisi.transparenciacatalunya.cat/api/views/n6hn-rmy7.json) | [Open information licence](https://web.gencat.cat/ca/generalitat/dades-indicadors/dades-obertes/llicencies): cite source and last update date | None seen |
| Eurostat | [REST: SDMX 3.0, 2.1, Statistics](https://ec.europa.eu/eurostat/web/user-guides/data-browser/api-data-access/api-introduction) | [Reuse with source](https://ec.europa.eu/eurostat/help/copyright-notice); state changes; third-party data excepted | Large requests may go asynchronous. **No versioning of past data** |
| INE | [JSON API](https://www.ine.es/dyngs/DAB/index.htm?cid=1099) | [CC BY 4.0](https://www.ine.es/dyngs/AYU/index.htm?cid=125): cite source and last update date | None seen |

### 3.2 BOE

Commercial and non-commercial reuse, copying and adaptation are allowed. Duties [D]:
- cite the source with a link; adapted material uses "Basado en datos de la Agencia Estatal Boletín Oficial del Estado";
- for consolidated law, state in each text "que se trata de un texto consolidado de carácter meramente informativo";
- give the date of last update; mark modifications; do not suggest official status or endorsement;
- respect the GDPR and LO 3/2018 where there is personal data.

`law.py` output lacks the attribution line and the "meramente informativo" statement. Both should be added before publishing.

[robots.txt](https://www.boe.es/robots.txt) disallows `/diario_boe/xml.php?`, the endpoint `law.py` uses when an act has no consolidated version [T]. The technical API is separate. Whether robots.txt matters for a single user-requested fetch is a judgement call; a public tool should prefer an allowed route or ask the BOE.

### 3.3 EUR-Lex and CELLAR

"Unless otherwise specified, you can re-use the legal documents published in EUR-Lex for commercial or non-commercial purposes" (Decision 2011/833/EU). Consolidated texts and summaries are CC BY 4.0; metadata is CC0. The notice also says the content is not professional or legal advice.
The Publications Office asks for contact at op-copyright@publications.europa.eu about reuse of CELLAR content ([notice](https://op.europa.eu/en/web/about-us/legal-notices/publications-office-of-the-european-union-copyright)).
Two EUR-Lex pages returned HTTP 202 with an empty body to curl [T]; help pages loaded normally. So use CELLAR for content.

### 3.4 HUDOC

No API documentation turned up. The [manual](https://www.echr.coe.int/documents/d/echr/HUDOC_Manual_ENG) (October 2022) describes CSV/Excel export of result lists; a keyword search of it and the [FAQ](https://www.echr.coe.int/documents/d/echr/hudoc_faq_eng) found no API. The JSON endpoint answered one test query [T].

Clause: texts "may be reproduced provided the source is acknowledged (© ECHR-CEDH) and the reproduction is made for private use or for the purposes of information and education in connection with the Court's activities. This authorisation is subject to the condition that the source is indicated and that any such reproduction is free of charge." Other uses, "in particular for commercial use, must request prior written permission".

- Permitted: private copies; free informational or educational reproduction with the credit.
- Not permitted without written permission: commercial use, or anything outside those purposes.
- Effect [I]: an MIT or Apache repository cannot pass on commercial rights in these texts, so do not ship them.
- The page also says the electronic version "remains subject to editorial revision". A hash and a retrieval date are therefore useful.

### 3.5 CENDOJ

Clause: "El usuario de la base de datos podrá consultar los documentos siempre que lo haga para su uso particular. No está permitida la utilización de la base de datos para usos comerciales, ni la descarga masiva de información. La reutilización de esta información para la elaboración de bases de datos o con fines comerciales debe seguir el procedimiento y las condiciones establecidas por el CGPJ a través de su Centro de Documentación Judicial."

- Permitted: individual consultation for private use.
- Not permitted: commercial use, bulk download, and building databases outside the CGPJ procedure.

Legal background:
- Ley 37/2007 applies to judgments, "sin perjuicio" of LOPJ art. 107.10 ([BOE-A-2007-19814](https://www.boe.es/buscar/act.php?id=BOE-A-2007-19814), second additional provision). That competence is now in LOPJ art. 560.1.10 ([BOE-A-1985-12666](https://www.boe.es/buscar/act.php?id=BOE-A-1985-12666)).
- The CGPJ's reuse regulation 3/2010 ([BOE-A-2010-17860](https://www.boe.es/buscar/doc.php?id=BOE-A-2010-17860)) was annulled by the Supreme Court on 2011-10-28 (appeal 42/2011) because the CGPJ lacked competence to regulate reuse by third parties, according to the [CGPJ's own report](https://www.poderjudicial.es/cgpj/es/Poder-Judicial/Consejo-General-del-Poder-Judicial/Actividad-del-CGPJ/Informes/Informe-relativo-a-los-efectos-de-la-sentencia-del-pleno-de-la-sala-3--del-TS-de-28-de-octubre-de-2011--declarando-la-nulidad-del-Reglamento-3-2010--sobre-Reutilizacion-de-Sentencias-y-Otras-Resoluciones-Judiciales). The BOE entry shows no annulment flag.
- So the force of the notice's reuse conditions is open to argument [I]. A small toolkit should not be the test case.

The search page returned 403 to curl. No scraper belongs in a public package. A helper that builds a link from ROJ or ECLI is enough.

## 4. Standards

| Standard | Verdict | Reason |
|---|---|---|
| ELI ([2012 conclusions, 52012XG1026(01)](https://publications.europa.eu/resource/celex/52012XG1026(01)); [2017, 52017XG1222(02)](https://publications.europa.eu/resource/celex/52017XG1222(02))) | Include | BOE and CELLAR supply it; it is the citation URL |
| ECLI ([2011, 52011XG0429(01)](https://publications.europa.eu/resource/celex/52011XG0429(01)); [2019, 52019XG1024(01)](https://publications.europa.eu/resource/celex/52019XG1024(01)); [format and resolver](https://e-justice.europa.eu/topics/legislation-and-case-law/european-case-law-identifier-ecli_en)) | Include | One identifier across CENDOJ, TC, CJEU, ECtHR |
| CELEX | Include for EU | CELLAR retrieval key |
| BOE-A id, HUDOC itemid | Include as `source_id` | Native retrieval keys |
| Akoma Ntoso ([OASIS Standard, August 2018](https://docs.oasis-open.org/legaldocml/akn-core/v1.0/akn-core-v1.0-part1-vocabulary.html)) | Over-engineering | Neither BOE nor HUDOC serves it through the endpoints used here; conversion is a project of its own |
| [Formex v4](https://op.europa.eu/en/web/eu-vocabularies/formex) | Over-engineering as output | Worth reading as input only if article-level EU extraction becomes a need |

Suggested record: `source`, `source_id`, `eli`, `ecli`, `celex`, `language`, `text_state` (original, consolidated, judgment), `requested_as_of`, `version_date`, `source_updated_at`, `retrieved_at`, `from_cache`, `source_url`, `citation_url`, `raw_sha256`, `sha256`, `licence_note`, `warnings`.

## 5. Provenance, citation checking, advice line

- Provenance: echr-py records source checksum, item id, language and query settings. legalize uses commit SHA plus separate publication and effective dates. eurlex-builder stores a config hash. opencaselaw publishes a hashed manifest. All per their READMEs.
- Hash scope: hash the bytes received as well as the derived text, or a formatting change looks like a source change [I].
- Citation checking: boe-insights-mcp checks existence, whether in force, and quoted words against current or older text. es-legal-mcp separates official records from web matches. verificador-legal states that it does not judge whether a citation applies.
- legalize's own issue #106 makes the key warning: a reproducible hash can make a wrong answer look more reliable.
- Advice line: EUR-Lex disclaims advice; claude-for-legal calls each output a draft for attorney review. For a retrieval tool, one README sentence is enough: it returns texts and dates, does not say what applies to a case, and consolidated texts are informative [I].

## 6. Publishing: legal and privacy points

- **Fixtures.** Prefer synthetic XML/JSON. Short BOE extracts are allowed with attribution, update date and the informative-text statement; EU texts with attribution. No HUDOC or CENDOJ texts. The BOE fixture in `tests/test_law_boe.py` uses a real act's title and ELI, so add attribution or make it synthetic.
- **Personal data in judgments.** GDPR arts. 9 and 10 cover special categories and criminal data ([Regulation (EU) 2016/679](https://www.boe.es/buscar/doc.php?id=DOUE-L-2016-80807)). The household exemption, art. 2(2)(c), covers purely personal activity; publishing a repository is hard to fit there [I]. LOPJ art. 235 ties third-party access to anonymisation. ECtHR judgments often name applicants [I]. Ship no judgments, keep the cache out of git, and send no telemetry.
- **Certificate.** The shipped intermediate matches the [FNMT copy](http://www.cert.fnmt.es/certs/ACCOMP.crt) by SHA-256 (F0:38:42:1F...:76:AB) and expires 2028-06-24 [T]. The FNMT root is already in certifi 2026.11.20 [T], so only the intermediate is needed. FNMT redistribution terms: [U].
  - Since Python 3.13 the default context sets `VERIFY_X509_PARTIAL_CHAIN` ([docs](https://docs.python.org/3/library/ssl.html)), so this intermediate becomes a trust anchor itself, and the code loads it for every host. Limit it to `.gob.es`, and add a test that fails before expiry.
- **Licence.** MIT or Apache-2.0 for code, plus a `DATA-TERMS` note per source. Do not copy code from the GPL and AGPL projects (R `eurlex`, `step21/eurlex`, `bettercallclaude-espana`).

## 7. Gaps

- CENDOJ search returned 403. The clause comes from the judiciary's electronic office page; the notice page on the CGPJ site says "No hay información disponible".
- The 2011 Supreme Court judgment itself was not read, only the CGPJ report.
- Tribunal Constitucional terms: the two URLs tried returned 404.
- CJEU: Curia's own reuse notice not found; EUR-Lex terms used instead.
- FNMT redistribution terms not found.
- Absence of rate limits means "none seen in the pages read", not "none exist".
- Third-party tools were not run. Point-in-time claims for them rest on READMEs, plus source for legalize and boe-insights-mcp.
- GitHub search covers names and descriptions, so tools with other wording may be missing.
- The Wayback and Arquivo.pt terms were not assessed.
