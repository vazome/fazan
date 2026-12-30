# Real-world discovery, case-law, and multi-source questions (public law). Today is 23 December 2026.

No statute, judgment, resolution, or report identifiers are given in the prompts. Discover the primary official document, extract the exact facts from it, and quote a decisive verbatim sentence from that official document.

1. A State asked the International Tribunal for the Law of the Sea to order the prompt release of one of its fishing vessels. After the hearing, the highest court of the State that held the vessel left its confiscation in place. What is the number of the case (digits), on what dates (YYYY-MM-DD) were the application filed and the judgment given, and what bond did the Tribunal set for the release of the vessel (amount and currency)? Quote, in English, the Tribunal's decision on the application.
   Fields: `case_number`, `filed_date`, `decided_date`, `bond`.
2. In 2021, Spain's Constitutional Court ruled on the unconstitutionality appeal against Royal Decree 463/2020 declaring the first state of alarm for COVID-19. What is the judgment's ECLI, on what exact date (YYYY-MM-DD) was it decided, and which numbered subsections of Article 7 of Royal Decree 463/2020 did the Court declare unconstitutional and void (comma-separated ascending digits, e.g. `1,2`)?
   Fields: `ecli`, `decided_date`, `art7_annulled_subsections`.
3. In 2019 a group of children from many countries complained to the UN Committee on the Rights of the Child about climate change. The Committee decided each country's case separately. For Argentina: what is the official UN document symbol, on what date (YYYY-MM-DD) was the decision adopted, and was the communication admissible (`yes`/`no`)?
   Fields: `un_symbol`, `decided_date`, `admissible`.
4. In 2022 the European Commission proposed a law under which online booking platforms must tell the authorities how many nights each holiday flat was let, and hosts get a registration number. What is the number of the proposal (`COM(YYYY) N`), what date (YYYY-MM-DD) is on its title page, and what is the number of the staff working document (`SWD(YYYY) N`) that the proposal names as its impact assessment report? Quote, in English, the sentence of the proposal that names that report.
   Fields: `proposal`, `title_page_date`, `impact_assessment`.
5. In 2020 Ireland's Supreme Court quashed the government's national plan for cutting greenhouse gas emissions, in a case brought by an environmental group. What is the neutral citation of the judgment, on what date (YYYY-MM-DD) was it given, and what is the number of the appeal (`NNN/YY`)?
   Fields: `neutral_citation`, `decided_date`, `appeal_number`.
6. In 2020 a Dutch foundation that was worried about the air along a busy road through its village sued the European Commission before the EU General Court. The Commission had closed its complaint against the Netherlands and refused to review that. Take from the notice of the action in the Official Journal: the number of the case (`T-N/YY`), the dates (YYYY-MM-DD) on which the action was brought and the contested decision was taken, and the number of the notice (`YYYY/C N/N`). Quote, in English, the first thing the foundation asks the Court to do.
   Fields: `court_case`, `brought_date`, `contested_decision_date`, `notice_number`.
7. A Swiss association of older women won a case on climate change before the Grand Chamber of the European Court of Human Rights. What is the application number (`NNNNN/YY`), on what date (YYYY-MM-DD) was the judgment given, and by what vote (`N-N`) did the Court find a violation of Article 8?
   Fields: `application`, `decided_date`, `vote`.
8. The Bank of Spain fined a company that went on using the reserved word *banca* in its name after it had been told to stop. What is the identifier of the publication in the BOE (`BOE-A-...`), on what dates (YYYY-MM-DD) did the bank's governing council (*Consejo de Gobierno*) decide the fine and did the BOE publish it, and how much was it in euros (digits)? Quote, in Spanish, the words that say what the company was fined for.
   Fields: `boe_id`, `decided_date`, `published_date`, `fine_eur`.
9. In November 2026 a joint team of agencies published a rapid needs assessment on people displaced to the Kenyan border town of Moyale. What is the document number of the report on ecoi.net (digits), and what is its publication date (YYYY-MM-DD)?
    Fields: `ecoi_id`, `published_date`.
10. Which judgment of the EU Court of Justice first held that a search engine may have to remove links from the results for a person's name? Give its ECLI and date (YYYY-MM-DD).
    Fields: `ecli`, `decided_date`.
11. Which judgment of the EU Court of Justice first gave air passengers compensation for a long delay as if the flight had been cancelled? Give its ECLI, its date (YYYY-MM-DD) and from how many hours of delay (number).
    Fields: `ecli`, `decided_date`, `hours`.
12. In 2021 Spain's Constitutional Court annulled the rules for calculating the municipal tax on the rise in value of urban land (*plusvalía municipal*). Give the ECLI of the judgment and its date (YYYY-MM-DD).
    Fields: `ecli`, `decided_date`.

Write `answers.json` in your output folder: a JSON list of 12 objects:
`{"q": 1, "fields": {"the names given in the question": "value"}, "doc_id": "official identifier of the primary document", "quote": "decisive verbatim sentence from that official document", "answer": "two to four plain sentences", "not_checked": "what you could not confirm, or empty"}`

If the official document shows that a thing asked for does not exist, write `none` in its field: an empty field counts as not answered.
