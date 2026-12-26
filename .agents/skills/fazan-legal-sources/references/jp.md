# Japanese law (e-Gov)

Acts, cabinet orders, ordinances and rules, in Japanese. No other language is the law.

```bash
fazan search --in jp 消費者契約法                      # Japanese words of the title, or the usual short name
fazan compare jp/412AC0000000061 9 12-3
fazan law jp text jp/412AC0000000061 --article 9 --as-of 20200131
```

- **The number** is the law id of e-Gov, 15 characters, with `jp/` in front. The address of a law or of one article on `laws.e-gov.go.jp` works too. In a comparison the date in an address does not count; `text` uses it when there is no `--as-of`.
- **A provision** is `39`, `39-2` or `39の2` for 第三十九条の二, `附則2` for the act's own supplementary provisions, `"附則（令和四年法律第五十九号）第二条"` for those of an act that changed it, `別表第一` for an annex. `39-2` is never paragraph 2: a paragraph (`第三十九条第二項`) gives the whole article.

## Quotations in Japanese

- Copy them from the saved file. The check compares every character: `１８`, `18` and `十八` are three different texts. "…" and 「…」 both count as a quotation.
- **Ten characters** are enough for one piece.
- **"begins or stops inside a word or a number, or just before the "not" of its verb":** できる and できない differ only at the end. Quote on to the next comma or full stop.
- **"the sentence says more than this quotation":** an exception (ただし, を除く, この限りでない) or a "not" follows. The program knows the usual words only. Read the sentence to its end yourself.

## What stops you, and why

- **"has no text this old":** e-Gov has the version in force on 1 April 2017 and all later ones. The law was there before, in words that are not here.
- **"has no such provision in its text since ...":** a version holds only the provisions that had started. A new act often starts in steps.
- **"lost its effect at a time that e-Gov does not give":** for acts that expired, the end date on the site is only the day the file was closed.
- **`NOT IN FORCE ...: the act is repealed`:** e-Gov goes on giving the text. The rules on old cases stand in the act that repealed it, which e-Gov often does not have: read the official gazette (`kanpo.go.jp`).
- **"lies ahead":** coming versions have estimated dates, and are not given as law.

## Rules

- They come from the supplementary provisions (附則). `なお従前の例による` means that the old law goes on for these cases.
- e-Gov dates the act as a whole. The tool reads the versions between your dates to find the act that changed your provision, and says so in a note. Without that, it lists every act that may have done it.
- A start such as `公布の日から起算して一年を超えない範囲内において政令で定める日` is set by a cabinet order. The day itself is the start of the version.
- e-Gov prints most supplementary provisions of other acts as extracts: `略` means that something was left out.

## What it does not cover

- **Acts that only change others**, notices (告示), circulars (通達), treaties, rules of the Supreme Court, by-laws of prefectures and towns.
- **Judgments.** Say in the answer that case-law was not searched.
- **Forms and formulas** that are pictures: marked `[IMAGE: see the page]`.
- **An amendment of the last days:** e-Gov adds one some days after the gazette prints it.
