"""What an amending act of the EU orders for one article, and from which day: read from invented acts."""
from __future__ import annotations

import unittest

from fazan import eu_amending
from fazan.eu_amending import Change

REG = "32030R0100"
HEAD = "Article 1\nAmendments to Regulation (EU) 2030/100\nRegulation (EU) 2030/100 is amended as follows:\n(1)\n"
END = "\nArticle 2\nEntry into force\nThis Regulation shall enter into force on 1 September 2033."


def orders(body: str, article: str = "5", celex: str = REG, places: tuple[str, ...] = (), end: str = END) -> list[Change]:
    found = eu_amending.changes(f"HAS ADOPTED THIS REGULATION:\n{body}{end}", celex, article, places)
    assert found is not None
    return found


class Orders(unittest.TestCase):
    def test_a_paragraph_is_replaced(self) -> None:
        one, = orders(HEAD + "in Article 5, paragraph 2 is replaced by the following:\n‘2. Keep the lamp lit.’;")
        self.assertEqual((one.words, one.paragraphs, one.replaces, one.sure), (("2. Keep the lamp lit.",), frozenset("2"), True, True))
        self.assertEqual(orders(HEAD + "in Article 5, paragraph 2 is replaced by the following:\n‘2. Keep the lamp lit.’;", "2"), [])

    def test_orders_below_the_name_of_their_article(self) -> None:
        body = HEAD + "Article 5 is amended as follows:\n(a)\nparagraph 1 is deleted;\n(b)\nthe following paragraph is added:\n‘4. Count the lamps.’;\n(2)\nArticle 6 is deleted;"
        self.assertEqual([sorted(o.paragraphs) for o in orders(body)], [["1"], ["4"]])
        self.assertEqual([o.order for o in orders(body, "6")], ["Article 6 is deleted;"])

    def test_an_order_in_one_sentence_with_the_name_of_the_act(self) -> None:
        body = "Article 1\nAmendment to Regulation (EU) 2030/100\nIn Regulation (EU) 2030/100, the following article is inserted:\n‘Article 5a\nBuoys\nA buoy is no lighthouse.’."
        self.assertEqual(orders(body, "5a")[0].words[0], "Article 5a")
        self.assertEqual(len(orders("Article 1\nIn Regulation (EU) 2030/100, Article 5 is replaced by the following:\n‘Article 5\nKeep it lit.’.")), 1)

    def test_a_new_chapter_brings_its_articles(self) -> None:
        body = HEAD + "the following Chapter is inserted:\n‘\nCHAPTER IIIa\nBuoys\nArticle 5a\nBuoys\nA buoy is no lighthouse.\nArticle 5b\nRopes\nA rope holds it.’;"
        self.assertEqual([len(orders(body, n)) for n in ("5a", "5b", "5")], [1, 1, 0])

    def test_several_articles_and_ranges(self) -> None:
        body = HEAD + "Articles 3, 5 and 8 to 10 are deleted;"
        self.assertEqual([len(orders(body, n)) for n in ("3", "5", "9", "4", "11")], [1, 1, 1, 0, 0])

    def test_words_that_only_name_an_article_order_nothing(self) -> None:
        self.assertEqual(orders(HEAD + "in Article 7, paragraph 2 is replaced by the following:\n‘2. Article 5 is replaced for keepers who ask for it, as Article 5 is amended.’;"), [])

    def test_only_what_is_ordered_for_this_act(self) -> None:
        body = "Article 1\nAmendments to Regulation (EU) 2030/77\nRegulation (EU) 2030/77 is amended as follows:\n(1)\nArticle 5 is deleted;\nArticle 2\nAmendments to Regulation (EU) 2030/100\nRegulation (EU) 2030/100 is amended as follows:\n(1)\nArticle 6 is deleted;"
        end = END.replace("Article 2", "Article 3")
        self.assertEqual((orders(body, "5", end=end), len(orders(body, "6", end=end)), len(orders(body, "5", "32030R0077", end=end))), ([], 1, 1))

    def test_an_act_that_is_not_named_is_not_known(self) -> None:
        self.assertIsNone(eu_amending.changes("HAS ADOPTED THIS REGULATION:\nArticle 1\nThe lamps change." + END, REG, "5"))

    def test_a_mark_that_was_never_closed(self) -> None:
        body = HEAD + "in Article 4, paragraph 1 is replaced by the following:\n‘1. The keeper\n;\n(2)\nin Article 5, paragraph 2 is replaced by the following:\n‘2. Keep the lamp lit.’;"
        self.assertEqual(len(orders(body)), 1)
        other = "Article 1\nForm\nThe form has the following:\n‘Lamp\nArticle 2\nAmendments to Regulation (EU) 2030/100\nRegulation (EU) 2030/100 is amended as follows:\n(1)\nArticle 5 is deleted;"
        self.assertEqual(len(orders(other, end=END.replace("Article 2", "Article 3"))), 1)

    def test_an_order_for_a_chapter_or_the_whole_act_is_not_certain(self) -> None:
        words = HEAD + "in Title II, Chapter 3, the word ‘lamp’ is replaced by ‘light’;"
        self.assertEqual([o.sure for o in orders(words, places=("title ii", "chapter 3"))], [False])
        self.assertEqual(orders(words, places=("title i", "chapter 3")), [])
        self.assertEqual(orders(HEAD + "in Title II, the heading is replaced by the following:\n‘Lights’;", places=("title ii",)), [])
        self.assertEqual([o.sure for o in orders(HEAD + "throughout the Regulation, the word ‘lamp’ is replaced by ‘light’;")], [False])

    def test_a_day_in_the_heading(self) -> None:
        body = HEAD.replace("2030/100\nReg", "2030/100 with effect from 1 July 2035\nReg") + "Article 5 is deleted;"
        self.assertEqual(orders(body)[0].day, "20350701")


    def test_the_article_before_a_new_one_stays_as_it_is(self) -> None:
        body = HEAD + "after Article 5, the following Article is inserted:\n‘Article 5a\nBuoys\nA buoy is no lighthouse.’;"
        self.assertEqual([len(orders(body, n)) for n in ("5", "5a")], [0, 1])
        body = HEAD + "after Article 5, the following Chapter is inserted:\n‘CHAPTER IIa\nArticle 5a\nBuoys\nA buoy is no lighthouse.’;"
        self.assertEqual([len(orders(body, n)) for n in ("5", "5a")], [0, 1])
        self.assertEqual(len(orders(HEAD + "in Article 5, after paragraph 2, the following paragraph is inserted:\n‘2a. Count the lamps.’;")), 1)

    def test_a_term_in_marks_does_not_end_the_new_words(self) -> None:
        one, = orders(HEAD + "in Article 5, paragraph 5 is replaced by the following:\n‘5. This does not apply to a ‘keeper’;\nwhere the lamp is small, or to the Member States’ ‘pilots’.’;")
        self.assertEqual(one.words, ("5. This does not apply to a ‘keeper’;", "where the lamp is small, or to the Member States’ ‘pilots’."))
        two, = orders(HEAD + "in Article 5, paragraph 5 is replaced by the following:\n\"5. This does not apply to a \"keeper\";\nor to others.\";")
        self.assertEqual(len(two.words), 2)
        three, = orders(HEAD + "in Article 5, paragraph 5 is replaced by the following:\n‘5. In this Article, ‘very long\ndefined term’;\nis a lamp of the Member States’ keepers.’;\n(2)\nArticle 6 is deleted;")
        self.assertEqual(len(three.words), 3, "a term over two lines")
        for line, mark, ends in (('or to others.";', '"', True), ('to a "keeper";', '"', False), ("to a ‘keeper’;", "’", False), ("to a ‘keeper’s lamp’;", "’", False), ("to a ‘keeper’.’;", "’", True), ("a „lamp“ or more.“", "“", True), ("the keeper’s ‘lamp’ is lit.’;", "’", True)):
            self.assertEqual(eu_amending._closes(line, mark)[0], ends, line)


