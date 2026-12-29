# Canadian federal law (Department of Justice)

Acts and regulations of the federal Parliament and government, compared by date from about 2021. **Not here: provincial and territorial law (for Ontario, British Columbia and Manitoba see [ca-provinces.md](ca-provinces.md)), court rulings, the yearly amending acts.** Most private law, such as contracts, rent, jobs in most trades and family matters, is largely provincial: say in the answer what you did not look into.

```bash
fazan search --in ca criminal code                 # gives numbers such as ca/C-46
fazan compare ca/C-46 737 "Form 23"
fazan law ca text ca/SOR-2002-227 --article 4 --as-of 20240101
```

- **The number** of an act is its chapter: `ca/C-46`. A regulation is `ca/SOR-2002-227` (or `SOR/2002-227`), `ca/SI-2019-1`, or `ca/CRC-870` for chapter 870 of the 1978 collection. An address on laws-lois.justice.gc.ca works too, with its section, its day and its language.
- **A provision** is `737`, `177.1`, `B.01.001`, `"Schedule 1"` or `"Form 23"`. `737(1)` gives the whole section.
- **French** binds equally: `--lang fr` on `fazan law ca search`, `text` and `applicable`. `fazan compare` uses English.

## Where the text comes from

The department publishes a file for each act on GitHub. Its site for readers refuses programs: Fazan never opens it, and gives its address for you and the user to look at. Do not fetch it with other tools.

- A file is written anew when the act changes, and each part says since when it is in force. The day of a file on GitHub is no date of the law.
- `in force since` is the newest date found inside the section. For old sections the department's dates often begin around 2003: the words can be older than that.
- Marginal notes and the history stand on note lines: they are not part of the act.

## What stops you, and why

- **"court rulings, provincial law and the changes of the last weeks are not shown here"** appears in every comparison. A section that a court has struck down stays in the text without a mark. Look for rulings, or say that you did not, with the link of the open point.
- **"the department keeps no older file":** the section changed after your day, and the files begin in February 2021. The page of the section shows earlier versions to people: ask the user to open it.
- **"tells of a change ... whose words it does not keep":** the section changed twice between two files. The same page shows both.
- **"it can have been made for the past":** a later file dates a change before your day, and the file of that time did not have it.
- **"the files speak for days up to":** your day is newer than the department's work.
- **"GitHub's limit is reached":** 60 questions an hour without a login, and one comparison takes one. Wait an hour. Fazan uses no token.

## Which date counts

- Under the rules stand the related provisions that the department prints with the act: the transitional rules of the acts that changed your section, and of the act itself. They often say which agreements, offences or proceedings keep the older words.
- A change that is enacted and not in force is a note of the comparison. Its words are never shown as the law.
- With no rule, the general ones are in the Interpretation Act, `ca/I-21`, sections 43 and 44.

## Reading the text

A raised figure is written `^2`. Pictures and some formulas are not in the text: `[IMAGE ...: see the page]`. The file leaves out a few tables and says so in capitals.
