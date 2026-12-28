"""Turkish law from the Mevzuat Bilgi Sistemi, on a small invented act in the form of its pages."""
from __future__ import annotations

import json
import unittest

from fazan import tr
from fazan._http import EXIT_NOT_FOUND, EXIT_UPSTREAM, EXIT_USAGE, RETRIEVED_AT
from fazan.act import recognise
from fazan.applicable import gap_id
from tests.country import CountryCase

ACT = "tr/1.5.9901"
FRAME = f"{tr.SITE}anasayfa/MevzuatFihristDetayIframe?MevzuatTur=1&MevzuatNo=9901&MevzuatTertip=5"
ERROR = f"{tr.SITE}Anasayfa/ErrorPage?code=404"
P = '<p class=MsoNormal><span style="x">{}</span></p>'.format
BIKES = "Kiraya veren, bisikletin günlük bedelini sözleşmeden önce yazılı olarak bildirir."
ANCHOR = '<a href="#_ftn{0}" name="_ftnref{0}">[{0}]</a>'.format


def foot(number: int, words: str) -> str:
    return f'<div id=ftn{number}><p><a href="#_ftnref{number}" name="_ftn{number}">[{number}]</a> {words}</p></div>'


def table(*rows: tuple[str, ...], first: tuple[str, ...] = ("Değiştiren Kanunun/KHK’nin veya İptal Eden Anayasa Mahkemesi Kararının Numarası", "9901 Sayılı Kanunun Değişen veya İptal Edilen Maddeleri", "Yürürlüğe Giriş Tarihi")) -> str:
    body = "".join("<tr>" + "".join(f"<td><p>{c}</p></td>" for c in row) + "</tr>" for row in (first, *rows))
    return P("9901 SAYILI KANUNA EK VE DEĞİŞİKLİK GETİREN MEVZUATIN") + P("YÜRÜRLÜĞE GİRİŞ TARİHLERİNİ GÖSTERİR TABLO") + f"<table>{body}</table>"


HEAD = P("BİSİKLET KİRALAMA KANUNU") + P("Kanun Numarası : 9901") + P("Kabul Tarihi : 2/5/2006") + P("Yayımlandığı Resmî Gazete : Tarih: 10/5/2006 Sayı: 29999") + P("BİRİNCİ BÖLÜM") + P("Genel Hükümler")
BODY = "".join(map(P, (
    "Amaç", "Madde 1 - Bu Kanun bisiklet kiralamayı düzenler.",
    "Bedel", f"Madde 2 – (Değişik: 4/6/2015-9950/1 md.) {BIKES}", f"(Ek fıkra: 1/7/2020-9960/3 md.) Bedel{ANCHOR(1)} Türk lirası olarak gösterilir.",
    "Kask", f"Madde 3 – Kiraya veren kask verir.{ANCHOR(2)}",
    "Madde 4 – (Mülga: 4/6/2015-9950/2 md.)",
    "Işık", f"Madde 5 – Bisiklette ışık ve zil bulunur.{ANCHOR(3)}",
    "Kilit", "MADDE 6 Kiraya veren kilit verir.",
    "Fren", "Madde 7/a- Fren her yıl denetlenir.",
    "Zil", "Madde 8 – Zil çalar.",
    "Geçici Madde 1 – (Ek: 1/7/2020-9960/4 md.) 2 nci maddenin ikinci fıkrası, 15/7/2020 tarihinden önce yapılan sözleşmelere uygulanmaz.",
    "Yürürlük", "Madde 9 - Bu Kanun yayımı tarihinde yürürlüğe girer.",
    "Yürütme", "Madde 10 - Bu Kanun hükümlerini Bakanlar Kurulu yürütür.",
    "(I) SAYILI CETVEL", "Bisiklet türleri",
)))
ROWS = (("9950", "2, 4", "1/1/2016"), ("9960", "2, Geçici Madde 1", "15/7/2020"), ("9970", "8", "1/3/2024"))
FEET = foot(1, "1/7/2020 tarihli ve 9960 sayılı Kanunun 3 üncü maddesiyle bu fıkrada yer alan “7/8/2025 tarihli ve 9999 sayılı Kanun” ibaresi eklenmiştir.") + foot(2, "Bu fıkranın uygulanması için yönetmeliğe bakınız.") + foot(
    3, "Anayasa Mahkemesinin 5/11/2026 tarihli ve E.: 2026/10, K.: 2026/99 sayılı Kararı ile bu fıkrada yer alan “ve zil” ibaresi iptal edilmiştir. Bu Kararın Resmî Gazete’de yayımlanmasından başlayarak dokuz ay sonra (20/8/2027) yürürlüğe girmesi hüküm altına alınmıştır.")