class Starts(unittest.TestCase):
    def start(self, last: str, *known: str, celex: str = REG) -> tuple[str, tuple[str, ...]]:
        got = eu_amending.start(f"HAS ADOPTED THIS REGULATION:\n{HEAD}Article 5 is deleted;\nArticle 2\nEntry into force\n{last}", known, celex)
        return got.day, got.named

    def test_one_day(self) -> None:
        self.assertEqual(self.start("This Regulation shall enter into force on the third day following its publication.", "20330304")[0], "20330304")
        self.assertEqual(self.start("This Regulation shall enter into force on 1 March 2033. It shall apply from 1 October 2033.", "20330301")[0], "20331001")

    def test_a_delay_is_no_day(self) -> None:
        self.assertEqual(self.start("This Regulation shall enter into force on 1 March 2033. It shall apply from 18 months after the date of entry into force.", "20330301"), ("", ("20330301",)))
        self.assertEqual(self.start("This Regulation shall enter into force on 1 March 2033. It shall apply from 90 days after the date of its entry into force.", "20330301")[0], "")
        self.assertEqual(self.start("This Regulation shall enter into force on the twentieth day following its publication. It shall apply from 1 October 2033.", "20330301")[0], "20331001")

    def test_exceptions_leave_the_day_open_and_are_named(self) -> None:
        self.assertEqual(self.start("It shall apply from 1 October 2033. However, Article 1, point (1), shall apply from 1 January 2035.", "20330301"), ("", ("20330301", "20331001", "20350101")))
        self.assertEqual(self.start("It shall enter into force on 1 March 2033.", "20330301", "20350101")[0], "")

    def test_the_day_by_which_member_states_apply_a_directive(self) -> None:
        self.assertEqual(self.start("Member States shall adopt the provisions necessary to comply with this Directive by 5 May 2034.", "20330301")[0], "20340505")

    def test_the_start_of_changes_to_another_act_is_left_out(self) -> None:
        self.assertEqual(self.start("This Regulation shall enter into force on 1 March 2033. The changes to Regulation (EU) 2030/77 shall apply from 1 January 2036.", "20330301", "20360101")[0], "20330301")

    def test_an_act_in_force_that_still_has_later_parts(self) -> None:
        self.assertTrue(eu_amending.names_later("It shall apply from 1 January 2035.", "20330601"))
        self.assertTrue(eu_amending.names_later("It shall apply 24 months after the day on which the list is published.", "20330601"))
        self.assertFalse(eu_amending.names_later("It shall apply from 1 January 2031.", "20330601"))


if __name__ == "__main__":
    unittest.main()
