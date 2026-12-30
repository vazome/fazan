# What the EU links to an act

The lists here come from CELLAR's records. They are leads: nothing is saved, and nothing here can be quoted as law. Fetch the act, then quote it.

## National law for a directive

`fazan law eu national 2019/771 --country Spain` lists the acts that Spain notified, newest first. Without `--country` it counts the acts of each state. Framework decisions work too (`2002/584/JHA`). Regulations have no list: they apply by themselves.

- It is what the state reported. A missing act does not prove that nothing was done, and a listed act does not prove that the directive was carried out well.
- It does not say from which day a national rule applies. Take the wording on the day from the national source.
- `read`: the command for the act, given only when its number is certain. Put in the day of the case. The act may only change others, or the source may lack it: the command then says so.
- `published`: the day in the gazette. `null`: CELLAR does not know it. `notified`: the day the state reported the act.
- `text`: the copy that the state sent, without later changes.
- `other_directives`: how many more directives the state reported the same act for. A state can report a whole code.

## Later decisions that cite a case

`fazan law eu cited-by C-49/14` lists the later judgments, orders and opinions of the EU courts that cite the judgment, newest first, each with the command that reads it (`read`). It takes a CELEX or ECLI number too. The last line says how many there are and how many are shown: `--limit 100` shows more.

- It never says whether a later judgment follows the case or departs from it. Read the paragraphs that name the case before you say so.
- An opinion of an Advocate General is not a decision of the Court.
- The list can be incomplete. An empty one does not prove that nobody cited the case. Decisions of national courts are not in it.
- Requests for a ruling that are still open are not listed: CELLAR's record of a request does not say whether it was decided, joined to another case or withdrawn.
