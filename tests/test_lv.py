"""Latvian law from Likumi.lv, on small invented acts in the form of its pages: which version counts on a day, and what stops a wrong answer."""
from __future__ import annotations

import json
import re
from unittest import mock

from fazan import _law, kit, lv
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE
from fazan.act import recognise
from tests.country import CountryCase

OLD = "(1) Ostas kapteinis par katru nakti iekasē piestātnes maksu līdz četrdesmit eiro."
NEW = "(1) Ostas kapteinis par katru nakti iekasē piestātnes maksu līdz sešdesmit eiro."
RULE = "2. Ja kuģis pietauvots līdz 2020. gada 31. maijam, piemērojama šā likuma 4. panta redakcija, kas bija spēkā līdz 2020. gada 31. maijam."
ACT, CHANGER = "500", "900"
V1, V2, V3 = "20010501", "20200601", "20230101"


def dotted(day: str) -> str:
    return f"{day[6:]}.{day[4:6]}.{day[:4]}"


def link(act: str, day: str) -> str:
    return f"<a  href='/ta/id/{act}-grozijumi-ostu-likuma' target='_blank'>{dotted(day)}</a>."


def note(words: str) -> str:
    return f"<p class='labojumu_pamats'>({words})</p>"


def item(number: str, words: str, *, kind: str = "p", notes: str = "", data: str = "", inside: str = "") -> str:
    """An article (words begin with its title in <B>) or a point, with the furniture the site puts into it."""
    head, *rest = words.split("|")
    return (
        f"<div class='TV213' izd-pam='{number}p' data-num=\"{data or number}\" data-pfx='{kind}'><a name='{kind}{number}'></a><p class='TV213 TVP' id='p{number}'>{head}</p>"
        + "".join(f'<p class="TV213">{r}</p>' for r in rest)
        + f"{inside}<div class='panta-doc-npk' style='display:none;'>78</div><div class='info-icon-wrapper'><div class='court'></div></div>{notes}</div>"
    )


def article(number: str, title: str, words: str, **more: str) -> str:
    base, _, up = number.partition("_")
    return item(number, f"<B>{base}.{f'<SUP>{up}</SUP>' if up else ''}&nbsp;pants. {title}</B>|{words}" if words else f"<B>{base}. pants. {title}</B>", **more)


def chapter(anchor: str, title: str, notes: str = "") -> str:
    return f"<div class='TV212'   data-pfx=''><a name='{anchor}' class='satura_raditajs'></a>{title}{notes}</div>"


TRANSITION = "<div class='TV214'   data-pfx=''><a name=1 class='satura_raditajs'></a>Pārejas noteikumi</div>"
START = "<div class='TV215'   data-pfx=''>Likums stājas spēkā 2001.gada 1.maijā.</div>"


def page(act: str, body: str, shown: str, versions: tuple[tuple[str, str], ...] = (), *, title: str = "Ostu likums", kind: str = "likums", start: str = V1, over: str = "", amended: bool = True, ended_by: str = "", issuer: str = "Saeima", number: str = "") -> bytes:
    rows = [{"value": dotted(b), "iso_value": "", "content": f"<font class='s-1'>{dotted(b)}.-{dotted(e) + '.' if e else '...'}</font> <font class='s-2'>Vēsturiskā</font>"} for b, e in versions]
    told = json.dumps({"data": rows}).replace("<", "&lt;").replace(">", "&gt;") if rows else ""
    facts = {"Nosaukums": title, "Izdevējs": issuer, "Veids": kind, "Numurs": number, "Pieņemts": "01.03.2001.", "Stājas spēkā": f"{dotted(start)}." if start else "", "Zaudē spēku": f"{dotted(over)}." if over else ""}
    over_note = f"<div class='notify-msg'><div>Tiesību akts ir zaudējis spēku. Skatīt <a href='/ta/id/{ended_by}-jauns'>likumu</a></div></div>" if ended_by else ""
    return (
        f"<html><body><div class='pase-container'>{''.join(f'<span><font class=fclg2>{k}: </font>{v}</span>' for k, v in facts.items() if v)}</div>"
        f"<div class=\"doc-body\">{over_note}{body}</div>" + ("<li class='item' saist-id='468'>Grozījumi</li>" if amended else "")
        + f"<div id=\"doc_id\">{act}</div><div id=\"ver_date\">{told}</div><div id=\"version_date\" data-version_date=\"{dotted(shown) if shown else ''}\"></div></body>\n</html>"
    ).encode()


