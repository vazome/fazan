# Laws of Australian states and territories (`au-states`)

Acts and regulations of Queensland, South Australia, Tasmania, Victoria, Western Australia and the Northern Territory, compared by date. In `fazan law --help` they stand under `au-states`: use the code of the state or territory (`au-qld`, `au-sa`, `au-tas`, `au-vic`, `au-wa`, `au-nt`) in place of `au-states`. **Not here: court rulings, federal law ([au.md](au.md)), and the law of the other states and territories.** Rent, most crimes, contracts and most work-safety law are state law, and a federal act can still stand above them: say in the answer what you did not look into.

```bash
fazan search --in au-qld residential tenancies
fazan compare au-qld/act-2008-073 57 "Schedule 1"
fazan law au-tas text au-tas/act-1997-082 --article 20 --as-of 2020-01-10
fazan compare au-sa/a/residential-tenancies-act-1995 80
```

- **The number** is the code of the state, then the number on its site: `act-2008-073` is Act No. 73 of 2008. Regulations are `sl-2025-0089` in Queensland and `sr-2012-122` in Tasmania. South Australia has no such number: it is `a/` for an act or `r/` for regulations and rules, then the title in small letters with dashes. Western Australia has the number of its page: `a693` for an act, `s4744` for regulations. The Northern Territory has the title as its address writes it, without apostrophes and with `bylaws` for by-laws. Victoria has `acts/` or `statutory-rules/`, then the title as the address of the site writes it. The address of a law on the site works too, with its day and section.
- **A provision** is `57`, `57A`, `"Schedule 1"` or `"Schedule 1 section 302"`. `57(1)` gives the whole section. The Criminal Codes are schedules of their acts: write the number alone.

| State | Number | The words of a day are proven by |
|---|---|---|
| Queensland | `au-qld/act-2008-073` + `57` | the site's version for that day. Older versions are converted PDFs without sections: in the two acts tested they end in 2014 and 2015 |
| South Australia | `au-sa/a/residential-tenancies-act-1995` + `80` | the site's RTF file for that day, which names its own first and last day. In the acts tested the files begin in November 2003; older versions are PDFs |
| Tasmania | `au-tas/act-1997-082` + `20` | the site's version for that day, from about 1 February 1997 |
| Western Australia | `au-wa/a693` + `30` | the site's HTML file for that day, in the tenancy act from 15 November 2005 |
| Northern Territory | `au-nt/residential-tenancies-act-1999` + `41` | the site's Word file for that day, which must name the same first day as the list of the site. In the tenancy act the files begin on 1 March 2000 |
| Victoria | `au-vic/acts/residential-tenancies-act-1997` + `31` | the site's Word file for that day, which must name the same first day as the list of the site. In the tenancy act the files begin on 1 July 2003; older versions are PDFs |

## What stops you, and why

- **"court rulings, federal law, changes that another law makes ..."** appears in every comparison. Look, or say that you did not, with the link of the open point.
- **"only as a converted PDF":** the words of that day exist, but not by section. Open the address and read by eye.
- **"the texts of the site begin on ...":** the act is older than its first text there. What was in force before is not known.
- **"the site says of this version":** a note of the site. It can tell of another law that changed how this one worked without touching its words, as in 2020 to 2022. Read that law.
- **"has more rules ... which do not name this provision":** the act keeps rules on older cases and none names your section. Read their titles.
- **"the act ended on ...":** look for the act that ended it and its savings. South Australia names it, the other sites do not.
- **"changed this provision, and its own text could not be read here":** open the act or the regulations at the address given and look for rules on older cases.
- **"does not name the law that did it":** open the legislative history of the act on the site.

## Queensland

- A section that has not started is marked by the site and shown as NOT YET IN FORCE. A subsection that has not started is in a note under the section, not in its text.
- The rules on older cases are mostly in the act itself, in chapters near its end, one for each amending act.
- The site has a bot check. If the tool says that no usable answer came, open the page yourself. Do not try again and again.

## South Australia

