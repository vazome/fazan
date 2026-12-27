# Laws of Australian states

Acts and regulations of Queensland and Tasmania, compared by date. **Not here: court rulings, federal law ([au.md](au.md)), and the law of the other states and territories.** Rent, most crimes, contracts and most work-safety law are state law, and a federal act can still stand above them: say in the answer what you did not look into.

```bash
fazan search --in au-qld residential tenancies
fazan compare au-qld/act-2008-073 57 "Schedule 1"
fazan law au-tas text au-tas/act-1997-082 --article 20 --as-of 20200110
```

- **The number** is the code of the state, then the number on its site: `act-2008-073` is Act No. 73 of 2008. Regulations are `sl-2025-0089` in Queensland and `sr-2012-122` in Tasmania. The address of a law on the site works too, with its day and section.
- **A provision** is `57`, `57A`, `"Schedule 1"` or `"Schedule 1 section 302"`. `57(1)` gives the whole section. The Criminal Codes are schedules of their acts: write the number alone.

| State | Number | The words of a day are proven by |
|---|---|---|
| Queensland | `au-qld/act-2008-073` + `57` | the site's version for that day. Older versions are converted PDFs without sections: in the two acts tested they end in 2014 and 2015 |
| Tasmania | `au-tas/act-1997-082` + `20` | the site's version for that day, from about 1 February 1997 |

## What stops you, and why

- **"court rulings, federal law, changes that another law makes ..."** stands in every comparison. Look, or say that you did not, with the link of the open point.
- **"only as a converted PDF":** the words of that day exist, but not by section. Open the address and read by eye.
- **"the texts of the site begin on ...":** the act is older than its first text there. What was in force before is not known.
- **"the site says of this version":** a note of the site. It can tell of another law that changed how this one worked without touching its words, as in 2020 to 2022. Read that law.
- **"has more rules ... which do not name this provision":** the act keeps rules on older cases and none names your section. Read their titles.
- **"the act ended on ...":** the site does not say here which act ended it. Look for that act and its savings.
- **"does not name the law that did it":** open the legislative history of the act on the site.

## Queensland

- A section that has not started is marked by the site and shown as NOT YET IN FORCE. A subsection that has not started stands in a note under the section, not in its text.
- The rules on older cases are mostly in the act itself, in chapters near its end, one for each amending act.
- The site has a bot check. If the tool says that no usable answer came, open the page yourself. Do not try again and again.

## Tasmania

- The site prints sections that have not started like all others. The tool reads section 2 and the proclamations. If no single day is found for the whole act, the first two years stay incomplete, and up to ten years it is an open point.
- A note under the section names each change and the day from which it applied.

## Reading the text

- `text of the act since` is the start of the version of the whole act. The section can be older.
- A raised figure is written `^2`. Pictures and formulas stand as `[IMAGE ...: see the page]`.
- Check the words in the PDF of the site when one of them decides.

## Other states and territories

No comparison here. Give the person the official site: [New South Wales](https://legislation.nsw.gov.au), [Victoria](https://www.legislation.vic.gov.au), [Western Australia](https://www.legislation.wa.gov.au), [South Australia](https://www.legislation.sa.gov.au), [ACT](https://www.legislation.act.gov.au), [Northern Territory](https://legislation.nt.gov.au).
