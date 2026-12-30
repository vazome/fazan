# Australian federal law (Federal Register of Legislation)

Acts of the federal Parliament, regulations and other instruments, compared by date. **Not here: the law of the states and territories, court rulings.** Rent, most contracts, most crimes and much of family and traffic law are state law. Queensland, South Australia, Tasmania, Victoria, Western Australia and the Northern Territory (`au-states`): [au-states.md](au-states.md). Say in the answer what you did not look into.

```bash
fazan search --in au privacy                       # words of the title; the search can take 20 seconds
fazan compare au/C2004A03712 6 "Schedule 1 clause 3"
fazan law au text au/F2009L02356 --article "Schedule 3.1" --as-of 20240101
```

- **The number** is the id of the act on the register with `au/` in front: `au/C2004A03712`, `au/F2009L02356`. Its address on legislation.gov.au works too, with its day. An id with a C in the middle (`C2022C00321`) is one version: the tool names the act.
- **A provision** is `6`, `6AA`, `8-1`, `135.1`, `"Schedule 1"` or `"Schedule 2 section 18"`. `6(1)` gives the whole section. The Australian Consumer Law is Schedule 2 of the Competition and Consumer Act 2010. The Criminal Code is the schedule of its act: write its number alone.

## What stops you, and why

- **"court rulings, changes that another law makes without altering this text ..."** appears in every comparison. Another law can change how a section works without a trace in its words. Look, or say that you did not, with the link of the open point.
- **"the register has no text of that time":** the register lists the version and has no file. This is common before 1997 and happens later for some weeks or months. The words of the version before are not taken for that day.
- **"does not mark where a section begins":** mostly acts as made before 1996. Open the page and read by eye.
- **"in the act since ..., and in force from ...":** the register dates an act from the assent. Its sections often start later. The tool reads the start from the notes at the end of the act, or from section 2.
- **"does not tell when it started":** the notes give no day for this provision. Read section 2 and look for a proclamation.
- **"lacks changes that were in force":** the register says so itself. Read the acts that made the last versions.
- **"md not incorp":** an amendment did not fit the words, and the office left it out.
- **"do not name the law that did it":** the words differ, and the notes are silent. Look through the laws listed.

## Which date counts

- The rules are the "application, saving and transitional provisions". The notes at the end of an act say where each amending act has them, and the tool prints those items.
- Some acts keep them in schedules of their own. The Fair Work Act 2009 does. If none names your section, the tool lists the ones that belong to the same amending act: read their titles.
- An item can speak of ten sections. Only the paragraphs that can concern yours are printed, and a note says how many are left out.
- With no rule, the general one is section 7 of the Acts Interpretation Act 1901, `au/C1901A00002`.

## Reading the text

- `text of the act since` is the start of the version of the whole act. The section can be older.
- A raised figure is written `^2`. Pictures and some formulas stand as `[IMAGE ...: see the page]`.
- The PDF on the register is the authorised version. Check the words there when one of them decides.
