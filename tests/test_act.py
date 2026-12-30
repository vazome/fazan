"""The number that `recognise` writes for an act is recognised again, for every form of every country, state and region."""
from __future__ import annotations

import re
import unittest

from fazan import act
from fazan.regions import REGIONS
from fazan.us_states_table import REGULATIONS, STATES

# The number that Fazan writes, and what people and sites write for the same act: at least one for each way in `act._FORMS`.
WAYS = {
    "BOE-A-2021-5": ["BOE-A-2021-5"],
    "DOGC-f-2017-90456": ["DOGC-f-2017-90456"],
    "32019L0771": ["32019L0771"],
    "02019L0771-20220101": ["02019L0771-20220101"],
    "be/2013A11134": ["be/2013A11134", "https://www.ejustice.just.fgov.be/eli/loi/2013/02/28/2013A11134/justel", "https://www.ejustice.just.fgov.be/cgi_loi/article.pl?language=fr&numac_search=2013A11134"],
    "be/2013-02-28/19": ["be/2013-02-28/19"],
    "ch/220": ["ch/220"],
    "kr/900123": ["kr/900123", "https://www.law.go.kr/LSW/lsInfoP.do?lsId=900123"],
    "kr/mst-7002": ["kr/mst-7002", "https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq=7002&efYd=20201001"],
    "kr/자전거대여법": ["kr/자전거대여법", "https://www.law.go.kr/법령/자전거대여법/제2조의2", "https://www.law.go.kr/법령/자전거대여법/(17100,20200309)"],
    "ch/cc/27/317_321_377": ["ch/cc/27/317_321_377#art_5", "https://www.fedlex.admin.ch/eli/cc/27/317_321_377/de#art_329_g"],
    "at/10002531": ["at/10002531", "https://ris.bka.gv.at/GeltendeFassung.wxe?Abfrage=Bundesnormen&Gesetzesnummer=10002531&FassungVom=2015-02-01"],
    "BWBR0005290": ["BWBR0005290", "https://wetten.overheid.nl/BWBR0005290/2020-01-01"],
    "us/usc/29": ["us/usc/29", "us/usc/29/207", "29 U.S.C. § 207", "https://uscode.house.gov/us/usc/t29/s207/", "https://uscode.house.gov/view.xhtml?req=granuleid:USC-prelim-title29-section207&num=0",
                  "https://www.govinfo.gov/link/uscode/29/207?year=2015", "https://www.govinfo.gov/content/pkg/USCODE-2024-title29/html/USCODE-2024-title29-chap8-sec207.htm"],
    "us/41/60-1": ["us/41/60-1.4", "41 CFR 60-1.4", "https://www.ecfr.gov/current/title-41/part-60-1", "https://www.ecfr.gov/on/2019-05-01/title-41/subtitle-B/chapter-60/part-60-1/section-60-1.4"],
    "ca/C-46": ["ca/C-46", "https://laws-lois.justice.gc.ca/eng/acts/C-46/page-1.html"],
    "ca/SOR-2007-12a": ["ca/SOR-2007-12a", "ca/DORS-2007-12a", "SOR/2007-12a", "DORS/2007-12a", "https://laws-lois.justice.gc.ca/eng/regulations/SOR-2007-12a/section-4.html"],
    "ca/SI-2019-1": ["ca/TR/2019-1"],
    "ca/CRC-870": ["ca/CRC-870", "C.R.C., c. 870", "https://laws-lois.justice.gc.ca/fra/reglements/C.R.C.,_ch._870/index.html"],
    "pt/lei/7/2009": ["pt/lei/7/2009", "https://data.dre.pt/eli/lei/7/2009/02/12/p/dre/pt/html"],
    "pt/decreto-lei/47344-A/1966": ["pt/decreto-lei/47344-A/66", "https://data.dre.pt/eli/dec-lei/47344-A/1966"],
    "pt/lei/2009-34546475": ["pt/lei/2009-34546475", "https://diariodarepublica.pt/dr/legislacao-consolidada/lei/2009-34546475-46741375"],
    "lu/code/travail": ["lu/code/travail"],
    "lu/loi/2006/09/21/n1": ["lu/loi/2006/09/21/n1", "http://data.legilux.public.lu/eli/etat/leg/loi/2006/09/21/n1/art_5/20240801"],
    "fi/1889/39-001": ["fi/1889/39-001", "https://www.finlex.fi/fi/lainsaadanto/1889/39-001", "https://data.finlex.fi/eli/sd/1889/39-001/ajantasa"],
    "ee/13198023": ["ee/13198023", "https://www.riigiteataja.ee/akt/13198023?leiaKehtiv#para4lg1"],
    "cz/2012/89": ["cz/2012/89", "cz/sb/2012/89", "89/2012 Sb.", "č. 89/2012 Sb.", "https://e-sbirka.gov.cz/sb/2012/89/2015-01-01#par_4-odst_1"],
    "cz/sm/2005/77": ["cz/sm/2005/77", "77/2005 Sb. m. s."],
    "cz/sm/2005/n7": ["cz/sm/2005/n7", "n7/2005 Sb. m. s."],
    "lv/26019": ["lv/26019", "https://likumi.lv/ta/id/26019-darba-likums#p4_1"],
    "sk/2001/311": ["sk/2001/311", "311/2001 Z. z.", "https://static.slov-lex.sk/static/SK/ZZ/2001/311/20200601.html#paragraf-4"],
    "sk/1964/40": ["40/1964 Zb."],
    "jp/129AC0000000089": ["jp/129AC0000000089", "https://laws.e-gov.go.jp/law/129AC0000000089"],
    "au/C2009A00028": ["au/C2009A00028", "https://www.legislation.gov.au/C2009A00028/latest/text"],
    "hk/485N": ["hk/485N", "https://www.elegislation.gov.hk/hk/cap485N/s64"],
    "hk/A101": ["hk/A101"],
    "hk/2021/ln5": ["hk/2021/ln5"],
    "tw/N0030001": ["tw/N0030001", "https://law.moj.gov.tw/LawClass/LawSingle.aspx?pcode=N0030001&flno=49"],
    "ge/1155567": ["ge/1155567", "https://matsne.gov.ge/ka/document/view/1155567"],
    "dk/2017/1002": ["dk/2017/1002", "LBK nr 1002 af 24/08/2017", "LBK NR 1002 AF 24/08/2017", "https://www.retsinformation.dk/eli/lta/2017/1002/dan"],
    "am/51": ["am/51", "https://www.arlis.am/hy/acts/51/latest"],
    "no/lov/2005-06-17-62": ["no/lov/2005-06-17-62", "LOV-2005-06-17-62", "https://lovdata.no/dokument/NL/lov/2005-06-17-62/§1-2", "https://lovdata.no/eli/lov/2005/06/17/62/nor/html"],
    "no/forskrift/2005-06-17-62": ["FOR-2005-06-17-62"],
    "no/lov/1814-05-17": ["no/lov/1814-05-17"],
    "se/1982:80": ["se/1982:80", "SFS 1982:80", "https://data.riksdagen.se/dokument/sfs-1982-80.json", "https://www.riksdagen.se/sv/dokument-och-lagar/dokument/svensk-forfattningssamling/lag_sfs-1982-80/"],
    "de/bgb": ["de/bgb", "https://www.gesetze-im-internet.de/bgb/__573c.html"],
    "li/1921.015": ["li/1921.015", "li/1921.15", "LGBl. 1921 Nr. 15", "https://www.gesetze.li/konso/1921.15", "https://www.gesetze.li/konso/pdf/1921015000"],
    "cr/23655": ["cr/23655", "https://sinalevi.go.cr/ResultadosNormativa/Informacion?param1=23655&param2=133229&param3=1"],
    "cl/207436": ["cl/207436", "https://www.bcn.cl/leychile/navegar?idNorma=207436&idVersion=2024-08-01", "https://www.leychile.cl/N?i=207436&f=2024-08-01&p=8511823"],
    "mx/lft": ["mx/lft", "https://www.diputados.gob.mx/LeyesBiblio/ref/lft.htm"],
    "ie/2004/act/27": ["ie/2004/act/27", "https://www.irishstatutebook.ie/eli/2004/act/27/section/12/enacted/en/html"],
    "pl/1974/141": ["pl/1974/141", "pl/DU/1974/141", "Dz.U. 1974 nr 24 poz. 141", "https://isap.sejm.gov.pl/isap.nsf/DocDetails.xsp?id=WDU19740240141", "https://eli.gov.pl/eli/DU/1974/141/ogl"],
    "tr/1.5.4857": ["tr/1.5.4857", "https://www.mevzuat.gov.tr/MevzuatMetin/1.5.4857.pdf", "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=4857&MevzuatTur=1&MevzuatTertip=5",
                    "https://www.mevzuat.gov.tr/anasayfa/MevzuatFihristDetayIframe?MevzuatTertip=5&MevzuatTur=1&MevzuatNo=4857"],
    "fr/LEGITEXT000006070721": ["fr/LEGITEXT000006070721", "LEGITEXT000006070721", "https://www.legifrance.gouv.fr/codes/texte_lc/LEGITEXT000006070721/2020-01-01/", "https://www.legifrance.gouv.fr/affichCode.do?cidTexte=LEGITEXT000006070721&dateTexte=20200101"],
    "fr/JORFTEXT000000509310": ["fr/JORFTEXT000000509310", "https://www.legifrance.gouv.fr/loda/id/JORFTEXT000000509310/"],
    "fr/loi/89-462": ["fr/loi/89-462", "loi n° 89-462", "Loi n°89-462 du 6 juillet 1989 tendant à améliorer les rapports locatifs"],
    "fr/code-du-travail": ["fr/code-du-travail"],
    "mc/loi/1963/03-16-729": ["mc/loi/1963/03-16-729", "https://legimonaco.mc/tnc/loi/1963/03-16-729@2020.01.01/"],
    "mc/constitution": ["mc/constitution"],
    "gi/employment-act-9": ["gi/employment-act-9", "https://www.gibraltarlaws.gov.gi/legislations/employment-act-9/version/01-01-2020"],
    "mt/cap/16a": ["mt/cap/16a", "Cap. 16A, Laws of Malta", "chapter 16A of the Laws of Malta", "https://legislation.mt/eli/cap/16A/eng"],
    "mt/const": ["mt/const"],
    "ukpga/2015/15": ["ukpga/2015/15", "https://www.legislation.gov.uk/ukpga/2015/15/section/9/2020-01-01"],
    "ukpga/Geo5/15-16/20": ["ukpga/Geo5/15-16/20"],
}
# One citation for each way in `us_states_table`.
CITED = [
    "Tex. Prop. Code § 92.019", "Tex. Code Crim. Proc. art. 42A.053", "Fla. Stat. § 83.57(3)", "section 83.57(3), Florida Statutes", "68 Pa.C.S. § 5105", "Cal. Civ. Code § 1950.5(c)", "Cal. Code Civ. Proc. § 1161", "RSMo Section 400.9a-101", "§ 290.910, RSMo",
    "Utah Code Ann. § 4-6A-502(1)", "Iowa Code § 92.7", "IC 7.1-5-7-8", "C.G.S. § 31-58", "D.C. Code § 8–1801", "§ 8-1801 of the D.C. Code", "Minn. Stat. § 19B.12, subd. 1", "Va. Code Ann. § 18.2-308.2:1(A)",
    "Code of Virginia § 8.9A-102", "§ 8.9A-102 of the Code of Virginia", "Md. Code, Agriculture § 2-105", "La. R.S. 14:19(A)", "La. C.Cr.P. art. 701", "S.C. Code Ann. § 27-40-210(1)", "§ 27-40-210 of the South Carolina Code",
    "25 Del. C. § 5514(a)", "Del. Code Ann. tit. 11, § 1447A", "K.S.A. 58-2550(b)", "Kan. Stat. Ann. § 16a-1-101", "SDCL 43-32-24", "S.D. Codified Laws § 57A-2A-101(1)", "W. Va. Code § 17C-5A-1a(b)",
    "section 21-5C-2 of the West Virginia Code", "41 O.S. § 115(B)", "Okla. Stat. tit. 47, § 11-902", "26 M.R.S. § 664(1)", "26 MRSA § 664", "Me. Rev. Stat. tit. 14, § 6033", "MCA § 45-9-102", "61-8-1002, MCA",
    "21 V.S.A. § 384(a)", "21 VSA § 384", "Vt. Stat. Ann. tit. 9, § 4461a", "N.Y. U.C.C. Law § 2-314", "CPLR 3212", "Iowa Admin. Code r. 99-4.2",
]
# One address for each way in `regions`; those of the cantons on LexWork and of the Austrian states all look the same and are made below.
ADDRESSES = [
    "https://www.legislation.qld.gov.au/view/html/inforce/current/act-2010-044", "https://www.legislation.tas.gov.au/view/xml/inforce/current/sr-1998-075",
    "https://www.legislation.sa.gov.au/lz?path=/c/a/Children%27s+Jetties+Act+2010", "https://www.legislation.sa.gov.au/_legislation-documents/lz/c/a/childrens-jetties-act-2010/current/2010.12.un.rtf",
    "https://www.legislation.wa.gov.au/legislation/statutes.nsf/law_a693_currencies.html", "https://legislation.nt.gov.au/en/Legislation/JETTIES-ACT-2010", "https://www.legislation.vic.gov.au/in-force/acts/crimes-act-1958",
    "https://www.ontario.ca/laws/statute/06r17", "https://www.bclaws.gov.bc.ca/civix/document/id/complete/statreg/02057_01", "https://web2.gov.mb.ca/laws/statutes/ccsm/r119.php?lang=en",
    "https://www.zh.ch/de/politik-staat/gesetze-beschluesse/gesetzessammlung/zhlex-ls/erlass-101-1869_04_18--039.html", "http://www.zhlex.zh.ch/Erlass.html?Open&Ordnr=999.1", "https://www.silgeneve.ch/legis/data/rsg_z9_05p01.htm?myVer=1#a",
    "https://recht.nrw.de/taxonomy/term/32203", "https://www.revosax.sachsen.de/vorschrift/1779", "https://www.gesetze-bayern.de/Content/Document/ffn",
]