- **Search:** write the first word of the title too. The lists of the site go by first letter, and its own search refuses programs.
- **Slow:** the site asks for ten seconds between requests. A comparison of three dates takes about 40 seconds.
- **Sections that had not started** are printed by the site like all others. The tool reads the history at the end of the act, which says when its parts began. "began in steps" means that the history leaves your section open: read it.
- **The rules on older cases** come from schedules of the act and from the end of the file, where the site reprints those of the acts that changed it. The tool shows such an act as `no-41-of-2023`; it has no text of its own here.
- A small raised number that points to a note is left out of the text.
- Each copy has to carry the disclaimer of the site: keep the line "Source".

## Tasmania

- The site prints sections that have not started like all others. The tool reads section 2 and the proclamations. If no single day is found for the whole act, the first two years stay incomplete, and up to ten years it is an open point.
- A note under the section names each change and the day from which it applied.

## Western Australia

- The site leaves out what has not started and says so. Such a section is NOT YET IN FORCE here.
- The rules on older cases can stand in the act itself, in the notes at its end, or in the act that made the change. The tool looks in all three. That last act is shown as `no-11-of-2024`: find it on the site under "Acts as passed", by its year.
- Regulations that change other regulations (`sl-2024-143`, or a page of the Gazette) are not read: the comparison is then incomplete until you have looked.
- The PDF is the official version. The tool reads the HTML file of the same version.

## Northern Territory

- The site leaves out changes that have not commenced. The endnotes say when each act commenced, also in steps. A section that started later than the act is NOT YET IN FORCE until then; "commenced in steps" means that the endnotes leave your section open: read them.
- The rules on older cases are mostly in the act itself, in a Part near its end. The act that made the change is read as it was passed, and shown as `no-36-of-2023`. Changes by regulations (`sl-2021-23`) are not read: the comparison is then incomplete until you have looked.
- **"changed it with effect from":** an act can count from a day before it was passed. The version of that day does not show the change, so the answer is not known.
- **A repealed law** has the title without a year in its number, such as `au-nt/adult-guardianship-act`. Only its last text is read.
- The Criminal Code is Schedule I of its act, written here as Schedule 1. The act has another Schedule 1 inside the code: `"Schedule 1.2"`.
- The copy is not official, and must not be called so.

## Victoria

- **For personal use only.** The site reserves all rights. Read one act for one question of the person you help, and keep the copy with them. Quote what the answer needs, and do not publish the saved text. Do not fetch act after act.
- **The first versions of an act print sections that had not commenced** like all others. The endnotes say when each part did, and the tool goes by them. "commenced in steps" means that they leave your section open: read endnote 1.
- **"a notice of the site about this version":** the site puts a notice beside a version when a later act changed it from an earlier day, or when it has a misprint. The text does not have that change, so the answer is not known until you have read the notice.
- **"at the latest, and the version of the day does not have that change":** an act that was passed later counts from before your day. Read that act.
- **"does not list the versions between":** a numbered version is missing from the list. Look at the next one and at its table of amendments.
- **"the file has no list of them":** the file does not say which amendments are still to commence. Look at the acts passed lately.
- **"could not be worked into the text":** an act changed your section, and the words it wanted to change were not there. Read the explanation under the section.
- The rules on older cases are mostly in a schedule of the act. The act that made the change is read as it was made, and shown as `no-45-of-2018`. Changes by statutory rules (`sr-2021-21`) are not read: the comparison is then incomplete until you have looked.
- A small `amended by` under a section is a note of the site. Notes and examples printed in the section itself belong to acts passed since 2001; in an older act look whether an act put them in.
- In old files Word writes "Penalty:" itself, and the text here lacks it: "5 penalty units."
- The Word file is not the authorised version. That is the PDF on the page of the same version.

## Reading the text

- `text of the act since` is the start of the version of the whole act. The section can be older.
- A raised figure is written `^2`. Pictures and formulas stand as `[IMAGE ...: see the page]`.
- Check the words in the PDF of the site when one of them decides.

## Other states and territories

No comparison here. Give the person the official site: [New South Wales](https://legislation.nsw.gov.au), [ACT](https://www.legislation.act.gov.au).
