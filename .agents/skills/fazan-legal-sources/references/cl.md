# Chilean law (Ley Chile)

Laws, codes, decrees and regulations of Chile in Spanish, each as it stood on a day, from the Library of the National Congress (BCN).

```bash
fazan search --in cl "arrendamiento predios urbanos"   # words, or the number of a law: 21643
fazan compare cl/207436 2
fazan law cl text cl/207436 --article "152 bis" --as-of 2022-01-15
```

- **It needs a key of the user:** `LEYCHILE_API_KEY`, free, from https://www.bcn.cl/leychile/privado/admin/api/solicitud. Never ask for it in the chat, and never use the key of another person. It allows 500 requests a day.
- **The number** is the `idNorma` in the address of the law: `cl/207436` is the Código del Trabajo. The number of a law ("Ley 21.643") is another one: search for it.
- **An article** is `2`, `"152 bis"`, `183-A`, `"primero transitorio"`. In a law that holds several others, such as the one with the Código Civil, `"1 (del art. 2)"`, or the number of the part that the tool prints.
- **Is it official?** The act in the Diario Oficial counts. Ley Chile is the state's consolidated text.

## What to look at

- **The text can run ahead of the law.** When a change comes in steps, Ley Chile can print the last step from the first day. Only a note of the Library says so. The tool then names the note and does not say "the same": read the note on the page, and the transitional articles of the changing act.
- **A change that waits for an event** has no day. The tool says that its start is open. Never write a date for it.
- **Notes of the Library** are left out and not copied. The tool says where one stands.
- **A law replaced by a consolidated text** blocks from that day: compare the new text.
- **A repealed law** can still hold for older cases or for a part of the country. The transitional articles of the act that repealed it are printed.
- **`NOT KNOWN`** also when an article breaks off without a full stop, or when Ley Chile gives a new date and the same words.

## What it does not cover

- **Laws that Ley Chile has only as a PDF.** Open the page.
- **Pictures and tables drawn as pictures:** `[IMAGE: see the page]`.
- **Judgments**, also those of the Tribunal Constitucional on an article. Say that they were not searched.