def changes(*rows: tuple[str, str, str, bool], issuer: str = "Saeima", over: str = "") -> bytes:
    """(act, made, begins, held in the version shown)"""
    fact = lambda k, v: f"<font class='fcw2'>{k}: </font><font class='fcw3'>{v}</font><br/>"  # noqa: E731
    return ("<div class='wrapper-3'><ul>" + "".join(
        f"<li class='vlist {'ver_class' if held else ''}'><div class='container'>{fact('Izdevējs', issuer)}{fact('Pieņemts', dotted(made) + '.')}{fact('Stājas spēkā', dotted(begins) + '.')}{fact('Zaudē spēku', over) if over else ''}</div>"
        f"<div class='text-container'><a href='/ta/id/{act}-grozijumi'>Grozījumi Ostu likumā</a></div></li>" for act, made, begins, held in rows
    ) + "</ul></div>").encode()


def hits(*rows: tuple[str, str, str, str], total: int = 0) -> bytes:
    """(act, title, kind, state)"""
    fact = lambda k, v: f"<font class='fcw2'>{k}: </font><font class='fcw3'>{v}</font>"  # noqa: E731
    return (f"<div class='found'>Atrasti {total or len(rows)} rezultāti</div><ul>" + "".join(
        f"<li>{fact('Statuss', state)}{fact('Izdevējs', 'Satversmes tiesa' if kind == 'spriedums' else 'Saeima')}{fact('Veids', kind)}<a href='https://likumi.lv/ta/id/{act}-x?&search=on' class='t1 title-text'>{title}</a></li>"
        for act, title, kind, state in rows
    ) + "</ul>").encode()


