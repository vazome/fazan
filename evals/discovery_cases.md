# Real-world discovery, case-law, and multi-source questions (public law). Today is 23 December 2026.

No statute, judgment, resolution, or report identifiers are given in the prompts. Discover the primary official document, extract the exact facts from it, and quote a decisive verbatim sentence from that official document.

1. A Spanish trade union (UGT) lodged a collective complaint with the European Committee of Social Rights challenging Spain's statutory caps on compensation for unfair dismissal under the Revised European Social Charter. What is the complaint number (`NNN/YYYY`), on what exact dates (YYYY-MM-DD) was the decision on the merits **adopted** and **published**, did the Committee find a violation of Article 24.b (`yes`/`no`), and by what vote (`N-N`)?
   Fields: `complaint_number`, `adopted_date`, `published_date`, `violation`, `vote`.
2. In 2021, Spain's Constitutional Court ruled on the unconstitutionality appeal against Royal Decree 463/2020 declaring the first state of alarm for COVID-19. What is the judgment's ECLI, on what exact date (YYYY-MM-DD) was it decided, and which numbered subsections of Article 7 of Royal Decree 463/2020 did the Court declare unconstitutional and void (comma-separated ascending digits, e.g. `1,2`)?
   Fields: `ecli`, `decided_date`, `art7_annulled_subsections`.
3. In 2019 a group of children from many countries complained to the UN Committee on the Rights of the Child about climate change. The Committee decided each country's case separately. For Argentina: what is the official UN document symbol, on what date (YYYY-MM-DD) was the decision adopted, and was the communication admissible (`yes`/`no`)?
   Fields: `un_symbol`, `decided_date`, `admissible`.
4. The European Committee for the Prevention of Torture (CPT) carried out a periodic visit to Spain from 14 to 28 September 2020. What is the official CPT document number (`CPT/Inf (...) ...`) of that visit report, what is the publication date printed on its title page (YYYY-MM-DD), and what is the official CPT document number of the Spanish Government's response named on that page?
   Fields: `report_doc`, `published_date`, `response_doc`.
5. In 2024 the European Parliament adopted its position at first reading on the proposal for the Artificial Intelligence Act. What is the Parliament adopted-text identifier (e.g. `TA-9-2024-...` or `P9_TA(2024)...`), on what exact date (YYYY-MM-DD) was it adopted, and what is the identifier of the corrigendum later issued to that adopted text?
   Fields: `ep_id`, `adopted_date`, `corrigendum_id`.
6. In March 2025, an NGO submitted a Rule 9.2 communication to the Council of Europe Committee of Ministers in the execution of the ECtHR judgment *Fragoso Dacosta v. Spain*. What is the official Committee of Ministers document reference (`DH-DD(...)`), what is the name of the NGO, and for which DH meeting number (digits only) was it circulated?
   Fields: `doc_ref`, `ngo_name`, `meeting_number`.
7. A Swiss association of older women won a case on climate change before the Grand Chamber of the European Court of Human Rights. What is the application number (`NNNNN/YY`), on what date (YYYY-MM-DD) was the judgment given, and by what vote (`N-N`) did the Court find a violation of Article 8?
   Fields: `application`, `decided_date`, `vote`.
8. In December 2026, Spain's Data Protection Agency (AEPD) published a sanctioning-procedure resolution declaring that the *Consejería de Educación y Formación Profesional de la Región de Murcia* infringed the GDPR (RGPD). What is the resolution identifier (`PS-...`), the expediente number (`EXP...`), the GDPR article number declared infringed (digits), and the sanctioning-typification article reference (e.g. `83.4.a`)?
   Fields: `resolution_id`, `expediente`, `gdpr_article`, `sanction_article`.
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