def page(body: str = BODY, rows: str | None = None, feet: str = FEET, head: str = HEAD) -> bytes:
    return f"<style>p {{}}</style><html><body><div>{head}{body}{table(*ROWS) if rows is None else rows}</div><div>{feet}</div></body></html>".encode()


class Turkey(CountryCase):
    module, act, article = tr, ACT, "2"

    def setUp(self) -> None:
        super().setUp()
        self.answers: dict[str, tuple[int, str]] = {}
        self.site[FRAME] = page()

    def get(self, url: str, **how: object) -> tuple[int, bytes, dict[str, str], str]:
        self.assertGreaterEqual(how["min_interval_s"], 1.0)
        asked = how.get("json_body")
        address = f"{url}?{asked['parameters']['MevzuatTur']}={asked['parameters']['AranacakIfade'] or asked['parameters']['MevzuatNo']}" if asked else url
        self.asked.append(address)
        status, final = self.answers.get(address, (200, address))
        return status, self.site.get(address, b""), {RETRIEVED_AT: "2026-12-25T00:00:00Z"}, final

    def told(self, record: dict[str, object]) -> str:
        """The open points, as an answer tells them."""
        return " ".join(f"Not looked into: [open point]({self.file(record)}#{gap_id(g)})." for g in record["gaps"])

    def stops(self, code: int, *args: str) -> None:
        with self.assertRaises(SystemExit) as stop:
            self.run_law(*args)
        self.assertEqual(stop.exception.code, code, args)

    # -- how far back today's words are proven

    def test_todays_words_are_proven_back_to_the_last_change(self) -> None:
        days = ("2021-01-01", "2024-01-01")
        record, saved = self.compare(*days)
        self.assertEqual((record["decision"], record["article"]), ("same", "Madde 2"))
        self.assertIn(f"### madde-2 — Madde 2: Bedel [in force since 20200715]\n{BIKES}\nBedel Türk lirası olarak gösterilir.", saved)
        self.assertIn("note, not law] (Değişik: 4/6/2015-9950/1 md.)", saved)
        self.assertIn("### geçici-1 — Geçici Madde 1\n2 nci maddenin", saved)
        file, gaps = self.file(record), self.told(record)
        self.assertEqual(self.check(f'"{BIKES}" [Madde 2]({file}#day1). {gaps}', *days), "passed ")
        self.assertIn("blocked", self.check(f'"{BIKES.replace("günlük", "haftalık")}" [Madde 2]({file}#day1). {gaps}', *days))

    def test_a_day_before_the_change_is_not_known(self) -> None:
        for day, act in (("2020-07-14", "act 9960"), ("2015-12-31", "act 9950")):  # passed on 1 July, started on 15 July
            record, saved = self.compare(day, "2024-01-01")
            self.assertEqual((record["decision"], record["act_status"]["day1"]), ("incomplete", "unknown"))
            self.assertIn(act, saved)
            self.assertIn("blocked", self.check(f'"{BIKES}" [Madde 2]({self.file(record)}#day1).', day, "2024-01-01"))
        self.stops(EXIT_UPSTREAM, "text", ACT, "--article", "2", "--as-of", "2019-01-01")

    def test_a_change_that_only_the_table_tells(self) -> None:
        self.assertEqual(self.compare("2023-01-01", article="8")[0]["decision"], "incomplete")
        self.assertEqual(self.compare("2024-03-01", article="8")[0]["decision"], "same")

    def test_a_text_can_be_quoted_for_its_day(self) -> None:
        record, _ = self.run_law("text", ACT, "--article", "m. 2/1", "--as-of", "2021-01-01")
        self.assertEqual((record["jurisdiction"], record["official"], record["act_status"], record["unmerged_changes"], record["article"]), ("tr", True, "in_force", [], "Madde 2"))
        gaps = self.told(self.compare("2021-01-01")[0])
        self.assertEqual(self.check(f'"{BIKES}" [Madde 2]({self.file(record)}#day1). {gaps}', "2021-01-01"), "passed ")
        self.assertIn("blocked", self.check(f'"{BIKES}" [Madde 2]({self.file(record)}#day1). {gaps}', "2010-01-01"))

    def test_words_that_a_footnote_repeats_are_no_change(self) -> None:
        """The act 9999 stands only inside the quotation marks."""
        self.assertNotIn("9999", str(self.compare("2021-01-01")[0]["gaps"]))

    def test_before_the_act_and_repealed(self) -> None:
        record, saved = self.compare("2006-05-09", "2021-01-01", article="1")
        self.assertEqual(record["act_status"], {"day1": "not_yet_in_force", "day2": "in_force", "today": "in_force"})
        record, saved = self.compare("2021-01-01", article="4")
        self.assertEqual(record["act_status"]["day1"], "not_in_force")
        self.assertIn("### madde-4 — Madde 4 [NOT IN FORCE on this date: repealed from 20160101]", saved)
        self.assertEqual(self.compare("2010-01-01", article="4")[0]["act_status"]["day1"], "unknown")

    def test_a_judgment_that_starts_later_is_told_and_does_not_change_today(self) -> None:
        record, saved = self.compare("2021-01-01", article="5")
        self.assertEqual((record["decision"], record["act_status"]["today"]), ("same", "in_force"))
        self.assertIn("judgment K.2026/99 of the Constitutional Court, in force from 2027-08-20", str(record["gaps"]))

    # -- the page

    def test_the_start_of_an_act(self) -> None:
        def start(words: str) -> tuple[str, list[tuple[str, bool]]]:
            begins, itself = tr.begins(tr.parse(page(BODY.replace("Bu Kanun yayımı tarihinde yürürlüğe girer.", words)).decode()))
            return begins, [(c.starts, c.firm) for c in itself]

        self.assertEqual(start("Bu Kanun yayımı tarihinde yürürlüğe girer."), ("20060510", []))
        self.assertEqual(start("Bu Kanun 1 Temmuz 2006 tarihinde yürürlüğe girer."), ("20060701", []))
        self.assertEqual(start("Bu Kanun 1/7/2006 tarihinde yürürlüğe girer."), ("20060701", []))
        self.assertEqual(start("Bu Kanun yayımı tarihinden itibaren altı ay sonra yürürlüğe girer."), ("", [("20061111", True)]))
        self.assertEqual(start("Bu Kanunun; a) 2 nci maddesi 1/1/2007 tarihinde, b) diğer maddeleri yayımı tarihinde yürürlüğe girer."), ("", [("20070101", True)]))
        self.assertEqual(start("Bu Kanunun; a) 2 nci maddesi yayımı tarihinden altı ay sonra, b) Diğer maddeleri yayımı tarihinde, yürürlüğe girer."), ("", [("20061111", True)]))
        self.assertEqual(start("Bu Kanun, kurulun kararıyla yürürlüğe girer."), ("", [("", True)]))

    def test_a_table_that_is_not_understood_blocks(self) -> None:
        for rows in ((("9971", "Çeşitli hükümler", "1/3/2024"),), (("9971", "1/3/2024"),)):
            self.site[FRAME] = page(rows=table(*rows))
            self.assertEqual(self.compare("2023-01-01", article="1")[0]["decision"], "incomplete", rows)
            self.assertEqual(self.compare("2025-01-01", article="1")[0]["decision"], "same", rows)

    def test_rows_of_the_table(self) -> None:
        def rows(*lines: tuple[str, ...], **more: tuple[str, ...]) -> list[tuple[str, list[str], str, bool]]:
            return [(r.by, sorted("".join(k) for k in r.keys), r.starts, r.everywhere) for r in tr.parse(page(rows=table(*lines, **more)).decode()).rows]

        self.assertEqual(rows(("KHK/700", "2,3, 7/a, Ek Madde 1, Birinci Bölüm Başlığı", "9/7/2018")), [("KHK/700", ["2", "3", "7/a", "ek1"], "20180709", False)])
        self.assertEqual(rows(("9971", "5 ila 7, 41inci maddesinin onuncu fıkrası", "1/3/2024")), [("9971", ["41", "5", "6", "7"], "20240301", False)])
        self.assertEqual(rows(("9971", "Geçici Madde 1, 2", "1/3/2024")), [("9971", ["2", "geçici1", "geçici2"], "20240301", False)])
        self.assertEqual(rows(("Anayasa Mahkemesinin 1/2/2020 tarihli ve E.: 2019/1; K.: 2020/7 sayılı Kararı", "3", "5/6/2020")), [("2020/7", ["3"], "20200605", False)])
        self.assertEqual(rows(("9971", "3", "1/3/2024"), ("5 inci maddesi", "1/9/2024")), [("9971", ["3"], "20240301", False), ("9971", ["5"], "20240901", False)])
        # In force from an earlier day on its publication, and the table does not say when that was.
        self.assertEqual(rows(("9971", "3", "1/1/2019 tarihinden geçerli olmak üzere yayımı tarihinde")), [("9971", ["3"], "", False)])
        wide = ("", "Kanun No.", "Kanun Resmî Gazete Tarihi", "Kanun Yürürlüğe Giriş Tarihi", "Anayasa Mahkemesi Kararı Tarih/ No.", "9901 Sayılı Kanunun Değiştirilen Maddeleri")
        self.assertEqual(rows(("1.", "9971", "19/8/2008", "1/7/2008 tarihinden geçerli olmak üzere yayımı tarihinde", "-", "3"), first=wide), [("9971", ["3"], "20080819", False)])

    def test_a_row_that_speaks_of_articles_and_starts_is_no_heading(self) -> None:
        """This row was once taken for the heading of the table, and the rows after it lost their acts."""
        parsed = tr.parse(page(rows=table(("9971", "3 üncü maddelerinin yürürlüğe giriş hükmü", "1/3/2024"), ("9972", "1", "1/4/2024"))).decode())
        self.assertEqual([(r.by, r.starts) for r in parsed.rows], [("9971", "20240301"), ("9972", "20240401")])

    def test_a_note_in_an_unknown_form_proves_nothing_earlier(self) -> None:
        self.site[FRAME] = page(BODY.replace("Bu Kanun bisiklet", "(Değişik: yeni sayılı Karar) Bu Kanun bisiklet"))
        self.assertEqual(self.compare("2023-01-01", article="1")[0]["decision"], "incomplete")

    def test_notes_with_other_forms(self) -> None:
        for note, by in (("(Değişik: 11/10/2011-KHK-665/28 md.)", "KHK/665"), ("(İkinci fıkra mülga: 6/6/1985-3222/47 md.)", "3222"), ("Ek: 18/2/1965-538/72 md.; Değişik: 6/6/1985-3222/18 md.)", "3222"),
                         ("(Mülga: 12/2/1989 tarihli ve 360 sayılı KHK’nin 3 üncü maddesiyle.)", "KHK/360"), ("(İptal: Anayasa Mahkemesinin 19/10/2005 tarihli ve E.:2003/66, K.:2005/72 sayılı Kararı ile.)", "2005/72")):
            unit = tr.Unit(("", "1"), "madde-1", "Madde 1", "")
            tr._take(unit, f"{note} Bisiklet kilitlenir.")
            self.assertEqual((unit.lines, [n for n, _ in tr._told(unit.notes[0])][-1]), (["Bisiklet kilitlenir."], by), note)

    def test_articles_and_what_is_no_article(self) -> None:
        act = tr.parse(page().decode())
        self.assertEqual([u.pid for u in act.units], ["madde-1", "madde-2", "madde-3", "madde-4", "madde-5", "madde-6", "madde-7-a", "madde-8", "geçici-1", "madde-9", "madde-10", "ekler"])
        self.assertEqual((act.title, act.gazette, act.units[0].title), ("BİSİKLET KİRALAMA KANUNU", "20060510", "Amaç"))
        self.assertEqual(act.units[-1].lines, ["(I) SAYILI CETVEL", "Bisiklet türleri"])
        self.assertEqual([u.pid for u in tr._wanted(act.units, "7/a")], ["madde-7-a"])
        self.assertEqual([u.pid for u in tr._wanted(act.units, "Geçici 1")], ["geçici-1"])
        self.site[FRAME] = page(BODY.replace("Madde 4 – (Mülga", "Madde 11 ila 13 – (Mülga"))
        self.assertEqual(self.run_law("text", ACT, "--article", "12")[0]["act_status"], "not_in_force")

    def test_an_article_that_speaks_of_the_day_of_start_does_not_end_the_act(self) -> None:
        self.site[FRAME] = page(BODY.replace("Zil çalar.", "Bu maddenin yürürlüğe giriş tarihinden önceki ziller kullanılır."))
        self.assertEqual(self.run_law("text", ACT, "--article", "10")[0]["article"], "Madde 10")

    def test_rules_that_were_not_placed_in_the_act(self) -> None:
        rule = "Madde 5 – Bu Kanunun 1 inci maddesi 1/3/2024 tarihinden sonra yapılan sözleşmelere uygulanır."
        self.site[FRAME] = page(BODY + P("9901 SAYILI KANUNA İŞLENEMEYEN HÜKÜMLER") + P("1- 9970 sayılı Kanunun hükmüdür.") + P(rule))
        record, saved = self.compare("2023-01-01", article="1")
        self.assertIn(rule, saved.partition("## Transitional")[2])
        self.assertEqual(record["decision"], "choose", "a rule names a day after the first date")

    def test_a_whole_act(self) -> None:
        record, saved = self.run_law("text", ACT, "--as-of", "2021-01-01")
        self.assertIsNone(record["article"])
        self.assertIn("2 of the 12 provisions have no words here", saved)
        self.assertNotIn("Zil çalar", saved)

    # -- nothing there, or no answer

    def test_nothing_there_and_a_broken_answer_are_told_apart(self) -> None:
        self.stops(EXIT_NOT_FOUND, "text", ACT, "--article", "99")
        self.stops(EXIT_USAGE, "text", "4857")
        self.stops(EXIT_USAGE, "text", "tr/7.5.1234")
        self.answers[FRAME] = (200, ERROR)
        self.stops(EXIT_NOT_FOUND, "text", ACT)
        self.answers[FRAME] = (503, FRAME)
        self.stops(EXIT_UPSTREAM, "text", ACT)
        self.answers.clear()
        for body in (b"", b"<html>Bakim calismasi</html>", page().replace(b"9901", b"9902")):
            self.site[FRAME] = body
            self.stops(EXIT_UPSTREAM, "text", ACT)

    def test_search(self) -> None:
        def held(*rows: tuple[int, str, str, str]) -> bytes:
            return json.dumps({"data": [{"mevzuatTur": k, "mevzuatTertip": o, "mevzuatNo": n, "mevAdi": t} for k, o, n, t in rows]}).encode()

        where = f"{tr.SITE}Anasayfa/MevzuatDatatable"
        self.site[f"{where}?Kanun=bisiklet"] = held((1, "5", "9950", "BAZI KANUNLAR VE BİSİKLET KANUNUNDA DEĞİŞİKLİK"), (1, "5", "9901", "<span>BİSİKLET</span> KİRALAMA KANUNU"))
        self.site[f"{where}?KHK=bisiklet"] = held()
        self.assertEqual([(r["id"], r["title"]) for r in self.search("bisiklet")][0], (ACT, "BİSİKLET KİRALAMA KANUNU"))
        for body, code in ((held(), EXIT_NOT_FOUND), (b"<html>", EXIT_UPSTREAM)):
            self.site[f"{where}?Kanun=bisiklet"] = body
            with self.assertRaises(SystemExit) as stop:
                self.search("bisiklet")
            self.assertEqual(stop.exception.code, code)

    def test_names_of_an_act(self) -> None:
        for said in (ACT, "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=9901&MevzuatTur=1&MevzuatTertip=5", "https://www.mevzuat.gov.tr/mevzuat?MevzuatTertip=5&MevzuatNo=9901&MevzuatTur=1", "https://www.mevzuat.gov.tr/MevzuatMetin/1.5.9901.pdf"):
            self.assertEqual(recognise(said).id, ACT, said)


del CountryCase

if __name__ == "__main__":
    unittest.main()