class Lv(CountryCase):
    module = lv
    act = f"lv/{ACT}"
    article = "4"

    versions = ((V1, "20200531"), (V2, "20221231"), (V3, ""))

    def setUp(self) -> None:
        super().setUp()
        self.first = article("1", "Mērķis", "Šis likums nosaka ostu kārtību.")
        changed = note(f"Ar grozījumiem, kas izdarīti ar {link(CHANGER, '20200401')} likumu, kas stājas spēkā <a>01.06.2020.</a> Sk. pārejas noteikumu 2. punktu")
        self.changed = changed
        rule = item("n1", "1. Ministru kabinets izdod noteikumus.", kind="pn") + item("n2", RULE, kind="pn", notes=note(f"{link(CHANGER, '20200401')} likuma redakcijā, kas stājas spēkā 01.06.2020."))
        added = article("4_1", "Bojas", "Boju izvieto kapteinis.", notes=note(f"{link(CHANGER, '20200401')} likuma redakcijā, kas stājas spēkā 01.06.2020."))
        self.new = self.first + article("4", "Piestātnes maksa", NEW, notes=changed) + added
        self.put(V1, self.first + article("4", "Piestātnes maksa", OLD) + TRANSITION + START)
        self.put(V2, self.new + TRANSITION + rule + START)
        self.put(V3, self.new + TRANSITION + rule + START, now=True)
        for begins in (V1, V2, V3):
            self.lists(begins, (CHANGER, "20200401", V2, begins != V1))
        self.site[f"{lv.SITE}/ta/id/{CHANGER}"] = page(CHANGER, "<div class='neko-body'><P>Izdarīt Ostu likumā šādus grozījumus:</P><P>1. Izteikt 4. pantu šādā redakcijā:</P><P>\"4. pants. Noteikumi stājas spēkā vakar.\"</P><P>Likums stājas spēkā 2020.&nbsp;gada 1.&nbsp;jūnijā.</P></div>", V2, title="Grozījumi Ostu likumā", start=V2, amended=False)

    def put(self, begins: str, body: str, *, now: bool = False, act: str = ACT, **more: object) -> None:
        made = page(act, body, begins, more.pop("versions", self.versions), **more)
        self.site[lv._address(act, begins)] = made
        if now:
            self.site[lv._address(act)] = made

    def lists(self, begins: str, *rows: tuple[str, str, str, bool], act: str = ACT, **more: str) -> None:
        self.site[f"{lv.SITE}/ajax/saistitie.php?do=show&doc_id={act}&type=468&version_date={dotted(begins)}&pants=0"] = changes(*rows, **more)

    def stops(self, code: int, *args: str) -> None:
        with self.assertRaises(SystemExit) as stopped:
            self.run_law(*args)
        self.assertEqual(stopped.exception.code, code)

    # -- two dates

    def test_two_wordings_and_the_rule_that_chooses_between_them(self) -> None:
        record, text = self.compare("2010-01-01", "2021-01-01")
        self.assertEqual((record["decision"], record["gaps"], record["article"]), ("choose", [], "4. pants"))
        for words in (OLD, NEW, RULE, "Likums stājas spēkā 2020. gada 1. jūnijā."):
            self.assertIn(words, text)
        self.assertNotIn("vakar", text)  # the words an amending act writes into the law are not its own start
        file = self.file(record)
        rule = f'"{RULE}" [rule]({file}#rule).'
        self.assertEqual(self.check(f'It said "{OLD}" [4. pants]({file}#day1). {rule}', "2010-01-01", "2021-01-01"), "passed ")
        self.assertIn("the quoted wording is the one of", self.check(f'It said "{OLD}" [4. pants]({file}#day2). {rule}', "2010-01-01", "2021-01-01"))
        self.assertIn("not found word for word", self.check(f'It said "{OLD.replace("četrdesmit", "piecdesmit")}" [4. pants]({file}#day1). {rule}', "2010-01-01", "2021-01-01"))

    def test_the_same_words_in_two_versions(self) -> None:
        record, _ = self.compare("2024-01-01", article="1")
        self.assertEqual(record["decision"], "same")

    def test_text_for_a_day_can_be_quoted_for_that_day_only(self) -> None:
        record, text = self.run_law("text", self.act, "--article", "4", "--as-of", "20100101")
        self.assertEqual((record["act_status"], record["unmerged_changes"], record["official"], record["version_or_as_of"]), ("in_force", [], True, "20100101"))
        self.assertIn("text of the act since 20010501", text)
        self.assertEqual(record["citation_url"], "https://likumi.lv/ta/id/500/redakcijas-datums/2001/05/01#p4")
        compared = self.compare("2010-01-01")[0]
        rule = f'"{RULE}" [rule]({self.file(compared)}#rule).'
        self.assertEqual(self.check(f'"{OLD}" [4. pants]({self.file(record)}#day1). {rule}', "2010-01-01"), "passed ")
        self.assertIn("not for 20210101", self.check(f'"{OLD}" [4. pants]({self.file(record)}#day1)', "2021-01-01"))

    # -- the versions: the site shows the nearest one for a day it has none for

    def test_a_day_before_the_act(self) -> None:
        record, text = self.compare("2000-01-01", "2010-01-01")
        self.assertEqual(record["act_status"]["day1"], "not_yet_in_force")
        self.assertIn("NOT YET IN FORCE on this date: the act starts on 20010501", text)
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--as-of", "20000101")

    def test_an_act_older_than_its_first_text(self) -> None:
        self.put(V3, self.new, now=True, start="19900101")
        record, text = self.compare("1995-01-01", "2021-01-01")
        self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
        self.assertIn("the first text on Likumi.lv starts on 2001-05-01", text)
        self.stops(EXIT_UPSTREAM, "text", self.act, "--as-of", "19950101")

    def test_days_without_a_version_or_with_two(self) -> None:
        for versions, told in ((((V1, "20200531"), (V3, "")), "lists no version"), (((V1, "20210531"), (V2, "20221231"), (V3, "")), "lists 2 versions")):
            self.put(V3, self.new, now=True, versions=versions)
            record, text = self.compare("2020-12-01" if len(versions) == 3 else "2021-01-01")
            self.assertEqual(record["decision"], "incomplete")
            self.assertIn(told, text)

    def test_a_page_that_shows_another_version_is_not_taken(self) -> None:
        self.site[lv._address(ACT, V1)] = self.site[lv._address(ACT, V2)]
        self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "4", "--as-of", "20100101")

    def test_a_repealed_act(self) -> None:
        self.put(V3, self.new, now=True, versions=(*self.versions[:2], (V3, "20231231")), over="20240101", ended_by="901")
        self.site[lv._address("901")] = page("901", TRANSITION + item("n1", "1. Ar šā likuma spēkā stāšanos spēku zaudē Ostu likums. Agrāk pietauvotiem kuģiem piemērojams Ostu likums.", kind="pn") + item("n2", "2. Ministru kabinets izdod noteikumus.", kind="pn"), "20240101", title="Jaunais ostu likums", start="20240101", amended=False)
        record, text = self.compare("2023-06-01", "2024-06-01")
        self.assertEqual(record["act_status"], {"day1": "in_force", "day2": "not_in_force", "today": "not_in_force"})
        self.assertIn("the act ended on 20240101", text)
        self.assertIn("Agrāk pietauvotiem kuģiem piemērojams Ostu likums.", text)
        self.assertNotIn("2. Ministru kabinets izdod", text)
        self.assertIn("the quoted wording is the one of", self.check(f'"{NEW}" [4. pants]({self.file(record)}#day2)', "2023-06-01", "2024-06-01"))

    def test_an_act_that_starts_in_the_future(self) -> None:
        self.put("20270101", self.first, now=True, act="501", versions=(("20270101", ""),), start="20270101", amended=False)
        record, text = self.compare("2027-02-01", act="lv/501", article="1")
        self.assertEqual(record["act_status"], {"day1": "in_force", "today": "not_yet_in_force"})
        self.assertTrue(any("starts in the future" in g for g in record["gaps"]))

    # -- provisions

    def test_a_provision_inserted_later(self) -> None:
        record, text = self.compare("2010-01-01", "2021-01-01", article="4^1")
        self.assertEqual((record["act_status"]["day1"], record["article"]), ("not_yet_in_force", "4.¹ pants"))
        self.assertIn("### p4_1 — 4.¹ pants [NOT YET IN FORCE", text)
        self.assertIn("### p4_1 — 4.¹ pants: Bojas [in force since 20200601]", text)

    def test_a_repealed_provision_keeps_its_title_and_has_no_words(self) -> None:
        gone = article("4", "Piestātnes maksa", "", notes=note(f"Izslēgts ar {link(CHANGER, '20200401')} likumu, kas stājas spēkā 01.06.2020."))
        self.put(V3, self.first + gone, now=True)
        self.put(V2, self.first + gone)
        record, text = self.compare("2010-01-01", "2021-01-01")
        self.assertEqual(record["act_status"]["day2"], "not_in_force")
        self.assertIn("[NOT IN FORCE on this date: repealed from 20200601]", text)

    def test_a_provision_that_does_not_exist(self) -> None:
        self.stops(EXIT_NOT_FOUND, "text", self.act, "--article", "77")
        self.stops(EXIT_USAGE, "text", self.act, "--article", "kaut kas")

    def test_words_printed_before_they_start(self) -> None:
        late = article("5", "Bāka", "Bāka deg.", notes=note("Pants stājas spēkā 01.03.2023. Sk. pārejas noteikumu 1. punktu"))
        self.put(V3, self.new + late, now=True)
        record, text = self.compare("2023-02-01", "2023-04-01", article="5")
        self.assertEqual((record["act_status"]["day1"], record["act_status"]["day2"], record["decision"]), ("not_yet_in_force", "in_force", "choose"))
        self.assertIn("NOT YET IN FORCE on this date: it starts 20230301", text)
        self.assertIn("in force since 20230301", text)

    def test_a_whole_chapter_that_starts_later(self) -> None:
        body = chapter("n2", "II nodaļa", note(f"Nodaļa {link(CHANGER, '20200401')} likuma redakcijā, kas stājas spēkā 01.06.2020. Nodaļa stājas spēkā 01.03.2023.")) + chapter("n2-1", "1. sadaļa") + article("5", "Bāka", "Bāka deg.") + chapter("n3", "III nodaļa") + article("6", "Mols", "Mols stāv.")
        self.put(V3, self.new + body, now=True)
        self.assertEqual(self.run_law("text", self.act, "--article", "5", "--as-of", "20230201")[0]["act_status"], "not_yet_in_force")
        self.assertEqual(self.run_law("text", self.act, "--article", "6", "--as-of", "20230201")[0]["act_status"], "in_force")

    def test_a_part_that_starts_later_blocks_unless_it_is_left_out(self) -> None:
        for more, blocked in (("", True), (" un iekļauta likuma redakcijā uz 01.03.2023.", False)):
            told = note(f"Ar grozījumiem, kas izdarīti ar {link(CHANGER, '20200401')} likumu, kas stājas spēkā 01.06.2020. Pirmās daļas jaunā redakcija stājas spēkā 01.03.2023.{more}")
            self.put(V3, self.first + article("4", "Piestātnes maksa", NEW, notes=told), now=True)
            record, text = self.run_law("text", self.act, "--article", "4", "--as-of", "20230201")
            self.assertEqual("CHECK: a part begins on 20230301" in text, blocked)
            self.assertEqual("the wording is marked" in self.check(f'"{NEW}" [4. pants]({self.file(record)}#day1)', "2023-02-01"), blocked)
            self.assertFalse(any("kas izdarīti" in gap for gap in record["gaps"]), "only the part is named, not the note before it")

    def test_a_judgment_that_annuls_a_part_from_a_day_on(self) -> None:
        told = note("Pirmā daļa, ciktāl tā attiecas uz jahtām, atzīta par spēkā neesošu no 01.03.2023. ar Satversmes tiesas 12.11.2022. spriedumu")
        self.put(V3, self.first + article("4", "Piestātnes maksa", NEW, notes=told), now=True)
        for day, limited in (("20230201", False), ("20230401", True)):
            _, text = self.run_law("text", self.act, "--article", "4", "--as-of", day)
            self.assertEqual("CHECK: the Constitutional Court" in text, limited)

    def test_a_judgment_among_the_changes_is_named(self) -> None:
        self.lists(V2, (CHANGER, "20200401", V2, True), issuer="Satversmes tiesa")
        record, _ = self.compare("2010-01-01", "2021-01-01")
        self.assertTrue(any("judgment of the Constitutional Court of 2020-04-01" in g for g in record["gaps"]))

    def test_words_of_the_editors_are_no_law(self) -> None:
        self.put(V3, self.first + article("4", "Piestātnes maksa", f'{NEW}|(2) <SPAN CLASS="fontsize2">(izslēgta ar {link(CHANGER, "20200401")} likumu)</SPAN>;|(3) Maksu (euro) nosaka reizi gadā. (Otrais teikums izslēgts ar 01.04.2020. likumu)'), now=True)
        record, text = self.run_law("text", self.act, "--article", "4")
        self.assertIn("\n(3) Maksu (euro) nosaka reizi gadā.\n", text)
        self.assertIn(f"{lv.NOTE}(2) (izslēgta ar 01.04.2020. likumu);", text)
        self.assertIn("blocked", self.check(f'"izslēgta ar 01.04.2020. likumu" [4. pants]({self.file(record)}#today)', "2023-02-01"))
        self.assertNotIn("not found word for word", self.check(f'"nosaka reizi gadā" [4. pants]({self.file(record)}#today)', "2023-02-01"))

    def test_articles_that_the_site_puts_into_another(self) -> None:
        inner = article("5_1", "Mols", "Mols stāv.").replace("div", "DIV").replace("class", "CLASS").replace("data-", "DATA-")
        self.put(V3, self.new + article("5", "Bāka", "Bāka deg.", inside=inner), now=True)
        _, text = self.run_law("text", self.act, "--article", "5")
        self.assertNotIn("Mols", text)
        self.assertNotIn("78", text)
        self.assertIn("Mols stāv.", self.run_law("text", self.act, "--article", "5.1")[1])

    def test_an_act_without_a_link_in_the_note_is_found_by_its_day(self) -> None:
        told = note("Ar grozījumiem, kas izdarīti ar 01.04.2020. likumu, kas stājas spēkā 01.06.2020.")
        for begins in (V2, V3):
            self.put(begins, self.first + article("4", "Piestātnes maksa", NEW, notes=told), now=begins == V3)
        record, text = self.compare("2010-01-01", "2021-01-01")
        self.assertIn(f"lv/{CHANGER}", [a["id"] for a in record["changing_acts"]])

    # -- regulations, annexes, other forms

    def regulation(self, *points: str) -> None:
        self.put(V1, "".join(points), now=True, act="502", versions=(), kind="noteikumi", number="279", issuer="Ministru kabinets", amended=False)

    def test_points_and_raised_numbers(self) -> None:
        self.regulation(item("2", "2. Atļauts:|2.1. peldēt;"), item("2", "2.<SUP>1</SUP> Aizliegts lēkt."), item("3", "3. Atļauts:|3.1. zvejot;"))
        self.assertIn("Aizliegts lēkt.", self.run_law("text", "lv/502", "--article", "2^1")[1])  # the site marks it as 2
        record, text = self.run_law("text", "lv/502", "--article", "3.1")
        self.assertEqual(record["article"], "3. punkts")
        self.stops(EXIT_USAGE, "text", "lv/502", "--article", "2.1")
        self.assertIn('Nr. 279 "Ostu likums"', text)

    def test_a_number_struck_out_and_used_again(self) -> None:
        self.regulation(item("2", "2. Aizliegts lēkt."), item("2", '2. <SPAN CLASS="fontsize2">(Svītrots ar MK 24.03.2026. noteikumiem Nr. 171)</SPAN>'))
        record, text = self.run_law("text", "lv/502", "--article", "2")
        self.assertEqual(record["act_status"], "in_force")
        self.assertIn("Aizliegts lēkt.", text)
        self.assertIn("used again", record["gaps"][0])

    def test_an_annex_with_a_table_and_a_picture(self) -> None:
        self.regulation(item("1", "1. Zīmes ir pielikumā."), "<div class='TV218 P218'><a name='piel1'></a>1. pielikums</div><div class='TV444 P218'><TABLE><TR><TD>Boja</TD><TD>5&nbsp;eiro</TD><TD><IMG SRC='/wwwraksti/1.PNG'></TD></TR></TABLE></div>")
        record, text = self.run_law("text", "lv/502", "--article", "1. pielikums")
        self.assertIn(f"Boja | 5 eiro | {lv.IMAGE}", text)
        self.assertIn("pictures or attached files that were not read", record["gaps"][0])

    def test_an_act_printed_as_published_has_no_articles(self) -> None:
        self.assertIn("Izteikt 4. pantu", self.run_law("text", f"lv/{CHANGER}")[1])
        self.stops(EXIT_USAGE, "text", f"lv/{CHANGER}", "--article", "1")
        self.stops(EXIT_USAGE, "text", "lv/225418", "--article", "1652")

    # -- what the text does not hold, and what the site does not answer

    def test_a_change_not_worked_in(self) -> None:
        self.lists(V3, (CHANGER, "20200401", V2, True), ("902", "20240301", "20240401", False))
        self.site[lv._address("902")] = page("902", "<div class='neko-body'><P>1. Izslēgt 4.&nbsp;pantu.</P></div>", "20240401", title="Grozījumi", start="20240401", amended=False)
        record, _ = self.run_law("text", self.act, "--article", "4")
        self.assertIn("lv/902", record["unmerged_changes"][0])
        self.assertIn("does not hold the changes", self.check(f'"{NEW}" [4. pants]({self.file(record)}#today)', "2023-02-01"))
        self.assertEqual(self.run_law("text", self.act, "--article", "4", "--as-of", "20240301")[0]["unmerged_changes"], [])
        self.assertEqual(self.run_law("text", self.act, "--article", "1")[0]["unmerged_changes"], [], "that act does not name article 1")
        self.assertEqual(len(self.run_law("text", self.act)[0]["unmerged_changes"]), 1)
        self.assertEqual(self.compare("2023-06-01")[0]["decision"], "incomplete")

    def test_a_change_that_ended_again_is_not_missing(self) -> None:
        self.lists(V3, ("902", "20230201", "20230301", False), over="01.05.2023.")
        self.assertEqual(self.run_law("text", self.act, "--as-of", "20230601")[0]["unmerged_changes"], [])
        self.assertEqual(len(self.run_law("text", self.act, "--as-of", "20230401")[0]["unmerged_changes"]), 1)

    def test_a_site_that_fails_is_never_not_found(self) -> None:
        address = lv._address(ACT)
        good = self.site[address]
        for bad in (b"", good[: len(good) // 2], good.replace(b'<div id="doc_id">500', b'<div id="doc_id">501'), b"<html><body>Request Rejected</body></html>"):
            self.site[address] = bad
            self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "4")
        del self.site[address]
        self.stops(EXIT_UPSTREAM, "text", self.act)  # 404 without the words the site uses for it
        self.site[address] = good
        self.site = {k: v for k, v in self.site.items() if "saistitie" not in k}
        self.stops(EXIT_UPSTREAM, "text", self.act, "--article", "4")

    def test_a_number_the_site_does_not_know(self) -> None:
        with mock.patch.object(lv, "cached_get", lambda url, **how: (404, "<html>Šajā adresē lapa nav atrodama!</html>".encode(), {}, url)):
            self.stops(EXIT_NOT_FOUND, "text", "lv/99999999")

    # -- search, numbers, dates

    def search_at(self, title: str, *, inflected: int = 0, more: int = 0) -> str:
        asked = {"loc1": inflected, "fraze1": 0, "vf_title": title, "st_groz": 1, "na_status1": 1, "na_status2": 1, "na_status3": 1, "vf_radit_nos": 1, "vf_sort_type": 0}
        return f"{lv.SITE}/ajax/search_center.php?data={lv.quote(json.dumps(asked, ensure_ascii=False, separators=(',', ':')), safe='')}" + (f"&more={more}" if more else "")

    def test_search(self) -> None:
        nothing = "<div>Nav atrasts neviens tiesību akts.</div>".encode()
        self.site[self.search_at("ostu likums")] = hits(("7", "Par <b>Ostu</b> likumu", "rīkojums", "spēkā esošs"), ("8", "Par Ostu likuma atbilstību", "spriedums", "spēkā esošs"), ("6", "Ostu likums", "likums", "zaudējis spēku"), total=4)
        self.site[self.search_at("ostu likums", more=20)] = hits(("500", "<b>Ostu</b> <b>likums</b>", "likums", "spēkā esošs"), total=4)
        rows = self.search("ostu likums")
        self.assertEqual([r["id"] for r in rows], ["lv/500", "lv/7", "lv/6"])
        self.assertEqual((rows[0]["title"], rows[0]["citation_url"], rows[2]["vigencia_agotada"]), ("Ostu likums", "https://likumi.lv/ta/id/500", "S"))
        self.site[self.search_at("ostu likumā")] = nothing
        self.site[self.search_at("ostu likumā", inflected=1)] = hits(("500", "Ostu likums", "likums", "spēkā esošs"))
        self.assertEqual(self.search("ostu likumā")[0]["id"], "lv/500")
        self.site[self.search_at("nekas")] = self.site[self.search_at("nekas", inflected=1)] = nothing
        for words, code in (("nekas", EXIT_NOT_FOUND), ("cits", EXIT_UPSTREAM)):
            with self.assertRaises(SystemExit) as stopped:
                self.search(words)
            self.assertEqual(stopped.exception.code, code)

    def test_numbers_and_addresses(self) -> None:
        for said in ("lv/26019", "https://likumi.lv/ta/id/26019", "https://likumi.lv/ta/id/26019-darba-likums/redakcijas-datums/2022/08/01", "https://m.likumi.lv/doc.php?id=26019", "https://likumi.lv/ta/id/26019-darba-likums?&search=on"):
            self.assertEqual(recognise(said).id, "lv/26019", said)
        self.assertEqual(recognise("https://likumi.lv/ta/id/26019-darba-likums#p14_1").provision, "#p14_1")
        self.assertIsNone(recognise("https://likumi.lv/ta/en/en/id/26019-labour-law"), "a translation is not the law")
        self.assertIn("Bojas", self.run_law("text", "https://likumi.lv/ta/id/500-ostu-likums#p4_1")[1])

    def test_how_people_write_a_provision(self) -> None:
        for said, wanted in (
            ("155", ("p", "155", "")), ("155. pants", ("p", "155", "")), ("14^1", ("p", "14¹", "")), ("14.¹ panta 2. daļa", ("p", "14¹", "")), ("p14_1", ("p", "14¹", "")), ("149.15", ("p", "149", "15")),
            ("pn 25", ("pn", "25", "")), ("pn25", ("pn", "25", "")), ("Pārejas noteikumu 25. punkts", ("pn", "25", "")), ("1. pielikums", ("piel", "1", "")), ("pielikums 2", ("piel", "2", "")), ("pielikums", ("piel", "", "")),
        ):
            self.assertEqual(lv.place(said), wanted, said)

    def test_a_list_of_provisions_names_each_of_them(self) -> None:
        text = "Grozījumi šā likuma 40. un 53. pantā, 60.–62. pants un 6.¹ panta otrā daļa, kā arī 2. pielikums"
        self.assertEqual([n for n in ("4", "40", "53", "61", "6", "6¹", "2") if lv.names(text, "p", n)], ["40", "53", "61", "6¹"])
        self.assertTrue(lv.names(text, "piel", "2"))

    def test_dates_in_latvian(self) -> None:
        self.assertEqual(_law.dates_in("līdz 2022. gada 31. jūlijam un no 2024.gada 1.janvāra"), ["20220731", "20240101"])
        record, text = self.compare("2010-01-01", "2021-01-01")
        shown = kit.describe(self.dir, {**record, "path": self.file(record)}, set())
        self.assertIn(f'"{RULE}"', shown, "a rule is not cut after 2020. gada or 4. panta")
        self.assertFalse(re.search(r"\[in force since 2020\d{4}", shown))
