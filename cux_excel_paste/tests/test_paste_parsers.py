import datetime

from odoo.tests import BaseCase, tagged

from odoo.addons.cux_excel_paste.models import paste_parsers as pp


@tagged("post_install", "-at_install")
class TestPasteParsers(BaseCase):

    def number(self, text, decimal_point=".", thousands_sep=","):
        return pp.parse_number(text, decimal_point, thousands_sep)[0]

    def test_numbers(self):
        self.assertEqual(self.number("1,234.50"), 1234.5)
        self.assertEqual(self.number("¥1,234"), 1234)
        self.assertEqual(self.number("$ 99.90"), 99.9)
        self.assertEqual(self.number("(1,234.50)"), -1234.5)
        self.assertEqual(self.number("１２３"), 123, "full-width digits")
        self.assertEqual(self.number("10个"), 10, "trailing unit")
        self.assertEqual(self.number("10 pcs"), 10)
        self.assertEqual(self.number("1.234,50"), 1234.5, "European format")
        self.assertEqual(self.number("1,5", ",", "."), 1.5, "comma decimal point")
        self.assertEqual(self.number("1.234", ",", "."), 1234, "dot thousands separator")
        value, is_percent, _rest = pp.parse_number("15%")
        self.assertEqual((value, is_percent), (15, True))
        for text in ("abc", "", "2026-11-27", "10-20"):
            with self.assertRaises(ValueError, msg=text):
                pp.parse_number(text)

    def test_number_multipliers(self):
        self.assertEqual(self.number("1.5万"), 15000)
        self.assertEqual(self.number("2亿元"), 200000000)
        self.assertEqual(self.number("3千"), 3000)
        self.assertEqual(self.number("3k"), 3000)
        self.assertEqual(self.number("3千克"), 3, "a unit, not a multiplier")
        self.assertEqual(self.number("0.07万"), 700)

    def test_total_rows(self):
        for text in ("合计", "合计：", "合计金额", "總計", "Total", "Total:", "Grand Total", "Sum 2024",
                     "Tổng cộng", "합계"):
            self.assertTrue(pp.looks_like_total(text), text)
        for text in ("Summer hat", "Summit Ltd", "TotalEnergies 5W30", "累计折旧", "累计摊销", "小计费用"):
            self.assertFalse(pp.looks_like_total(text), text)

    def test_profile_numbers_by_row(self):
        """The numbers of a column stay in their rows, empty cells included."""
        profile = pp.profile_column(["2", "", "3"])
        self.assertEqual(profile["numbers"], [2, None, 3])
        self.assertEqual(pp.profile_column(["1,000", "2,500"])["integer_ratio"], 1)
        self.assertEqual(pp.profile_column(["12.50", "3.00"])["integer_ratio"], 0)

    def test_dates(self):
        day = datetime.date(2026, 11, 27)
        for text in ("2026-11-27", "2026/11/27", "2026.11.27", "2026年11月27日", "27.11.2026", "46353"):
            self.assertEqual(pp.parse_date(text), day, text)
        self.assertEqual(pp.parse_date("11/27/2026", "%m/%d/%Y"), day)
        self.assertEqual(pp.parse_date("27/11/2026", "%d/%m/%Y"), day)
        self.assertEqual(
            pp.parse_datetime("2026-11-27 14:30"), datetime.datetime(2026, 11, 27, 14, 30)
        )
        with self.assertRaises(ValueError):
            pp.parse_date("next week")

    def test_booleans_and_headers(self):
        self.assertTrue(pp.parse_bool("是"))
        self.assertFalse(pp.parse_bool("No"))
        self.assertEqual(pp.norm_header(" 单价（元）"), "单价元")
        self.assertEqual(pp.norm_header("Unit Price:"), "unitprice")
        self.assertTrue(pp.looks_like_total("合计"))
        self.assertTrue(pp.looks_like_total("Total amount"))
        self.assertFalse(pp.looks_like_total("Desk"))

    def test_scripts_and_accents(self):
        """Headers compare the same whatever the script they are written in."""
        self.assertEqual(pp.norm_header("單價（元）"), pp.norm_header("单价(元)"))
        self.assertEqual(pp.norm_header("単価"), "单价", "Japanese kanji")
        self.assertEqual(pp.norm_header("數量"), "数量")
        self.assertEqual(pp.norm_header("Quantité"), "quantite")
        self.assertEqual(pp.norm_header("ＱＴＹ"), "qty")
        self.assertEqual(pp.fold("辦公桌"), "办公桌")
        for simplified in ("著名", "只有", "后面", "头发", "干净", "系统"):
            self.assertEqual(pp.fold(simplified), simplified, "Simplified text is left as it is")
        for total in ("合計", "總計", "小計", "Grand Total", "합계", "Gesamt"):
            self.assertTrue(pp.looks_like_total(total), total)

    def test_pictures_in_cells(self):
        formula = '=DISPIMG("ID_3922FF5BD85846B2AEA3BF84E38F3890",1)'
        self.assertEqual(pp.picture_id(formula), "ID_3922FF5BD85846B2AEA3BF84E38F3890")
        self.assertEqual(pp.picture_id('=_xlfn.DISPIMG("ID_AB12",1)'), "ID_AB12")
        self.assertIsNone(pp.picture_id("Desk"))
        self.assertEqual(pp.profile_column([formula, "", formula])["kind"], "p")
        self.assertEqual(pp.profile_column([formula, "a", "b", "c"])["kind"], "t")

    def test_profile(self):
        profile = pp.profile_column(["1", "2", "", "3"])
        self.assertEqual(profile["kind"], "n")
        self.assertEqual(profile["integer_ratio"], 1)
        self.assertEqual(pp.profile_column(["Desk", "Chair"])["kind"], "t")
        self.assertEqual(pp.profile_column(["2026-11-27", "2026-12-01"])["kind"], "d")
        self.assertEqual(pp.profile_column(["", " "])["kind"], "e")
