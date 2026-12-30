# Law of South Korea (국가법령정보센터)

Acts (법률), presidential decrees (시행령) and ministerial rules (시행규칙) in Korean, each article as it stood on a day, from the Ministry of Government Legislation (법제처). No key is needed.

```bash
fazan search --in kr 근로기준법                         # Korean words of the name, or the official short name
fazan compare "kr/근로기준법 시행령" 30
fazan law kr text kr/001872 --article 43의2 --as-of 20220601
```

- **The law** is `kr/` and the number behind `lsId=` in its address (`kr/001872`), `kr/` and its Korean name, or an address on `law.go.kr`. After `fazan law kr text` and `applicable` the name alone works too. Older names and official short names are found.
- **English names cannot be looked up.** The service does not know them, and the tool does not guess. Find the Korean name first, and say in the answer where you got it.
- **An act number** (법률 제17470호) names one act that changed laws. The service does not find laws by it.
- **An article** is `6`, or `6의3` or `6-3` for 제6조의3. `6-3` is never paragraph 3: a paragraph (`제6조제3항`) gives the whole article. An annex is `"별표 1"`.

## What to look at

- **`NOT KNOWN` because a part had not started.** The service prints words from the first day of a version, also when a note ([시행일 ...]) says that they start later for smaller firms. Read the note, and say which day counts for the firm in the case.
- **A note on the Constitutional Court (헌법재판소)** blocks too. A provision can be void while its words are still printed. Read the decision.
- **The rules on older cases** come from the supplementary provisions (부칙). `이 법 시행 후 최초로 체결되거나 갱신된 ...부터 적용한다` means that only contracts made or renewed after the start fall under the new words. `종전의 규정에 따른다` means that the old law goes on. The service picks these rules out by their titles, so others can be missing: the tool prints the address where all of them stand.
- **Published is not started.** One act can start on several days, and an act published earlier can start after a later one. The tool goes by the start.
- **A law wholly rewritten (전부개정)** gives its articles new numbers. The tool says when that happened between your dates: look for the rule under other numbers.
- **`NOT YET IN FORCE`, for a law that sounds old:** a law of the same name can have been there before, under another number. The tool names it when it finds one.
- **Annexes and tables:** an article that points to an annex (별표) can stay the same while the annex changes. Compare the annex by itself.

## Quotations in Korean

- Copy them from the saved file. `<개정 2020.6.9>` belongs to the printed line: leave it out by ending the quotation before it.
- "Not" and exceptions stand at the end: `하지 아니한다`, `못한다`, or a new sentence with `다만`. Quote on to the full stop.

## The unofficial copy

When the official service fails, and only then, the tool reads `legalize-kr` on GitHub. The saved file and the warnings say `UNOFFICIAL COPY`, and `fazan check` blocks quotations from it.

- It is a lead. Tell the user that the official service did not answer, and run the command again later.
- It often says that it cannot decide: its files hold every act published so far, also those that had not started.
- It files laws by name. With a number alone it cannot be used: ask with the Korean name.

## What it does not cover

- **Court rulings and decisions of the Constitutional Court.** The site has them, Fazan does not read them. Say that they were not searched.
- **The clause on the start of an act (시행일)** and other supplementary provisions than those on older cases: open the address that the tool prints.
- **Local ordinances (자치법규), notices of ministries (고시, 훈령, 예규), treaties, and the English translations.**
- **A law published in the last days** can come into the service late, says the ministry.