class Acts(unittest.TestCase):
    def written(self, text: str) -> str:
        """The number written for a text, after it was shown that it leads to itself, also from capitals and small letters."""
        found = act.recognise(text)
        self.assertIsNotNone(found, text)
        for said in (found.id, *(other.id for t in (text.upper(), text.lower()) if (other := act.recognise(t)))):
            again = act.recognise(said)
            self.assertIsNotNone(again, f"{said}, from {text}")
            self.assertEqual((again.id, again.jurisdiction, again.source, again.provision), (said, found.jurisdiction, found.source, ""), text)
        return found.id

    def test_every_form_of_a_country(self) -> None:
        met: set[tuple[int, str]] = set()
        for number, texts in WAYS.items():
            for text in (number, *texts):
                self.assertEqual(self.written(text), number, text)
                n, found = next((n, m) for n, form in enumerate(act._FORMS) if (m := form.pattern.fullmatch(text)))
                met |= {(n, part) for part, said in found.groupdict().items() if said}
                if act._FORMS[n].pattern.flags & re.I:  # the source takes both
                    self.assertEqual({act.recognise(t).id for t in (text.upper(), text.lower())}, {number}, text)
        # A form without an example would go unseen here.
        self.assertEqual({(n, part) for n, form in enumerate(act._FORMS) for part in form.pattern.groupindex if part != "provision"} - met, set())
        self.assertEqual({form.jurisdiction for form in act._FORMS} - {"es", "eu"}, set(act.COUNTRIES))

    def test_every_form_of_a_state(self) -> None:
        rows = (*STATES.values(), *REGULATIONS.values())
        for row in rows:
            for text in (row.example, f"{row.example}/{row.article}"):
                self.assertEqual({act.recognise(t).id for t in (text.upper(), text.lower())}, {self.written(text)})
        for text in CITED:
            self.written(text)
        self.assertEqual([form for row in rows for form in row.cited if not any(re.fullmatch(form + r"(?:\([\w.-]+\))*", text) for text in CITED)], [])

    def test_every_form_of_a_region(self) -> None:
        addresses = list(ADDRESSES)
        for r in REGIONS.values():
            number = r.example.partition("/")[2]
            self.assertEqual(self.written(r.example), r.example)
            if r.capitals is not None or r.titled:
                self.assertEqual({act.recognise(t).id for t in (r.example.upper(), r.example.lower())}, {r.example})
            if "texts_of_law" in "".join(r.addresses):
                addresses += [f"https://{r.hosts[0][1:]}/app/de/texts_of_law/{number}/versions/12", f"https://{r.hosts[0][1:]}/data/{number}/de"]
            addresses += [f"https://www.ris.bka.gv.at/GeltendeFassung.wxe?Abfrage={m[1]}&Gesetzesnummer={number}" for form in r.addresses if (m := re.search(r"Abfrage=(\w+)", form))]
        for text in addresses:
            self.written(text)
        self.assertEqual([form for r in REGIONS.values() for form in r.addresses if not any(re.fullmatch(form, text, re.I) for text in addresses)], [])

    def test_no_act_is_given_to_another_country(self) -> None:
        for place in act.PLACES.values():
            code = act.recognise(place.example).jurisdiction
            for behind in (f"/{place.article}", "/25", "/section/3", "/x"):  # an article behind the number of a Polish act made it a British one
                found = act.recognise(place.example + behind)
                self.assertIn(found and found.jurisdiction, (None, code), place.example + behind)

    def test_an_address_without_all_its_fields_names_nothing(self) -> None:
        page = "https://www.mevzuat.gov.tr/mevzuat?"
        for fields in ("MevzuatNo=1&MevzuatNo=2&MevzuatNo=3", "MevzuatNo=4857&MevzuatTur=1&MevzuatTur=1", "MevzuatNo=4857&MevzuatTur=1", "MevzuatNo=4857&MevzuatTur=123&MevzuatTertip=5", "MevzuatNo=4857&MevzuatTur=1&MevzuatTertip=55"):
            self.assertIsNone(act.recognise(page + fields), fields)


if __name__ == "__main__":
    unittest.main()
