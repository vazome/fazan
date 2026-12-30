"""Belgian law from Justel, on small invented acts: what a provision said on each date, and what stops a wrong answer."""
from __future__ import annotations

import unittest

from fazan import be, justel, passages
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM
from fazan.act import recognise
from tests.country import CountryCase

HARBOUR, CHANGER, LATER = "2010009001", "2020009002", "2026009003"
OLD = "Le capitaine du port peut demander au plus quarante euros pour chaque nuit."
NEW = "Le capitaine du port peut demander au plus soixante euros pour chaque nuit."
RULE = "L'article 2 ne s'applique qu'aux bateaux arrivés après l'entrée en vigueur de la présente loi."
INSERTED = "Le port affiche ses prix à l'entrée du quai."


def anchor(number: str) -> str:
    return f"<A NAME='Art.{number}' HREF='#Art.0'>Art.</A> <A HREF='#Art.9'> {number}</A>. "


def article(number: str, words: str, *notes: str) -> str:
    """An article as the page prints it, with its notes below a line."""
    told = "".join(f"<BR>&nbsp;&nbsp;(<font color=red>{n}</font>)&lt;{text}&gt;" for n, text in enumerate(notes, 1))
    return f"{anchor(number)}{words}" + (f"<BR>&nbsp;&nbsp;----------{told}" if notes else "") + "<BR><BR>&nbsp;&nbsp;"


def changed(words: str, n: int, note: str) -> str:
    """Words between the brackets of a change, with its note behind the small number, as in today's page."""
    mark = f"<sup><font color=red><a href=#t title='<{note}>'><span style='color:red;'>{n}</span></a></font></sup>"
    return f"[{mark} {words}]{mark}"


def title(words: str) -> str:
    return f"<A NAME='LNK0001' HREF='#LNKR0001'>{words}</A><BR><BR>&nbsp;&nbsp;"


NOTE = "L <A HREF=/x target=_blank>2020-02-03/07</A>, art. 5, 003; En vigueur : 01-03-2020"
PLAIN_NOTE = "L 2020-02-03/07, art. 5, 003; En vigueur : 01-03-2020"


