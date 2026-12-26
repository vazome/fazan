# Statutes of US states

One section of a state's statutes, on the dates of a case. **Not here: court rulings, federal law, state regulations, city and county rules.** Any of these can decide the case, and a city can be stricter than its state: say in the answer what you did not look into.

```bash
fazan search --in us-tx property code late fee
fazan compare us-tx/PR 92.019
fazan law us-tx text us-tx/PR/92.019 --as-of 20190801
```

- **The number** is the code of the state, then the code, title or chapter: the table below shows it. A full usual citation works too: `"Tex. Prop. Code § 92.019"`. A citation without the state does not.
- **A provision** is one section. A paragraph such as `92.019(a)` gives the whole section.
- **Another state:** `fazan sources find "<state>"`. A state that is not in the table has no comparison here.

| State | Number | The words of a day are proven by |
|---|---|---|
| Texas | `us-tx/PR` + `92.019`: two letters for the code | the state's own text for any day since 1 January 2004 |
| Florida | `us-fl/83` + `83.57`: the chapter | yearly editions, and the act that made a change; from 1 January 1998 |
| Pennsylvania | `us-pa/68` + `5105`: the title | today's text and its dated history, back to the last change only |
| California | `us-ca/CIV` + `1950.5`: three or four letters for the code | archives of the codes, one for each two-year session since 2011 |

## What stops you, and why

- **"does not prove the words of this date":** no words are shown for that day, and the comparison stays incomplete. Do not fill the hole with the words of another day. The open point names the acts or the page where a person can look.
- **"court rulings, federal law ..."** stands in every comparison. Look for them, or say that you did not, with the link of the open point.
- **"more than one text with the number":** two acts of one session can each change or add a section, and both are law. Say which one fits the case.
- **"the text says that it or a part of it expires":** the words are still printed after their last day.
- **"a note of the source speaks of a ruling":** a court struck the section or an act behind it. Read the ruling before you rely on the words.
- **"what they say about older cases could not be read here":** the act that made a change often says whether it covers leases, accidents or suits from before it. Ask the person to open the address and look for a section on its application.

## Which date counts

Under RULES stand the sections of the acts that say when a change starts and for whom, such as "applies only to a lease entered into on or after". Quote the one that fits. When an act gives only its first day, whether it reaches older contracts is a question of the state's case law: leave it open.

## Texas

- Search ranks nothing. Name the code first (`property code late fee`) to look in that code only.
- The site says on its page how far it has worked in the last session. A change that the site has not worked in yet is told as an open point.
- Laws outside the codes (Vernon's Civil Statutes) and the constitution are not read.

## Florida

- An edition comes out in the summer or later. Until it does, the comparison warns that changes of this year can be missing.
- The notes of the editors give acts and their first days. They are not law: quote the act.
- When neither the edition nor a plain sentence of the act gives the first day, the day stays open.

## Pennsylvania

- Only the Consolidated Statutes (`Pa.C.S.`) are here. Much law, among it the Landlord and Tenant Act, stands outside them and is cited as `P.S.`: the search does not find it, and that does not mean there is none.
- A first day such as "eff. 60 days" was counted by program from the day of the act. The comparison says so when the day of the case lies beside it.

## California

- The first question fetches up to 25 MB for each session it needs, and keeps it.
- A text that began after one archive and was replaced before the next stands in neither. Section 1950.5 of the Civil Code between April and December 2025 is such a case: it is told as not proven.
- The newest archive is some days or weeks old: the open point gives the day.
- The acts are not read, so every change has an open point with the address of its bill. **Never open leginfo.legislature.ca.gov with a program:** it asks for a human check. The addresses are for the person.
- `in force since` is the operative day when the history gives one, else the effective day.
