"""NSE exchange data: feed/XBRL/CSV parsing, bands, ticks, storage, endpoints (offline).
Run in its OWN process: python -m unittest test_exchange_feed"""
import os
import sys
import tempfile
import unittest
from datetime import date

if "models" in sys.modules:
    raise unittest.SkipTest("Run test_exchange_feed in a separate process")

_TMP = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP, 'xf.db')}".replace("\\", "/")
os.environ["DISABLE_NEWS_REFRESH"] = os.environ["DISABLE_ALERTS"] = os.environ["DISABLE_BROKER"] = "1"
os.environ["DISABLE_FUNDAMENTALS"] = os.environ["DISABLE_EXCHANGE_FEED"] = os.environ["DISABLE_TELEGRAM"] = "1"
os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ["ADMIN_TOKEN"] = "adm"

from fastapi import HTTPException  # noqa: E402

import exchange_feed as xf  # noqa: E402
import main  # noqa: E402
from routers import exchange as rx  # noqa: E402
from models import create_db_and_tables  # noqa: E402

ANN = b"""<?xml version="1.0"?><rss><channel>
<item><title>Crystal Crop Protection Limited</title>
<link>https://nsearchives.nseindia.in/corporate/xbrl/REG30_PARA_B_27746_WebXMLFile_20261212_010436432.xml</link>
<description>CRYSTAL CROP PROTECTION LIMITED has informed the Exchange about Agreements (Sub-para 5-Para B) |SUBJECT: Agreements (Sub-para 5-Para B)</description>
<pubDate>12-Dec-2026 01:04:37</pubDate></item></channel></rss>"""

CA = b"""<rss><channel><item><title>Bosch Limited - Ex-Date: 23-Dec-2026
</title><link>https://www.nseindia.com/companies-listing/corporate-filings-actions</link>
<description>SERIES:EQ |PURPOSE:FACE VALUE SPLIT (SUB-DIVISION) - FROM RS 10/- PER SHARE TO RS 2/- PER SHARE |FACE VALUE:10</description>
<pubDate>11-Dec-2026 06:12:08</pubDate></item></channel></rss>"""

INS_FEED = b"""<rss><channel><item><title>HCL Technologies Limited</title>
<link>https://nsearchives.nseindia.com/corporate/xbrl/IT_1_2_30042026072326_WEB.xml</link>
<description>TYPE OF SECURITY : Equity Shares</description><pubDate>30-Apr-2026 19:23</pubDate></item></channel></rss>"""

INS_XBRL = b"""<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:in-capmkt="x">
<in-capmkt:NSESymbol contextRef="OneI">HCLTECH</in-capmkt:NSESymbol>
<in-capmkt:NameOfTheCompany contextRef="OneI">HCL Technologies Limited</in-capmkt:NameOfTheCompany>
<in-capmkt:NameOfThePerson contextRef="ChangeInHoldingOfSecurities001I">Vama Sundari Investments</in-capmkt:NameOfThePerson>
<in-capmkt:CategoryOfPerson contextRef="ChangeInHoldingOfSecurities001I">Promoters</in-capmkt:CategoryOfPerson>
<in-capmkt:SecuritiesAcquiredOrDisposedNumberOfSecurity contextRef="ChangeInHoldingOfSecurities001I">101056</in-capmkt:SecuritiesAcquiredOrDisposedNumberOfSecurity>
<in-capmkt:SecuritiesAcquiredOrDisposedValueOfSecurity contextRef="ChangeInHoldingOfSecurities001I">122655032</in-capmkt:SecuritiesAcquiredOrDisposedValueOfSecurity>
<in-capmkt:SecuritiesAcquiredOrDisposedTransactionType contextRef="ChangeInHoldingOfSecurities001I">Buy</in-capmkt:SecuritiesAcquiredOrDisposedTransactionType>
<in-capmkt:ModeOfAcquisitionOrDisposal contextRef="ChangeInHoldingOfSecurities001I">Market Purchase</in-capmkt:ModeOfAcquisitionOrDisposal>
<in-capmkt:SecuritiesHeldPostAcquistionOrDisposalPercentageOfShareholding contextRef="ChangeInHoldingOfSecurities001I">44.21</in-capmkt:SecuritiesHeldPostAcquistionOrDisposalPercentageOfShareholding>
<in-capmkt:NameOfThePerson contextRef="ChangeInHoldingOfSecurities002I">HCL Stock Options Trust</in-capmkt:NameOfThePerson>
<in-capmkt:CategoryOfPerson contextRef="ChangeInHoldingOfSecurities002I">Other</in-capmkt:CategoryOfPerson>
<in-capmkt:SecuritiesAcquiredOrDisposedNumberOfSecurity contextRef="ChangeInHoldingOfSecurities002I">70395</in-capmkt:SecuritiesAcquiredOrDisposedNumberOfSecurity>
<in-capmkt:SecuritiesAcquiredOrDisposedTransactionType contextRef="ChangeInHoldingOfSecurities002I">Sell</in-capmkt:SecuritiesAcquiredOrDisposedTransactionType>
</xbrli:xbrl>"""