class Belgian(CountryCase):
    not_alone = ("Art. 1",)  # this page of an old version has it no more
    module = be
    act, article = f"be/{HARBOUR}", "2"

    def setUp(self) -> None:
        super().setUp()
        self.now = [article("1", "La présente loi vaut pour tous les ports."), article("2", changed(NEW, 1, PLAIN_NOTE), NOTE)]
        self.put(*self.now)
        self.archive(2, [("03-02-2020", "10-02-2020", [("2", "01-03-2020")])], article("1", "La présente loi vaut pour tous les ports."), article("2", OLD))
        self.put(
            anchor("1") + "Dans l'article 2 de la loi du 1er avril 2010 sur les ports, le mot \"quarante\" est remplacé par le mot \"soixante\".<BR>",
            title("CHAPITRE 2. - Disposition transitoire"), article("2", RULE), title("CHAPITRE 3. - Entrée en vigueur"), article("3", "La présente loi entre en vigueur le 1er mars 2020."),
            numac=CHANGER, file="2020-02-03/07", name="3 FEVRIER 2020. - Loi modifiant la loi sur les ports", start="1 mars 2020", published="10 février 2020", archives=0, by="cn_search=2020020307",
        )

    def address(self, numac: str = HARBOUR, lang: str = "fr", archive: int = 0, by: str = "") -> str:
        extra = f"&cn_search=2010040105&arch={archive:03d}" if archive else ""
        return f"{be.PAGES}article.pl?language={lang}&lg_txt={lang[0]}&{by or f'numac_search={numac}'}{extra}"

    def put(self, *parts: str, numac: str = HARBOUR, file: str = "2010-04-01/05", name: str = "1 AVRIL 2010. - Loi sur les ports", start: str = "1 mai 2010", published: str = "15 avril 2010",
            archives: int = 2, listed: tuple[tuple[str, str, str], ...] = (("03-02-2020", "10-02-2020", "2"),), by: str = "", end: str = "</html>", lang: str = "fr") -> None:
        rows = "".join(f"<li>\n<a href='x'>\nLoi du {made} publié le {day} \n</a>\n</li>\n<p>Articles modifiés :<br> {names}</p>" for made, day, names in listed)
        older = f'<p><strong><a href="/cgi_loi/article.pl?language=fr&numac_search={numac}&arch={archives:03d}&lg_txt=f">{archives} versions archiv&eacute;es </a></strong></p>' if archives else ""
        self.site[self.address(numac, lang, by=by)] = f"""<title>Banque de donn&eacute;es Justel</title>
            <div id="list-title-1" class="box"><h2 id="list-link-1">Titre</h2><span class="tag">{numac}</span><p class="list-item--title">{name}</p><div class="plain-text">
            <p><strong>Publication: </strong>{published}</p><p><strong>Dossier num&eacute;ro:</strong>  {file}</p><p><strong>Entr&eacute;e en vigueur :</strong> {start} </p>{older}</div>
            <h2 id="inhoud">Table</h2><h2 id="text" class="list-title">Texte</h2> {''.join(parts)}
            </div><div id="list-title-sw_mr"><h2 id="sw_ad">Fiche des modifications</h2><ul>{rows}</ul></div><div class="links"><h2 id="list-link-lien_1">Liens</h2>
            <a id="link-text" class="links-link" href="{be.SITE}eli/loi/2010/04/01/{numac}/justel">x</a></div>{end}""".encode("cp1252")

    def archive(self, number: int, rows: list[tuple[str, str, list[tuple[str, str]]]], *parts: str) -> None:
        """An older version. rows: the changes up to the one that ended it, newest first, with the articles and the day until which each held."""
        table = "".join(
            f"<p>Modifi&eacute; par &nbsp;&nbsp;LOI<b>&nbsp;&nbsp;du&nbsp;&nbsp;</b>{made} <b>&nbsp;&nbsp;publi&eacute; le&nbsp;&nbsp;</b> {day}"
            + "".join(f"<BR>&nbsp;&nbsp; Art. {names}<BR>&nbsp;&nbsp;&nbsp;<b>En vigueur jusqu'au&nbsp;&nbsp;</b> {until}" for names, until in held)
            + (f'<a href="article.pl?language=fr&arch={number - n:03d}&lg_txt=fr">Version archiv&eacute;e</a></p>' if n else '<A HREF="#page">Voir texte ci-dessus</A></p>')
            for n, (made, day, held) in enumerate(rows)
        )
        self.site[self.address(archive=number)] = f"""<title>Banque de donn&eacute;es Justel</title><div id="list-title-1"><span class="tag">{HARBOUR}</span><p class="list-item--title">Loi</p></div>
            <h2 id="inhoud">Table</h2><h2 id="text">Texte</h2> {''.join(parts)}</div><h2 id="sw_roi">Fiche des modifications</h2>{table}<h2 id="list-link-lien_1">Liens</h2></html>""".encode("cp1252")

    def unknown(self, by: str) -> None:
        """Justel's answer to a number it does not have: the page ends right after it."""
        self.site[self.address(by=by)] = f'Justel <ol><li>\n<span class="item">Numac : {by.partition("=")[2]}</span>\n </li>\n </ol>\n </nav>\n </div>\n'.encode()

    def stopped(self, *args: str) -> int:
        """The exit code of `text ...`, or of a comparison of an article on some days."""
        with self.assertRaises(SystemExit) as stop:
            self.compare(*args[1:], article=args[0]) if args[0] != "text" else self.run_law(*args)
        return stop.exception.code

    # -- the wording on each date

    def test_two_wordings_and_the_rule_that_chooses(self) -> None:
        days = ("2015-01-01", "2022-01-01")
        record, saved = self.compare(*days)
        self.assertEqual((record["decision"], record["gaps"], record["article"], record["rules_found"]), ("choose", [], "Art. 2", 2))
        self.assertIn("[text of the act since 20100501]", saved.replace("in force since 20100501", "text of the act since 20100501"))
        self.assertIn("### art_2 — Art. 2 [in force since 20200301]", saved)
        self.assertNotIn("est remplacé", saved, "the amendments themselves are no rules on the start")
        file = self.file(record)
        rule = f'"{RULE}" [Règle]({file}#rule).'
        self.assertEqual(self.check(f'Le texte disait "{OLD}" [Art. 2]({file}#day1). {rule}', *days), "passed ")
        self.assertIn("not of", self.check(f'Le texte disait "{OLD}" [Art. 2]({file}#day2). {rule}', *days))
        self.assertIn("not found word for word", self.check(f'Le texte disait "{OLD.replace("quarante", "cinquante")}" [Art. 2]({file}#day1). {rule}', *days))

    def test_the_first_day_of_a_change_is_its_own(self) -> None:
        self.assertIn(OLD, self.run_law("text", self.act, "--article", "2", "--as-of", "20200229")[1])
        self.assertIn(NEW, self.run_law("text", self.act, "--article", "2", "--as-of", "20200301")[1])

    def test_a_text_of_a_day_can_be_quoted_for_that_day(self) -> None:
        record, _ = self.run_law("text", self.act, "--article", "2", "--as-of", "2015-01-01")
        self.assertEqual((record["jurisdiction"], record["official"], record["act_status"], record["unmerged_changes"], record["version_or_as_of"]), ("be", True, "in_force", [], "20150101"))
        rule = f'"{RULE}" [Règle]({self.file(self.compare("2015-01-01")[0])}#rule).'
        quoted = f'Le texte disait "{OLD}" [Art. 2]({self.file(record)}#day1). {rule}'
        self.assertEqual(self.check(quoted, "2015-01-01"), "passed ")
        self.assertIn("not for 20220101", self.check(quoted, "2022-01-01"))

    def test_an_unchanged_article_is_the_same(self) -> None:
        record, _ = self.compare("2015-01-01", "2022-01-01", article="1")
        self.assertEqual((record["decision"], record["gaps"]), ("same", []))
        self.assertFalse([a for a in self.asked if "&arch=" in a], "no older page is needed")

    # -- before, after, not at all

    def test_before_the_act_and_before_its_start(self) -> None:
        record, saved = self.compare("2009-01-01", "2010-04-20")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"], record["decision"]), ("not_published", "not_yet_in_force", "choose"))
        self.assertIn("NOT YET IN FORCE on this date: the act starts 20100501", saved)
        self.assertEqual(self.stopped("text", self.act, "--article", "2", "--as-of", "20100420"), EXIT_NOT_FOUND)

    def test_a_repealed_article(self) -> None:
        note = "Abrogé par L 2020-02-03/07, art. 6, 003; En vigueur : 01-03-2020"
        self.put(*self.now, f"{anchor('2bis')}<BR>&nbsp;&nbsp;&lt;{note}&gt; <BR>")
        self.archive(2, [("03-02-2020", "10-02-2020", [("2***2bis", "01-03-2020")])], article("2", OLD), article("2bis", INSERTED))
        record, saved = self.compare("2015-01-01", "2022-01-01", article="2 bis")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("NOT IN FORCE on this date: repealed from 20200301", saved)
        self.assertIn(INSERTED, saved)

    def test_an_article_inserted_later(self) -> None:
        self.put(*self.now, article("2/1", changed(INSERTED, 1, "Inséré par " + PLAIN_NOTE), "Inséré par " + NOTE))
        record, saved = self.compare("2015-01-01", "2022-01-01", article="2/1")
        self.assertEqual(record["act_status"], {"day1": "not_in_force", "day2": "in_force", "today": "in_force"})
        self.assertIn("the act has no such provision in the version of this date", saved)

    def test_an_article_that_had_begun_and_is_not_in_the_older_version(self) -> None:
        """It is not known then: the version was kept before the insertion was worked in."""
        self.put(article("2/1", INSERTED, "Inséré par L 2020-02-03/07, art. 6, 003; En vigueur : 01-01-2021", "L 2020-12-01/08, art. 9, 004; En vigueur : 01-01-2023"), archives=3)
        self.archive(3, [("01-12-2020", "10-12-2020", [("2/1", "01-01-2023")])], article("2", OLD))
        self.unknown("cn_search=2020120108")
        record, _ = self.compare("2020-06-01", "2022-01-01", article="2/1")
        self.assertEqual((record["act_status"]["day2"], record["decision"]), ("unknown", "incomplete"))

    def test_a_repeal_overtakes_the_changes_listed_before_it(self) -> None:
        self.put(f"{anchor('2')}<BR>&nbsp;&nbsp;&lt;Abrogé par {PLAIN_NOTE}&gt; <BR>", listed=(("01-02-2011", "10-02-2011", "2"),))
        self.assertEqual(self.run_law("text", self.act, "--article", "2")[0]["unmerged_changes"], [])

    def test_the_last_article_of_the_table_is_read(self) -> None:
        """The only change of the act, and the article has no note of it: the text can lack it."""
        self.site[f"{be.PAGES}rech_res.pl?language=fr&ddd=2011-02-01&ddf=2011-02-01&pdd=2011-02-10&pdf=2011-02-10&fr=f&trier=promulgation"] = b"Justel </html>"
        self.put(article("1", "Un."), article("2", OLD), archives=0, listed=(("01-02-2011", "10-02-2011", "1; 2"),))
        self.assertEqual(len(self.run_law("text", self.act, "--article", "2")[0]["unmerged_changes"]), 1)

    def test_what_does_not_exist_and_what_fails(self) -> None:
        self.assertEqual(self.stopped("text", self.act, "--article", "77"), EXIT_NOT_FOUND)
        self.unknown("numac_search=2010A09999")
        self.assertEqual(self.stopped("text", "be/2010A09999"), EXIT_NOT_FOUND)
        self.site[self.address()] = b"<html>Service unavailable</html>"
        self.assertEqual(self.stopped("text", self.act), EXIT_UPSTREAM)
        self.put(*self.now, end="")
        self.assertEqual(self.stopped("text", self.act), EXIT_UPSTREAM, "a page cut off in the middle has lost articles")
        self.put(*self.now)
        del self.site[self.address(archive=2)]
        self.assertEqual(self.stopped("2", "2015-01-01"), EXIT_UPSTREAM, "a missing version is a failure, not an unchanged text")

    # -- the traps of the source

    def test_an_older_version_can_lack_a_change_that_had_begun(self) -> None:
        """Justel worked the change of 2021 in after the one of 2023, though it came in as the earlier number."""
        first, second = "L 2020-02-03/07, art. 5, 003; En vigueur : 01-01-2021", "L 2020-12-01/08, art. 9, 004; En vigueur : 01-01-2023"
        self.put(article("2", NEW, first, second), archives=3)
        self.archive(3, [("01-12-2020", "10-12-2020", [("2", "01-01-2023")]), ("03-02-2020", "10-02-2020", [("2", "01-01-2021")])], article("2", OLD))
        self.unknown("cn_search=2020120108")
        record, saved = self.compare("2022-01-01")
        self.assertTrue(any("the act 2020-12-01/08, which changed the provision from 2023-01-01, could not be read" in g for g in record["gaps"]))
        self.assertIn("CHECK: this change had begun by the day and is not in these words", saved)
        self.assertIn("marked", self.check(f'Le texte disait "{OLD}" [Art. 2]({self.file(record)}#day1).', "2022-01-01"))
        self.put(article("2", NEW, "remplacé par " + second), archives=3)  # the note on the change of 2021 is gone: the table still tells it
        self.assertIn("had changed this from 2021-01-01, and it is not in these words", self.compare("2022-01-01")[1])

    def test_a_whole_act_marks_what_its_version_lacks(self) -> None:
        """The change that ended the version had begun in one article and not in the other."""
        note = "L 2020-02-03/07, art. {}, 003; En vigueur : {}"
        self.put(article("1", "Un."), article("2", NEW, note.format(5, "01-03-2020")), article("3", "Trois nouveau.", note.format(6, "01-03-2024")), article("4", INSERTED, "Inséré par " + note.format(7, "01-03-2020")))
        self.archive(2, [("03-02-2020", "10-02-2020", [("2***4", "01-03-2020"), ("3", "01-03-2024")])], article("1", "Un."), article("2", OLD), article("3", "Trois ancien."))
        _, saved = self.run_law("text", self.act, "--as-of", "20220101")
        heads = {line.split()[1]: line for line in saved.splitlines() if line.startswith("### ")}
        self.assertEqual({name: "CHECK" in line for name, line in heads.items()}, {"art_1": False, "art_2": True, "art_3": False, "art_4": True})
        self.assertIn("Trois ancien.", saved)

    def test_a_change_without_a_day_does_not_lead_the_whole_act_back(self) -> None:
        self.archive(2, [("03-02-2020", "10-02-2020", [("2", "01-03-2020")]), ("01-02-2011", "10-02-2011", [("1", "indéterminée")])], article("1", "Un."), article("2", OLD))
        self.assertIn(OLD, self.run_law("text", self.act, "--as-of", "20150101")[1])
        self.assertFalse([a for a in self.asked if "&arch=001" in a])

    def test_a_number_that_leads_to_the_wrong_version_is_looked_up(self) -> None:
        self.put(article("2", NEW, PLAIN_NOTE.replace("003", "002")))
        self.archive(1, [("01-02-2011", "10-02-2011", [("1", "01-03-2011")])], article("2", "Un texte plus ancien."))
        self.assertIn(OLD, self.run_law("text", self.act, "--article", "2", "--as-of", "20150101")[1])

    def test_a_change_from_before_the_versions_is_not_known(self) -> None:
        self.put(article("2", f"{NEW} &lt;L 1999-02-03/07, art. 5, <b> En vigueur : </b> 01-03-2015&gt;"), archives=0, listed=())
        self.unknown("cn_search=1999020307")
        record, saved = self.compare("2012-01-01")
        self.assertEqual(record["decision"], "incomplete")
        self.assertIn("[the words of 2012-01-01 could not be read]", saved)
        self.assertEqual(self.stopped("text", self.act, "--article", "2", "--as-of", "20120101"), EXIT_UPSTREAM)

    def test_a_law_published_that_has_not_begun(self) -> None:
        search = f"{be.PAGES}rech_res.pl?language=fr&ddd=2026-07-01&ddf=2026-07-01&pdd=2026-07-20&pdf=2026-07-20&fr=f&trier=promulgation"
        self.site[search] = f'Justel <a href="article.pl?numac_search={LATER}&x" class="list-item--title">\n1 juillet 2026. - Loi sur les nuits au port</a></html>'.encode()
        self.put(*self.now, listed=(("01-07-2026", "20-07-2026", "2"), ("03-02-2020", "10-02-2020", "2")))
        amends, start = article("4", "Dans l'article 2 de la loi sur les ports, un mot est remplacé."), "La présente loi entre en vigueur le 1er janvier 2028."
        self.put(amends, article("9", start), numac=LATER, file="2026-07-01/03", start="1 janvier 2028", archives=0, listed=())
        record, saved = self.run_law("text", self.act, "--article", "2")
        self.assertEqual(record["unmerged_changes"], [])
        self.assertIn("changes this from 2028-01-01", saved)
        self.put(amends, article("9", start + " Par dérogation à l'alinéa 1er, les articles 3 à 5 entrent en vigueur le 1er août 2026."), numac=LATER, file="2026-07-01/03", start="1 janvier 2028", archives=0, listed=())
        self.assertEqual(len(self.run_law("text", self.act, "--article", "2")[0]["unmerged_changes"]), 1, "the exception covers the article that makes the change")
        self.site[search] = b"Justel </html>"
        self.assertEqual(len(self.run_law("text", self.act, "--article", "2")[0]["unmerged_changes"]), 1, "an act that is not found can have begun")
        self.assertEqual(self.run_law("text", self.act, "--article", "2", "--as-of", "20220101")[0]["unmerged_changes"], [], "it was not published then")

    def test_a_change_that_the_text_lacks_makes_the_comparison_incomplete(self) -> None:
        search = f"{be.PAGES}rech_res.pl?language=fr&ddd=2026-07-01&ddf=2026-07-01&pdd=2026-07-20&pdf=2026-07-20&fr=f&trier=promulgation"
        self.assertEqual(self.compare("2022-01-01")[0]["decision"], "same")
        self.put(*self.now, listed=(("01-07-2026", "20-07-2026", "2"), ("03-02-2020", "10-02-2020", "2")))
        self.site[search] = b"Justel </html>"  # nobody can tell when it begins
        record, _ = self.compare("2022-01-01")
        self.assertEqual((record["decision"], len(record["gaps"])), ("incomplete", 1))
        self.assertIn("an incomplete comparison cannot pass", self.check(f'Le texte dit "{NEW}" [Art. 2]({self.file(record)}#day1).', "2022-01-01"))
        self.site[search] = f'Justel <a href="article.pl?numac_search={LATER}&x" class="list-item--title">\n1 juillet 2026. - Loi sur les nuits au port</a></html>'.encode()
        for begins, last, decision in (("1 août 2026", "2022-01-01", "incomplete"), ("1 janvier 2028", "2022-01-01", "same"), ("1 janvier 2028", "2028-02-01", "incomplete")):
            self.put(article("4", "Dans l'article 2 de la loi sur les ports, un mot est remplacé."), numac=LATER, file="2026-07-01/03", start=begins, archives=0, listed=())
            self.assertEqual(self.compare("2022-01-01", last)[0]["decision"], decision, (begins, last))
        self.put(*self.now, listed=(("01-07-2026", "20-07-2026", "1"), ("03-02-2020", "10-02-2020", "2")))
        self.assertEqual(self.compare("2022-01-01")[0]["decision"], "same", "it changes another article")

    def test_older_words_that_lack_a_change_make_the_comparison_incomplete(self) -> None:
        """The words of 2022 are those of an older version, which was kept before the change of 2021 was worked in."""
        first, second = "L 2020-02-03/07, art. 5, 003; En vigueur : 01-01-2021", "L 2020-12-01/08, art. 9, 004; En vigueur : 01-01-2023"
        self.put(article("2", NEW, first, second), archives=3)
        self.archive(3, [("01-12-2020", "10-12-2020", [("2", "01-01-2023")]), ("03-02-2020", "10-02-2020", [("2", "01-01-2021")])], article("2", OLD))
        self.put(article("9", "La présente loi entre en vigueur le 1er janvier 2023."), numac="2020009008", file="2020-12-01/08", start="1 janvier 2023", archives=0, listed=(), by="cn_search=2020120108")
        self.assertEqual(self.compare("2022-01-01")[0]["decision"], "incomplete")
        self.put(article("2", f"{NEW} (NOTE : la modification apportée par L 2016-03-13/07, art. 7 n'a pas pu être effectuée)", NOTE))
        self.assertEqual(self.compare("2022-01-01")[0]["decision"], "incomplete", "the editors could not work it in")

    def test_annulled_words_images_and_changes_not_made(self) -> None:
        for words, told in (
            (f"{NEW} (NOTE : par son arrêt n° 9/2013 du 09-07-2013, la Cour constitutionnelle a annulé le mot \"nuit\")", "a court annulled"),
            ("(Image non reprise pour des raisons techniques, voir M.B. du 04-08-2026, p. 4178)", "printed as an image"),
            (f"{NEW} (NOTE : la modification apportée par L 2016-03-13/07, art. 7 n'a pas pu être effectuée)", "could not work in a change"),
        ):
            self.put(article("2", words, NOTE))
            record, saved = self.run_law("text", self.act, "--article", "2")
            self.assertIn(told, saved)
            self.assertNotIn("(NOTE", saved.partition("### ")[2])
            self.assertIn("marked", self.check(f'Le texte dit "{NEW}" [Art. 2]({self.file(record)}#day1).', "2026-12-25") if NEW in words else "marked")

    def test_future_law_is_not_the_law_of_the_day(self) -> None:
        self.put(f"{anchor('2')}{OLD}<BR>&nbsp;&nbsp;DROIT FUTUR<BR>&nbsp;&nbsp;<i>Art. 2. {NEW}</i><BR>&nbsp;&nbsp;----------<BR>(<font color=red>1</font>)&lt;L 2020-02-03/07, art. 5, 003; En vigueur : indéterminée &gt;<BR>", listed=())
        record, saved = self.run_law("text", self.act, "--article", "2")
        self.assertIn(f"> [Justel note, not law] future law, not in force: Art. 2. {NEW}", saved)
        self.assertEqual(record["gaps"], [])
        self.assertIn("blocked", self.check(f'Le texte dit "{NEW}" [Art. 2]({self.file(record)}#day1).', "2026-12-25"))
        self.put(article("2", OLD), f"<A NAME='Art.2_DROIT_FUTUR' HREF='#x'>Art. 2</A> <A HREF='#y'>DROIT FUTUR</A>. {NEW}<BR>", listed=())
        self.assertNotIn(NEW, self.run_law("text", self.act, "--article", "2")[1])

    def test_a_region_can_have_a_text_of_its_own(self) -> None:
        self.put(article("2", OLD), f"<A NAME='Art.2_REGION_WALLONNE' HREF='#x'>Art.</A> <A HREF='#y'> 2_REGION_WALLONNE</A>. {NEW}<BR>", listed=())
        self.assertTrue(any("regions have texts of their own" in g for g in self.compare("2022-01-01")[0]["gaps"]))
        record, saved = self.compare("2022-01-01", article="2 Région wallonne")
        self.assertIn(NEW, saved)
        self.assertNotIn(OLD, saved)
        self.assertEqual(self.stopped("2 Région flamande", "2022-01-01"), EXIT_NOT_FOUND)

    def test_the_law_that_enacted_a_code_holds_its_rules(self) -> None:
        code, law = "2022A09005", "2022009005"
        self.put(article("5.1", "Le port est public."), article("5.2", "Les contrats conclus avant ce jour par écrit sont publics."), numac=code, file="2022-04-28/27", start="1 janvier 2023", archives=0, listed=())
        self.put(article("2", RULE), numac=law, file="2022-04-28/25", start="1 janvier 2023", archives=0, listed=())
        record, saved = self.compare("2022-06-01", "2024-01-01", article="5.1", act=f"be/{code}")
        self.assertEqual([a["id"] for a in record["changing_acts"]], [f"be/{law}"], "an article of the code on contracts is no rule on its start")
        self.assertIn(RULE, saved)

    def test_an_article_that_a_law_only_quotes_is_not_its_rule(self) -> None:
        page = justel.Page(self.site[self.address(CHANGER, by="cn_search=2020020307")].decode("cp1252").replace("CHAPITRE 2", article("88/1", "Les contrats conclus avant ce jour restent valables.") + "CHAPITRE 2"), "", "", b"")
        self.assertEqual([u.name for u in be._rules_of(page)], ["2", "3"])

    # -- numbers, words, search

    def test_numbers_and_addresses(self) -> None:
        for said in (f"be/{HARBOUR}", f"https://www.ejustice.just.fgov.be/eli/loi/2010/04/01/{HARBOUR}/justel", f"https://www.ejustice.just.fgov.be/cgi_loi/article.pl?language=fr&lg_txt=f&numac_search={HARBOUR}&cn_search=2010040105"):
            self.assertEqual((recognise(said).source, recognise(said).id), ("be", f"be/{HARBOUR}"))
        self.assertEqual(recognise("be/2010-04-01/05").id, "be/2010-04-01/05")
        self.assertEqual(recognise("be/2010a09001").id, "be/2010A09001")
        self.site[self.address(by="cn_search=2010040105")] = self.site[self.address()]
        self.assertEqual(self.run_law("text", "be/2010-04-01/05", "--article", "1")[0]["id"], self.act)

    def test_how_people_write_an_article(self) -> None:
        for said, meant in (("art. VI.47, § 2", ("VI.47", "")), ("vi.47", ("VI.47", "")), ("1385 bis", ("1385bis", "")), ("article 1er", ("1", "")), ("5.1", ("5.1", "")), ("annexe 1", ("N1", "")), ("I.4/1", ("I.4/1", "")), ("1716 Région wallonne", ("1716", "Région wallonne"))):
            self.assertEqual(be._article(said), meant)

    def test_marks_and_brackets_of_the_editors_are_not_words(self) -> None:
        unit = justel._unit("Art.7", f"{anchor('7')}Prix<BR>Le prix {changed('...', 1, 'x')} est de {changed('dix', 2, 'x')} euros [ou plus] &LT;L 14-07-1976, art. 3&GT;.<BR>")
        self.assertEqual((unit.title, unit.lines), ("Prix", ("Le prix [...] est de dix euros ou plus .",)))
        self.assertEqual([(n.made, n.starts) for n in unit.notes], [("19760714", "")])

    def test_letters_that_an_archived_page_shows_as_two(self) -> None:
        self.assertEqual(justel._unit("Art.7", f"{anchor('7')}Le dÃ©lai court dÃ¨s lors.").lines, ("Le délai court dès lors.",))

    def test_search(self) -> None:
        def row(numac: str, title: str) -> str:
            return f'<a href="article.pl?language=fr&numac_search={numac}&page=1" class="list-item--title">\n{title}\n</a>'

        address = f"{be.PAGES}rech_res.pl?language=fr&text1=ports&chercher=c&fr=f&trier=promulgation"
        last = f"{be.PAGES}list.pl?language=fr&sum_date=&page=3&trier=promulgation&fr=f&text1=ports&chercher=c"
        self.site[address] = ("Justel " + row(CHANGER, "3 février 2020. - Loi modifiant la loi sur les ports") + '<a href="list.pl?page=3&x" class="pagination-button pagination-last"></a></html>').encode()
        self.site[last] = ("Justel " + row(HARBOUR, "1 avril 2010. - Loi sur les ports") + "</html>").encode()
        self.assertEqual([r["id"] for r in self.search("ports")], [f"be/{HARBOUR}", f"be/{CHANGER}"])
        for lang in be.LANGUAGES:
            self.site[f"{be.PAGES}rech_res.pl?language={lang}&text1=lune&chercher=c&{lang}={lang[0]}&trier=promulgation"] = b"Justel Aucun texte ne correspond / Geen tekst</html>"
        with self.assertRaises(SystemExit) as stop:
            self.search("lune")
        self.assertEqual(stop.exception.code, EXIT_NOT_FOUND)
        self.site[address] = b"Justel maintenance</html>"
        with self.assertRaises(SystemExit) as stop:
            self.search("ports")
        self.assertEqual(stop.exception.code, EXIT_UPSTREAM)

    def test_the_heading_is_known_to_the_checker(self) -> None:
        _, saved = self.run_law("text", self.act, "--article", "2")
        self.assertFalse([p.heading for p in passages.read(saved) if p.unknown_marks])


if __name__ == "__main__":
    unittest.main()
