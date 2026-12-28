# Law of Taiwan (全國法規資料庫)

Acts and regulations of the central government, in Chinese. The English pages of the site are translations, not the law.

```bash
fazan search --in tw 民法                            # Chinese words of the title
fazan compare tw/B0000001 205 1052
fazan law tw text tw/B0000001 --article 205 --as-of 20200131
```

- **The number** is the `pcode` of the site with `tw/` in front. The address of a law or of one article on `law.moj.gov.tw` works too.
- **A provision** is `24`, or `9-1` for 第九條之一. A paragraph (第九條第二項) gives the whole article.

## Dates

- The site files each text under the day the change was **promulgated**. The tool works out when it **started**: from the history of the act (沿革), and otherwise the third day after promulgation, counting that day (中央法規標準法, article 13).
- A decree can set the start later, or never. Such words stand in the text the site shows today. The tool gives the words in force and says that a change is waiting.
- "六個月後施行" without a day leaves two days open. Look for the exact day at the authority when your date falls there.

## Quotations

Copy them from the saved file. Ten characters are enough for one piece. `不得` and `得` differ by one character, and an exception often follows as a sentence of its own: `但……不在此限`.

## What stops you, and why

- **"it is not certain here whether it had started":** the history gives several starts for one change, or leaves it to a decree it does not name. Read the history printed there.
- **"other words here than the last change that the history names":** the history has a gap or a slip. Compare the texts on the site.
- **`CHECK: the Constitutional Court found these words ...`:** the text of the site still prints words that the court struck out. For one article the tool reads the rulings that the site lists for it, and prints them. For a whole act it does not.
- **"the site has no text ... for the change of":** it does not keep every old text.
- **`NOT IN FORCE ...: the act is repealed`:** the rules on older cases stand in the act that replaced it.

## Rules

Which cases a new wording covers often stands in a separate act: for 民法, the five 施行法 (`fazan search --in tw 民法親屬編施行法`). Search for one before you say that there is no rule.

## What it does not cover

- **Judgments of other courts and local rules.** Say in the answer that case-law was not searched.
- **Annexes that are files**, and authorities renamed by announcement: the text can still name the old one.
- **The last days:** the site adds the changes of a week on the Friday after it.
