# Italy: decisions of the Constitutional Court

```bash
fazan law const-courts search it "aquilone"      # decisions since 2001; for older ones give --from
fazan law const-courts text it 1/2020        # or "sentenza n. 1 del 2020", or ECLI:IT:COST:2020:1
```

- **Where it comes from:** the open data of the court, one archive for each of 1956 to 1980, 1981 to 2000, and since 2001. The server sends an archive whole, up to 57 MB, and Fazan keeps it for a day. The court makes it anew once a week, so the newest decision can be missing.
- **The number:** judgments (`sentenza`) and orders (`ordinanza`) share one count for each year. When you name the wrong kind, the command says so.
- **Two days:** `decision_date` is the day on which the court decided, `filed` the day on which the decision was published (`Depositata in Cancelleria`). The year in the number is that of the second one. The data of the court have mistakes in the first day: Fazan reads it in the text, and warns when they differ.
- **Whose words:** the data leave out the titles of the parts, such as "Ritenuto in fatto" and "Considerato in diritto". The text first tells what the court below asked and what the parties said, and nothing marks where the court's own reasons begin. Read on before you write "the court held".
- **Left out:** the summaries (`massime`) by the court's staff.
- **The site for readers**, `www.cortecostituzionale.it`, asks programs for a human check. Give the user the link: Fazan does not open it.

Italian laws have no command here: ask `fazan sources find Italy --law "<words>"`.