SEC_LIST = "Symbol,Series,Security Name,Band,Remarks\nNAZARA,EQ,NAZARA TECH,20,-\nRELIANCE,EQ,RELIANCE,No Band,-\nTINY,BE,TINY LTD,5,GSM STAGE - I\n"
BHAV = ("SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, LAST_PRICE, CLOSE_PRICE, AVG_PRICE, "
        "TTL_TRD_QNTY, TURNOVER_LACS, NO_OF_TRADES, DELIV_QTY, DELIV_PER\n"
        "RELIANCE, EQ, 11-Dec-2026, 1278.80, 1274.00, 1291.00, 1269.00, 1284.70, 1284.70, 1282.82, 13572546, 1, 1, 1, 48.80\n"
        "NAZARA, EQ, 11-Dec-2026, 300.00, 300, 310, 299, 305.15, 305.15, 305, 100, 1, 1, 1, 40\n"
        "TINY, BE, 11-Dec-2026, 20.00, 20, 21, 19, 20.50, 20.50, 20, 100, 1, 1, 1, 90\n")
BHAV_NOV = BHAV.replace("11-Dec-2026", "30-Nov-2026").replace("1284.70, 1284.70", "1383.40, 1383.40")


class FakeNet:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, url, timeout=25.0):
        self.calls.append(url)
        for key, body in self.routes.items():
            if key in url:
                return body if isinstance(body, bytes) else body.encode()
        raise xf.ExchangeError("HTTP 404 for " + url)


class ParseTests(unittest.TestCase):
    def test_announcement_feed(self):
        items = xf.parse_feed(ANN, "announcement")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["subject"], "Agreements (Sub-para 5-Para B)")
        self.assertEqual(items[0]["published_at"].isoformat(), "2026-12-11T19:34:37+00:00")   # 01:04:37 IST

    def test_corporate_action(self):
        i = xf.parse_feed(CA, "corporate_action")[0]
        self.assertEqual(i["company"], "Bosch Limited")
        self.assertIn("FACE VALUE SPLIT", i["subject"])
        self.assertIn("ex-date 23-Dec-2026", i["subject"])

    def test_insider_xbrl(self):
        co, rows = xf.parse_insider_xbrl(INS_XBRL, "u")
        self.assertEqual(co["symbol"], "HCLTECH")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["qty"], 101056.0)
        self.assertEqual(rows[0]["value_inr"], 122655032.0)
        self.assertEqual(rows[0]["person_category"], "Promoters")
        self.assertEqual(rows[1]["txn_type"], "Sell")

    def test_ticks(self):
        cases = {249.99: 0.01, 250: 0.05, 1000: 0.05, 1000.01: 0.10, 5000: 0.10, 5000.5: 0.50,
                 10000: 0.50, 10001: 1.00, 20000: 1.00, 20001: 5.00}
        for price, tick in cases.items():
            self.assertEqual(xf.tick_for_price(price), tick, price)

    def test_circuit_limits(self):
        self.assertEqual(xf.circuit_limits(305.15, 20, 0.05), (366.15, 244.15))
        self.assertEqual(xf.circuit_limits(20.0, 5, 0.01), (21.0, 19.0))

    def test_sec_list_and_bhav(self):
        sl = xf.parse_sec_list(SEC_LIST)
        self.assertIsNone(sl["RELIANCE"]["band"])
        self.assertEqual(sl["NAZARA"]["band"], 20.0)
        self.assertEqual(sl["TINY"]["remark"], "GSM STAGE - I")
        bh = xf.parse_bhavcopy(BHAV)
        self.assertEqual(bh["RELIANCE"]["close"], 1284.7)
        self.assertEqual(bh["RELIANCE"]["prev_close"], 1278.8)


class StoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        create_db_and_tables()

    def setUp(self):
        xf._daily_cache.clear()
        self.net = FakeNet({"Online_announcements": ANN, "Corporate_action": CA, "Financial_Results": b"<rss/>",
                            "Insider_Trading": INS_FEED, "IT_1_2": INS_XBRL,
                            "REG30": b'<x><a:NSESymbol xmlns:a="y" contextRef="c">CRYSTAL</a:NSESymbol></x>',
                            "sec_list": SEC_LIST, "sec_bhavdata_full_11122026": BHAV,
                            "sec_bhavdata_full_30112026": BHAV_NOV})
        xf.http_get = self.net

    def test_collector_stores_once(self):
        added = xf.collector.run_once()
        self.assertEqual(added["announcement"], 1)
        self.assertEqual(added["insider"], 1)
        again = xf.collector.run_once()
        self.assertEqual(sum(again.values()), 0)
        r = rx.company_filings("CRYSTAL", days=3650, category=None, limit=200)
        self.assertEqual(len(r["filings"]), 1)
        ins = rx.insider_latest(days=3650, symbol="HCLTECH", promoters=True, limit=200)["trades"]
        self.assertEqual([t["person"] for t in ins], ["Vama Sundari Investments"])

    def test_band_and_tick_endpoints(self):
        orig = xf.latest_bhavcopy
        xf.latest_bhavcopy = lambda before=None, back=10: orig(before=before or date(2026, 12, 12), back=back)
        try:
            b = rx.price_band("NAZARA")
            self.assertEqual((b["band_pct"], b["upper"], b["lower"]), (20.0, 366.15, 244.15))
            r = rx.price_band("RELIANCE")
            self.assertIsNone(r["upper"])
            self.assertIn("F&O", r["note"])
            t = rx.tick_size("RELIANCE", month="2026-12")
            self.assertEqual((t["tick"], t["ref_close"], t["ref_date"]), (0.1, 1383.4, "2026-11-30"))
        finally:
            xf.latest_bhavcopy = orig

    def test_quarters_store_and_import_wins(self):
        xf.store_quarters("TESTQ", [{"date": "2026-06-30", "revenue": 100.0, "net_profit": 10.0, "eps": None}],
                          shares_outstanding=1e7)
        q = xf.quarters("TESTQ")
        self.assertEqual(q[0]["eps"], 10.0)
        self.assertTrue(q[0]["eps_basis"].startswith("approx"))
        csv_text = ("symbol,period_end,revenue_cr,operating_profit_cr,net_profit_cr,eps,source\n"
                    "TESTQ,2026-06-30,101,20,11,10.9,NSE results filing\nTESTQ,2025-06-30,90,18,9,9.0,NSE results filing\n")
        r = main.import_quarters(csv_text)
        self.assertEqual(r["symbols"], 1)
        xf.store_quarters("TESTQ", [{"date": "2026-06-30", "revenue": 100.0, "net_profit": 10.0, "eps": None}], 1e7)
        q = xf.quarters("TESTQ")
        self.assertEqual([x["period_end"] for x in q], ["2025-06-30", "2026-06-30"])
        self.assertEqual((q[1]["eps"], q[1]["eps_basis"]), (10.9, "reported"))

    def test_admin_needs_token(self):
        with self.assertRaises(HTTPException) as cm:
            main.require_admin(None)
        self.assertEqual(cm.exception.status_code, 403)
        with self.assertRaises(HTTPException):
            main.require_admin("wrong")
        main.require_admin("adm")

    def test_import_insider_csv(self):
        csv_text = ('"SYMBOL","COMPANY","REGULATION","NAME OF THE ACQUIRER/DISPOSER","CATEGORY OF PERSON",'
                    '"TYPE OF SECURITY (PRIOR)","NO. OF SECURITY (PRIOR)","% SHAREHOLDING (PRIOR)",'
                    '"TYPE OF SECURITY (ACQUIRED/DISPLOSED)","NO. OF SECURITIES (ACQUIRED/DISPLOSED)",'
                    '"VALUE OF SECURITY (ACQUIRED/DISPLOSED)","ACQUISITION/DISPOSAL TRANSACTION TYPE",'
                    '"TYPE OF SECURITY (POST)","NO. OF SECURITY (POST)","% POST","DATE OF ALLOTMENT/ACQUISITION FROM",'
                    '"DATE OF ALLOTMENT/ACQUISITION TO","DATE OF INITMATION TO COMPANY","MODE OF ACQUISITION",'
                    '"EXCHANGE","BROADCASTE DATE AND TIME","XBRL"\n'
                    '"TITAN","Titan Company","7(2)","A Person","Promoter Group","Equity Shares","1000","0.01",'
                    '"Equity Shares","500","2000000","Buy","Equity Shares","1500","0.02","05-Dec-2026","05-Dec-2026",'
                    '"08-Dec-2026","Market Purchase","NSE","09-Dec-2026 18:00","-"\n')
        r = xf.import_insider_csv(csv_text)
        self.assertEqual(r, {"rows": 1, "new": 1})
        t = rx.insider_latest(days=3650, symbol="TITAN", promoters=False, limit=200)["trades"][0]
        self.assertEqual((t["qty"], t["value_inr"], t["txn_type"], t["after_pct"], t["trade_to"]),
                         (500.0, 2000000.0, "Buy", 0.02, "2026-12-05"))
        self.assertEqual(t["intimated_on"], "2026-12-08")


if __name__ == "__main__":
    unittest.main()
