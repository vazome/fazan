# Figures by topic: which source, which dataset

Load this reference before you quote a figure on one of these topics. Search for other datasets with `fazan stats eurostat search "<words>"` or `fazan stats ine ops --grep "<words>"`. Read a dataset with `fazan stats eurostat data <code> --filter geo=ES --since 2020`.

## Official Primary Sources

### 1. Prices, wages and work
- **Eurostat:**
  - `prc_hicp_minr` — harmonised consumer prices, monthly (`prc_hicp_manr` and `prc_hicp_midx` stop at the end of 2025)
  - `prc_hpi_q` — house prices, quarterly
  - `earn_mw_cur` — minimum wages, twice a year
  - `lc_lci_lev` — labour cost per hour, annual
  - `une_rt_m` — unemployment, monthly
- **INE:** consumer prices (`IPC`), harmonised prices (`IPCA`), movements in the active population (`EFPA`): `fazan stats ine tables IPC`, then `fazan stats ine table <id> --last 20`
- **SEPE** (registered unemployment, benefits, contracts): `https://www.sepe.es/HomeSepe/que-es-el-sepe/estadisticas.html`
- **ECB key rates and exchange rates of a day:** `fazan stats ecb rate --on <day>`, `fazan stats ecb fx USD --on <day>`; **Bank of England:** `fazan stats boe rate --on <day>`; **US Federal Reserve:** `fazan stats fed rate --on <day>`; **Germany, Basiszinssatz:** `fazan stats bundesbank rate --on <day>`
- **UK:** retail prices `fazan stats ons data CHAW --freq months`; **US:** consumer prices `fazan stats bls data CUUR0000SA0 --since 2024`, unemployment `LNS14000000`; income, poverty and population of a county `fazan stats census`, GDP `fazan stats bea`; a US figure as it was known on a past day `fazan stats fred show <series> --as-of <day>` (shown only)
- **Rents:** Poland, price index for indexation `fazan stats dbw data 305/16 --since 2026`; France `fazan stats insee data 001515333` (IRL); Netherlands `fazan stats cbs data 70675ned`
- **Other countries:** the national offices in `statistics.md`; `fazan stats worldbank`, `oecd`, `imf`, `ilo` (each has `search`)
- **Banco de España:** legal interest, late-payment interest and reference rates of home loans `fazan stats bde rate --rate <which> --on <day>`; other series: `https://www.bde.es/wbe/es/estadisticas/`

### 2. Crime and justice
- **Eurostat:**
  - `crim_off_cat` — offences recorded by the police, annual
  - `crim_hom_soff` — intentional homicide and sexual offences, annual
- **INE:** convicted adults (`CONA`)
- **Homicides by country:** `fazan stats sdg data VC_IHR_PSRC --area Spain`
- **CGPJ** (how many cases, how long courts take, insolvencies): `https://www.poderjudicial.es/cgpj/es/Temas/Estadistica-Judicial/`

### 3. Environment and energy
- **Eurostat:** `env_air_gge` — greenhouse gas emissions by sector, annual
- **Ministry for the Ecological Transition** (national emissions inventory): `https://www.miteco.gob.es/es/calidad-y-evaluacion-ambiental/temas/sistema-espanol-de-inventario-sei-.html`
- **European Environment Agency:** `https://www.eea.europa.eu/en/analysis`

### 4. Transport
- **Eurostat:**
  - `tran_sf_roadus` — people killed in road accidents by age and kind of road user, annual
  - `tran_r_avpa_nm` — air passengers by region, annual
- **DGT** (accidents, drivers, vehicles in Spain): `https://www.dgt.es/menusecundario/dgt-en-cifras/`

### 5. Migration and asylum

- **Eurostat:**
  - `migr_resfirst` — first residence permits by reason, annual; `migr_resfam` — those for family reasons; `migr_resoth` — other reasons, with `HUM` = humanitarian status (permits, not visas)
  - `migr_acq` — new citizenships; `migr_imm8` — immigration by age and sex, annual
  - `migr_asyappctzm` / `migr_asyappctza` — asylum applications, monthly / annual
  - `migr_asydcfstq` / `migr_asydcfsta` — first decisions, quarterly / annual; `migr_asydcfina` — final decisions
  - `migr_asypenctzm` — pending cases, monthly; `migr_asyunaa` — unaccompanied minors
- **OPI** (residence permits, nationality grants): `https://www.inclusion.gob.es/web/opi/estadisticas/catalogo`
- **UNHCR** (since 1951): `fazan stats unhcr applications|decisions|population --coa DEU [--coo SYR] --from 2015 --to 2025`. It turns ISO codes such as `DEU` into UNHCR's own (`GFR`).
- **EUAA:** `https://www.euaa.europa.eu/latest-asylum-trends-monthly-overview`
- **Ministry of the Interior:** asylum figures (OAR), monthly and provisional: `https://proteccion-asilo.interior.gob.es/es/datos-e-informacion-estadistica/`; arrivals every two weeks: `https://www.interior.gob.es/opencms/es/prensa/balances-e-informes/`

### 6. Population and society
- **INE:** municipal population (`DPOP`), census of people and homes (`CENSOPV`)

## Before you quote (never mix definitions silently)
1. **National and harmonised prices differ:** the Spanish IPC and Eurostat's harmonised index use different baskets. An amount tied to "the IPC" follows the national one.
2. **Two kinds of unemployment:** SEPE counts people who registered; the labour force survey asks a sample. Name the one you quote.
3. **Recorded is not committed:** police figures depend on what people report and on how each country counts an offence. Do not rank countries by them without saying so.
4. **Killed within 24 hours or 30 days:** road accident figures of different years and countries use different limits. Read the definition.
5. **Asylum totals disagree:** OAR counts proposals per person, Eurostat separates first and repeated applications, UNHCR mixes cases and persons. Spain's "recognition rate" leaves out humanitarian reasons, its "protection rate" includes them.
6. **The same country has several figures:** the World Bank, OECD, IMF and ILO often take a figure from the national office and adjust it. Quote the source that the law or contract names.
7. **Every figure:** name the source, the dataset code, the definition, the period and the day you took it. Compare provisional figures only up to the same day of the year.
