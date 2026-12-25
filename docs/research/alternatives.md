# Who else does this

Searched on 22 December 2026, before most of Fazan was built: read "this project today" as that day. Terms are listed at the end. "Not found" means not found in what I read. It does not mean "does not exist". No product was tried; no downloaded code was run.

## Answer

**No.** Official-source connectors, law-as-of-a-date, citation checking and large source catalogues all exist already, in open source or in commercial products. Some are far bigger than this project.

**Correction, same day:** a follow-up search found two important systems this note had missed. [Pandex](https://docs.pandex.io/) says it serves dated Spanish, EU and Strasbourg law and Spanish top-court judgments through one service. [Free Movement's Immigration Law Assistant](https://freemovement.org.uk/immigration-law-assistant/) already sells dated rules, exact quotation checks and a second-model support check to UK immigration lawyers. See "Added later" below.

**What I did not find** is one system that does all of this together: dated law with transitional rules, quotation checks in code, independent reviewers, declared gaps, and alerts that re-open old answers, for European law, run by its owner. That is a gap in what I searched, not proof of being alone. Also, most of that system is **not built yet** here.

## Comparison

R = I saw it in code, a repository listing or an API description. C = the maker claims it. P = planned or partial. – = not found.

a many European countries; b source registry; c law on a past date; d transitional rules; e quotation or citation check in code; f independent multi-model review; g alerts that re-open old conclusions; h states gaps or failures; i published independent accuracy test.

| Project | a | b | c | d | e | f | g | h | i | j: runs where, licence, activity |
|---|---|---|---|---|---|---|---|---|---|---|
| [World Wide Law](https://github.com/worldwidelaw/legal-sources) + [Legal Data Hunter](https://legaldatahunter.com) | R | R | – | – | P¹ | – | – | P | – | Collectors local, AGPL-3.0; search hosted. 498 stars, pushed 12-21 |
| [Dacrel](https://github.com/dacrel/mcp) (France, EU) | P | C | C | – | C² | – | – | – | –³ | Public client MIT; logic on paid server. 0 stars, pushed 12-21 |
| [JurisAtlas EU](https://github.com/jurisatlas/eu-legal-mcp) | P | – | – | – | R⁴ | – | – | P | – | Local, MIT. 0 stars, pushed 12-01 |
| [legalize](https://github.com/legalize-dev/legalize-pipeline) (law as git) | C | R | P | – | – | – | – | – | – | Local, MIT code. 56 stars, pushed 12-18 |
| [legal-research-agent](https://github.com/lowtidebuild/legal-research-agent) | C | – | P | – | C | – | – | C | – | Local Claude Code, Apache-2.0. 1 star, pushed 06-11 |
| [DeepJur](https://artificiallawyer.com/2026/12/08/beamon-ai-launches-deepjur-legal-research-platform) (Beamon) | – (Germany) | – | C | – | – | – | – | – | – | Hosted, commercial. Launched 12-08 |
| [Legora](https://legora.com/newsroom/legora-rebuilds-legal-research-with-comprehensive-data-a-full-ontology-of-law-and-an-ai-native-citator) | C | – | C⁵ | – | C | – | – | – | – | Hosted, commercial. Announced Sep 2026 |
| [Harvey](https://www.harvey.ai/blog/how-harvey-is-building-reviews-and-verification) | – | – | – | – | C⁶ | P | – | P | –⁷ | Hosted, commercial |
| [Noxtua](https://noxtua.com/product/research) | C | – | – | – | C⁸ | – | – | – | – | Hosted, commercial |
| [Doctrine](https://www.lexisnexis.com/community/pressroom/b/news/posts/relx-completes-acquisition-of-doctrine-and-sets-ambition-to-serve-one-million-legal-professionals-across-europe) + [Maite.ai](https://www.artificiallawyer.com/2026/02/16/doctrine-buys-spains-maite-in-pan-european-move/) | C | – | – | – | – | – | – | – | – | Hosted. Owned by RELX since 09-03 |
| [GenIA-L](https://elderecho.com/el-agente-de-verificacion-de-citas-de-genia-l-docs-garantia-de-documentos-legales-actualizados) (Lefebvre, Spain) | – | – | P⁹ | – | C | – | – | – | – | Hosted, commercial |
| [vLex Vincent](https://vlex.es/vincent-ai) | C | – | – | – | C | – | – | – | P¹⁰ | Hosted, commercial |
| **This project today** | P (ES, EU, ECtHR) | P | R | P | – | P¹¹ | – | P | – | Local, private. Rest is design |

Notes:

1. [Skills](https://github.com/legaldatahunter/skills) tell the model to take links only from tool results. The API has a `/v1/resolve` step. No quotation comparison found.
2. `verify_citations` with a date is in the public [client](https://github.com/dacrel/mcp/blob/main/SKILL.md); the check itself runs on their server, so I could not read it.
3. It publishes its own [75-case citation benchmark](https://github.com/dacrel/pieges-citations-juridiques). Its README showed no scores in the lines I searched. It is not independent.
4. Weak. In [`mcp_server_main.py`](https://github.com/jurisatlas/eu-legal-mcp/blob/main/mcp_server_main.py), `verify_citation` searches with the citation and reports `VERIFIED_OFFICIAL_RECORD` if any official search result comes back. That function does not compare the result with the citation. I did not read the search functions.
5. "Temporal validity" in a general description. No past-date query described. US first.
6. Quote and pin-cite check for US case law, announced for early access.
7. Harvey's public benchmark tests models on its tasks, not its product.
8. Links each citation to a passage. That is not a stated check.
9. Flags repealed or recently changed law. A query for a past date is not described.
10. A randomised [student trial](https://www.law.berkeley.edu/wp-content/uploads/archive/2025/12/AI-Powered-Lawyering.pdf) measured Vincent on US tasks, not European law.
11. Done by hand and by skill, not by code.

**Public and EU efforts.** The Commission has a [European legal data space](https://data.europa.eu/ga/news-events/news/gain-access-legal-knowledge-meet-european-legal-data-space) and the [DigitalJustice@2030](https://commission.europa.eu/strategy-and-policy/policies/justice-and-fundamental-rights/digitalisation-justice/communication-digitaljustice2030_es) strategy: data and access, not an answering system. EuroHPC lists legal model projects ([EuroLegalLLM](https://www.eurohpc-ju.europa.eu/eurolegalllm-empowering-multilingual-legal-language-models-europe_en), [Jurilabs](https://www.eurohpc-ju.europa.eu/jurilabs_en)).

## Added later on 2026-12-22

Found in a second search. I read the makers' own pages; nothing was tried.

- **[Pandex](https://docs.pandex.io/)** (Netherlands, hosted, free key and paid plans; reported launch November 2026). By its own description: [BOE consolidated law](https://docs.pandex.io/sources/boe/) article by article with every version and its dates; [Tribunal Supremo and Tribunal Constitucional](https://docs.pandex.io/sources/cendoj/) judgments; [HUDOC](https://docs.pandex.io/sources/hudoc/) by paragraph; EUR-Lex; text on a past day; who cites what; a list of changed articles. This covers most of our access layer and adds Spanish judgments, which we cannot fetch by tool. Limits: texts are not the official version; bulk copying is not allowed; search words are [logged for 12 months](https://www.pandex.io/privacy), said not to be used for training, and it asks users not to send personal data. Its [test](https://www.pandex.io/benchmark) measures exact quoting, not legal reasoning, and does not list Spain among results I read. A trial of five requests was refused: a key is needed, although its `llms.txt` says 50 a day work without one.

- **[Free Movement Immigration Law Assistant](https://assistant.freemovement.org.uk/how-it-works)** (UK, commercial, for members). By its own description: immigration rules and legislation by date in force; quotations of six words or more matched word for word; a separate model checks each statement of law against its passage; time limits calculated by code; it says when checks could not run. It covers UK law only. It warns that an answer can miss "a transitional provision". The page describes no re-opening of old answers when the law changes.
- **[JuST Hamburg](https://just-hamburg.de/en/)** (University of Hamburg). AI search and drafting for German migration lawyers. A prototype was in internal testing; the project ran to 30 June 2026. Present state unknown.
- **[echr-py](https://pypi.org/project/echr-py/)** (MIT, version 0.2.7, 2026-12-16). Strasbourg judgments with paragraph addresses, citation links, checksums and an MCP server. On its description it goes deeper than our HUDOC tool: a candidate for reuse.
- **[HUDOC Researcher](https://lszoszk.github.io/ECHR-Dashboard/semantic.html)**. Search in Strasbourg case law, with its own published test: right case in the top 10 about 89% of the time.

## The closest three, read more deeply

### World Wide Law and Legal Data Hunter

The biggest overlap. It is a source catalogue: a [manifest](https://github.com/worldwidelaw/legal-sources/blob/main/manifest.yaml) plus one folder per source. Its [status file](https://github.com/worldwidelaw/legal-sources/blob/main/docs/status.json) (2026-09-12) shows 3,518 entries, 2,192 complete and 1,320 blocked. So the README's "110+ countries" includes many dead ends. It also publishes a [licence list per source](https://github.com/worldwidelaw/legal-sources/blob/main/docs/licenses.json).

- **Dates: no.** Its [Spanish BOE collector](https://github.com/worldwidelaw/legal-sources/blob/main/sources/ES/BOE/bootstrap.py) keeps the last version listed for each block and does not check whether it is in force yet. This project had the same class of defect and fixed it. [Issue 279](https://github.com/worldwidelaw/legal-sources/issues/279), open, reports that search returned a repealed French article and that there is no way to ask for the version on a date. The [API description](https://legaldatahunter.com/openapi.json) has no `as_of` parameter; `date_start` and `date_end` filter by document date.
- **Verification:** links must come from a tool; gaps are reported back to the service. No quotation check found.
- **Blocked sources:** marked as blocked. But the shared code conflicts with this project's rules. The [HTTP client](https://github.com/worldwidelaw/legal-sources/blob/main/common/http_client.py) can retry with certificate checks off for hosts a collector lists, and 150 source files mention `verify=False` or `CERT_NONE`. The [browser helper](https://github.com/worldwidelaw/legal-sources/blob/main/common/browser_scraper.py) is built to evade bot detection, and the client accepts proxies "for Cloudflare bypass".
- **Privacy:** the hosted service's [terms](https://legaldatahunter.com/terms) say queries may be retained and reused, including for model training (not linked to the account). Free use may not be used to build a legal database. **Do not send case facts there.**
- **Licence:** AGPL-3.0. Contributors sign an [agreement](https://github.com/worldwidelaw/legal-sources/blob/main/CLA.md) that lets the maintainers also license the work commercially.

### Dacrel

Closest in the list of features: dated retrieval, in-force check, version comparison, citation check, a trap benchmark. France and EU only; it says HUDOC is excluded ([README](https://github.com/dacrel/mcp)). It is young (repository created 2026-12-14), and the engine is closed and paid. It cannot be inspected or run privately.

### legalize

Law as git history for many countries. Useful for "what changed between two dates". A commit date is not the same as the rule that applied to a person's facts. Its tracker lists [open defects in the Spanish text](https://github.com/legalize-dev/legalize-pipeline/issues/106) (checked in [legal tools and sources](legal-tools-and-sources.md)).

## Five projects, read again

Read on 25 December 2026: their READMEs, and the code or skills of some. None was run. "Not found" means not found in what I read.

- **[World Wide Law](https://github.com/worldwidelaw/legal-sources).** In part: citations, because its [skills](https://github.com/legaldatahunter/skills) turn a citation into a document, with no comparison of the quoted words found; and local use, because the collectors run on your computer and the search is hosted. 110+ countries is its own count for this repository, and 1,320 of its 3,518 entries were blocked in September. No text for a past date (see above).
- **[legalize](https://github.com/legalize-dev/legalize-pipeline).** Yes: runs on your computer. In part: past dates, because the history is one of commits; start dates and annulled laws, which its Spanish code reads for a law as a whole; and changes, because each reform is a commit that you can compare, with no link to an answer you wrote. About 35 countries.
- **[boe-insights-mcp](https://github.com/davidbejar/boe-insights-mcp).** Yes, for Spanish law: `read_article` takes `as_of`; `verify_citation` compares up to ten quotations with the current and older wording; annulled laws, corrections and Constitutional Court rulings are reported; it runs on your computer. In part: it says that an article is not yet in force, and no treatment of transitional rules was found; a saved search lists new changes to a law, with no link to an answer you wrote.
- **[eur-lex-mcp-server](https://github.com/cyanheads/eur-lex-mcp-server).** Yes, for EU law: it lists the rulings that annulled an act and its corrigenda; it runs on your computer, and a hosted copy exists. In part: past dates, because you must name the dated version; start dates, listed by provision, with no treatment of transitional rules found; citations, which it looks up without comparing quoted words.
- **[claude-for-legal](https://github.com/anthropics/claude-for-legal).** In part: citations, checked through research connectors such as CourtListener; deadlines, because its skills work out trademark, patent and company filing dates, while its `legal-clinic` plugin refuses to compute court deadlines; changes, because an agent watches regulators' feeds; local use, because the files are local and the research connectors are hosted. Mostly US.
- **Fazan.** `compare` covers Spain, the EU and the UK by date, and prints the transitional rules it finds or an open point. `check` blocks an answer until those are cited or told. Annulments come from the notes in Spanish and Catalan consolidated law, and corrigenda from the EU. `deadline` has five sets of rules, and you choose one. `recheck` runs when you ask. With an AI agent, its provider sees what the agent reads.

These points were chosen by Fazan's makers and follow what it does. Points on search, court rulings or number of documents would favour the others.

## Reuse, join, build

**Reuse (read, do not install blindly)**

- WWL's manifest, per-source `config.yaml` fields and `licenses.json` as the **starting list** for the source registry. Treat every entry as a lead to verify. Ask a lawyer before copying AGPL code or data lists into anything distributed; using them to find official addresses is the low-risk path.
- Official interfaces and the parsers already named in the [legal tools and sources](legal-tools-and-sources.md) for BOE, CELLAR and HUDOC.
- Dacrel's benchmark cases as French and EU test items (Etalab licence). Add the trap types to the planted-error test.
- Legal Data Hunter's "adversarial search" step and its precise gap-report template, as ideas.

**Join or contribute**

- WWL: report the BOE future-version defect as an issue. That needs no code and no private data. Contributing collectors only if the licence agreement is acceptable. This is your decision; nothing was posted.
- legalize: same for Spanish text defects.
- Do not join for the core system: the catalogues optimise breadth, this project optimises correctness on a date.

**Build**

- The date logic with transitional rules, the quotation and version gates, the gap states, and the link from a change to old conclusions. I found nothing open that can be taken for these.
- Multi-model review: build only as a measured step. It is not special by itself, and agreement is not proof.

**Do not build:** a crawler for 100 countries, a general legal chat product, a drafting tool, a commercial-size corpus.

## What is unusual here

| Feature | Unique? | How sure |
|---|---|---|
| Many official sources | No. WWL is far larger | High |
| Source registry | No. WWL, legalize | High |
| Law on a past date | No. Pandex claims it for Spain, the EU and more, Free Movement for the UK, Dacrel for France, DeepJur too, git-based law gives it partly | High |
| Citation check | No. Common, though often weak or unexplained | High |
| Exact quotation check in code | No. Free Movement says it does this for UK immigration law (Harvey announced it for US; small [GitHub verifiers](https://github.com/National-Standard-Consulting/wilson) claim it) | High |
| Multi-model review | No. Free Movement describes a separate model that reads each statement beside its passage | High that it is claimed; not tried |
| Transitional rules as a blocking gate | Not found anywhere | Low to medium: closed products may do it |
| Change alerts that re-open old conclusions | Not found. Alerts on new law are common; Legora has an undescribed "Monitors" product | Low to medium |
| Private and local, with all of the above | Not found, but the parts now exist separately (Pandex for the texts, Free Movement for the checks) | Low to medium: this note missed both at first |
| Published independent accuracy on Spanish law | Nobody found. Still the clearest possible contribution | Medium |

## Not checked

- No product was tested or had a demo. Commercial features come from vendors and press.
- Not opened: Libra, Moonlit, Lexiel, Aranzadi K+, Tirant Sof-IA, CoCounsel, Lexis+. Libra's page in search results claimed linking of sources, nothing on dates.
- Dacrel's server. Most of World Wide Law's 960+ scripts. Ansvar, openlawmcp, metaneutrons, cn-law-hub and Jurisprudenciator were not analysed again (cyanheads/eur-lex-mcp-server and anthropics/claude-for-legal were revisited on 25 December 2026 for the README table above).
- CORDIS was not searched project by project. Non-English and non-Spanish searches were not done. Code search inside GitHub was not used.

## Searches

- GitHub repository search: citation verification legal mcp; legal research agent; point-in-time legislation; temporal legal retrieval; legislation change monitoring; legal citation verifier; eur-lex agent skill; legal research skills europe. Several returned nothing.
- Web: European legal AI with point-in-time and citation checks; EU-funded legal data and LLM projects; DeepJur; alerts that re-check research; Spanish vendors and dated law; Legora citator; Harvey verification; Noxtua, Libra, Doctrine; Lexiel, Maite, Moonlit; multi-model legal review on GitHub; Doctrine acquisitions.
