"""Synthetic unit fixtures only. None of these records enter research results."""
import copy
import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from server import research_store as store
from server.app import app
from server.research import (engineered_features, extract_event, extract_financials,
                             point_in_time_facts, pre_context, reactions, similar)
from server.research_evaluation import (fitted_scores, leakage_audit, portfolio,
                                       purged_split, readiness, threshold_metrics)
from tools.historical_backfill import archive_records, safe_url

PROTOCOL = json.loads((Path(__file__).resolve().parents[1]/"research/protocol.json").read_text())


def event(day="2025-01-24", identifier="UNIT-SUBJECT"):
    return {"id":identifier,"company":"UNIT-TEST","symbol":"UNIT-EQ","industry":"infrastructure_EPC","kind":"win","order_value_cr":50,
            "canonical_key":identifier,"public_lower":day+"T00:00:00+05:30","public_at":day+"T23:59:59+05:30"}


def fact(metric="annual_revenue_cr", value=100, public="2024-05-07", period="2024-03-31", identifier="UNIT-FACT"):
    return {"id":identifier,"company":"UNIT-TEST","metric":metric,"value":value,"basis":"consolidated","period_end":period,
            "public_at":public+"T23:59:59+05:30","collected_at":"2026-12-09T00:00:00+05:30","source_sha256":"unit-hash"}


def bar(opening=100, close=101, volume=10000):
    return {"bar":{"open":opening,"close":close,"high":max(opening,close),"low":min(opening,close),"volume":volume}}


def snapshot(day="2025-01-01", identifier="UNIT-ROW", end="2025-01-03", label=1):
    e=event(day,identifier)
    return {"id":identifier,"event":e,"facts":{},"flags":[],"eligible_for_training":True,"pre_context":{"last_price_day":None},
            "features":{"values":[.1]*12,"missing":[]},
            "outcomes":{"1D":{"label":label,"label_is_verified":True,"excess_return_pct":1 if label else -1,"outcome_public_after":end+"T15:30:00+05:30"}}}


class FinancialTimeTests(unittest.TestCase):
    def test_future_revenue_and_later_comparatives_are_not_backdated(self):
        old=fact()
        future=fact(value=250,public="2025-05-26",period="2025-03-31",identifier="FUTURE")
        restated=fact(value=110,public="2025-05-26",identifier="LATER-RESTATEMENT")
        result=point_in_time_facts([old,future,restated],event())
        self.assertEqual(result["annual_revenue_cr"]["value"],100)
        self.assertEqual(result["annual_revenue_cr"]["collected_at"][:4],"2026")

    def test_same_day_release_is_excluded_when_announcement_time_unknown(self):
        same=fact(public="2025-01-24")
        self.assertEqual(point_in_time_facts([same],event()),{})

    def test_standalone_basis_cannot_replace_consolidated(self):
        wrong={**fact(value=700,identifier="WRONG"),"basis":"standalone"}
        self.assertEqual(point_in_time_facts([fact(),wrong],event())["annual_revenue_cr"]["value"],100)

    def test_latest_available_period_is_selected_independently_by_metric(self):
        debt_old=fact("net_debt_including_acceptances_cr",20,identifier="DEBT-OLD")
        debt_new=fact("net_debt_including_acceptances_cr",35,public="2024-11-04",period="2024-09-30",identifier="DEBT-NEW")
        values=point_in_time_facts([fact(),debt_new,debt_old],event())
        self.assertEqual(values["annual_revenue_cr"]["value"],100)
        self.assertEqual(values["net_debt_including_acceptances_cr"]["value"],35)

    def test_annual_column_is_not_quarter_margin_or_standalone(self):
        body='''<h1>Full year ended 31 March 2025</h1> Mumbai, May 26, 2025:
        Consolidated Financial Performance:
        <table><tr><th>Q4 FY25 v/s Q4 FY24</th><th>FY25 v/s FY24</th></tr>
        <tr><td>Revenue: Rs. 20 crore against Rs. 10 crore</td><td>Revenue: Rs. 100 crore against Rs. 80 crore</td></tr>
        <tr><td>EBITDA Margin (Y-o-Y): 7.8%</td><td>EBITDA Margin: 7.0%</td></tr>
        <tr><td>EBITDA Margin (Q-o-Q): 7.8%</td><td></td></tr></table>
        Standalone Financial Performance: Revenue: Rs. 500 crore
        Net Debt including Acceptances stand at Rs. 30 Cr
        Order Book: YTD Order Book of Rs. 200 crore; Additionally L1 of Rs. 90 crore'''
        source={"content":body.encode(),"content_type":"text/html","id":"UNIT-SOURCE","sha256":"unit-hash","url":"https://www.kecrpg.com/unit-fixture","metadata":{"company":"UNIT-TEST"}}
        values={f["metric"]:f["value"] for f in extract_financials(source,"2026-12-09T00:00:00+05:30")}
        self.assertEqual(values["annual_revenue_cr"],100)
        self.assertEqual(values["annual_ebitda_margin_pct"],7)
        self.assertEqual(values["net_debt_including_acceptances_cr"],30)
        self.assertEqual(values["order_book_excluding_L1_cr"],200)

    def test_interactions_do_not_invent_pricing_in_or_labels(self):
        facts={f["metric"]:f for f in [fact(),fact("net_debt_including_acceptances_cr",20),fact("annual_ebitda_margin_pct",7),fact("order_book_excluding_L1_cr",200)]}
        result=engineered_features(event(),facts,{"rally_20d_pct":40,"median_turnover_proxy_inr":1e7})
        values=dict(zip(result["names"],result["values"]))
        self.assertAlmostEqual(values["materiality_x_debt_x_rally"],.5*.2*.4)
        self.assertIsNone(result["priced_in"])
        self.assertNotIn("label",result)


class MeasurementTests(unittest.TestCase):
    def setup_prices(self):
        days=["2025-01-24","2025-01-27","2025-01-28","2025-01-29"]
        series={"UNIT-EQ":{d:bar(100,104) for d in days},"Nifty 50":{d:bar(200,202,0) for d in days},"Nifty Infra":{d:bar(300,306,0) for d in days}}
        return series

    def test_after_friday_date_uses_monday_open_then_tuesday_close(self):
        result=reactions(event(),self.setup_prices(),PROTOCOL)["1D"]
        self.assertEqual((result["entry_day"],result["exit_day"]),("2025-01-27","2025-01-28"))
        self.assertAlmostEqual(result["excess_return_pct"],2.5)
        self.assertFalse(result["label_is_verified"])
        self.assertEqual(result["status"],"provisional_unadjusted")

    def test_missing_benchmark_bar_stays_pending(self):
        prices=self.setup_prices();del prices["Nifty Infra"]["2025-01-28"]
        result=reactions(event(),prices,PROTOCOL)["1D"]
        self.assertEqual(result["status"],"pending")
        self.assertEqual(result["reason"],"missing_aligned_daily_bars")

    def test_missing_market_session_is_not_silently_removed_from_calendar(self):
        prices=self.setup_prices();del prices["Nifty 50"]["2025-01-27"]
        result=reactions(event(),prices,PROTOCOL)["1D"]
        self.assertEqual(result["status"],"pending")
        self.assertIn(("Nifty 50","2025-01-27"),result["missing"])

    def test_zero_stock_volume_stays_pending_but_zero_index_volume_is_supported(self):
        prices=self.setup_prices();prices["UNIT-EQ"]["2025-01-27"]["bar"]["volume"]=0
        self.assertEqual(reactions(event(),prices,PROTOCOL)["1D"]["reason"],"zero_volume_stock_bar")

    def test_long_horizon_is_not_shortened_to_cached_end(self):
        result=reactions(event(),self.setup_prices(),PROTOCOL)["60D"]
        self.assertEqual(result["reason"],"exit_not_cached")

    def test_pre_rally_ignores_event_day_and_later_price(self):
        days=[(date(2025,1,1)+timedelta(days=i)).isoformat() for i in range(30)]
        stock={d:bar(100,100+i) for i,d in enumerate(days)}
        e=event("2025-01-24")
        first=pre_context(e,stock,days)
        stock["2025-01-24"]=bar(100,10000)
        second=pre_context(e,stock,days)
        self.assertEqual(first,second)
        self.assertEqual(first["last_price_day"],"2025-01-23")

    def test_overwritten_pdf_subject_amount_is_flagged(self):
        source={"id":"UNIT-SOURCE","sha256":"unit-hash","url":"https://www.kecrpg.com/unit.pdf","content":b"UNIT-FAKE-PDF","content_type":"application/pdf",
                "metadata":{"company":"UNIT-TEST","symbol":"UNIT-EQ","archive_record":{"stockExchangeId":1,"title":"Wins new orders Rs. 100 crore","publishDate":"2025-01-24"}}}
        body="KEC INTERNATIONAL LTD. October 24, 2026 Sub: Press Release new orders worth Rs. 900 crore secured"
        with patch("server.research.text",return_value=(body,[body])):
            result=extract_event(source,"2026-12-09T00:00:00+05:30")
        self.assertIn("pdf_amount_mismatch",result["flags"])
        self.assertIn("archive_pdf_date_disagreement",result["flags"])


class EvaluationTests(unittest.TestCase):
    def test_retrieval_excludes_future_labels_self_and_defaults_to_verified(self):
        subject=snapshot("2025-03-01","SUBJECT","2025-03-03")
        past=snapshot("2025-01-01","PAST","2025-01-03")
        future_label=snapshot("2025-02-28","FUTURE-LABEL","2025-03-03")
        provisional=snapshot("2025-01-02","PROVISIONAL","2025-01-04");provisional["eligible_for_training"]=False
        found=similar([subject,past,future_label,provisional],subject)
        self.assertEqual([r["id"] for r in found],["PAST"])
        self.assertEqual(len(similar([past,provisional],subject,verified_only=False)),2)

    def test_chronological_partitions_purge_cross_boundary_labels(self):
        rows=[snapshot((date(2025,1,1)+timedelta(days=i)).isoformat(),f"UNIT-{i}",(date(2025,1,1)+timedelta(days=i+3)).isoformat(),i%2) for i in range(25)]
        groups=purged_split(rows,PROTOCOL)
        self.assertTrue(groups["purged"])
        self.assertTrue(all(r["outcomes"]["1D"]["outcome_public_after"][:10]<groups["boundaries"]["calibration_day"] for r in groups["train"]))
        self.assertTrue(all(r["outcomes"]["1D"]["outcome_public_after"][:10]<groups["boundaries"]["test_day"] for r in groups["calibration"]))

    def test_audit_detects_future_financial_and_price_inputs(self):
        row=snapshot("2025-01-24",end="2025-01-28")
        f=fact(public="2025-05-26")
        row["facts"]={f["metric"]:f};row["pre_context"]["last_price_day"]="2025-01-24"
        checks=leakage_audit([row],[f],{"unit-hash"})
        self.assertEqual(checks["mechanical_status"],"fail")
        self.assertIn("future_financial",[r["check"] for r in checks["detected_violations"]])

    def test_empty_threshold_metrics_remain_undefined(self):
        result=threshold_metrics([],[],PROTOCOL,{})
        self.assertTrue(all(r["coverage"] is None and r["directional_accuracy"] is None for r in result))
        self.assertIsNone(result[0]["cost_scenarios"][0]["max_drawdown_pct"])
        self.assertTrue(readiness([],PROTOCOL)[2])

    def test_portfolio_uses_stock_profit_and_daily_drawdown_without_reusing_capital(self):
        first=snapshot();second=snapshot(identifier="OVERLAP")
        for row in [first,second]:
            row["outcomes"]["1D"].update({"entry_day":"2025-01-01","exit_day":"2025-01-02","prices":{"UNIT-EQ":{"entry_open":100}}})
        prices={"UNIT-EQ":{"2025-01-01":bar(100,90),"2025-01-02":bar(90,110)}}
        result=portfolio([first,second],prices,0)
        self.assertEqual(result["trades"],1)
        self.assertEqual(result["overlap_skipped"],1)
        self.assertAlmostEqual(result["total_return_pct"],10)
        self.assertAlmostEqual(result["max_drawdown_pct"],-10)
        self.assertLess(portfolio([first],prices,100)["total_return_pct"],10)

    def test_logistic_calibration_path_returns_finite_probabilities_on_unit_fixtures(self):
        groups=[]
        for size in [8,6,4]:
            rows=[]
            for i in range(size):
                row=snapshot(identifier=f"UNIT-{size}-{i}",label=i%2)
                row["features"]["values"]=[float(i%2),i/10]
                rows.append(row)
            groups.append(rows)
        raw,calibrated=fitted_scores("logistic_interactions",*groups)
        self.assertEqual(len(calibrated),4)
        self.assertTrue(all(0<p<1 for p in raw+calibrated))


class StorageAndAPITests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.path=Path(self.folder.name)/"research.sqlite3"
        store.initialize(self.path)

    def tearDown(self):
        self.folder.cleanup()

    def test_sources_are_content_addressed_idempotent_and_cannot_silently_change(self):
        a=store.source(self.path,"UNIT-SOURCE","filing","https://www.kecrpg.com/unit.pdf",b"unit original",{})
        b=store.source(self.path,"UNIT-SOURCE","filing","https://www.kecrpg.com/unit.pdf",b"unit original",{})
        self.assertEqual(a,b)
        self.assertEqual(store.statistics(self.path)["sources"],1)
        with self.assertRaises(ValueError):
            store.source(self.path,"UNIT-SOURCE","filing","https://www.kecrpg.com/unit.pdf",b"different unit version",{})

    def test_archive_shape_change_and_nonofficial_urls_fail_closed(self):
        with self.assertRaises(ValueError):archive_records(b"<html>unknown format</html>")
        for url in ["http://www.kecrpg.com/file.pdf","https://example.com/file.pdf","https://user@www.kecrpg.com/file.pdf","https://www.kecrpg.com:443/file.pdf"]:
            with self.assertRaises(ValueError):safe_url(url)

    def test_research_routes_are_read_only_and_do_not_start_collector(self):
        with patch.dict(os.environ,SIGNALDESK_DEMO="1",SIGNALDESK_PAPER_FIXTURES="0",SIGNALDESK_ENGINE="0",SIGNALDESK_ENV_FILE=str(Path(self.folder.name)/"missing.env"),SIGNALDESK_DB=str(Path(self.folder.name)/"demo.sqlite3"),SIGNALDESK_RESEARCH_DB=str(self.path)):
            with TestClient(app) as client:
                result=client.get("/api/research/status").json()
                self.assertTrue(result["paper_mode"])
                self.assertFalse(result["prediction_deployed"])
                self.assertEqual(client.get("/api/research/events").json()["events"],[])
                self.assertEqual(client.get("/api/research/events?limit=99999").status_code,422)
                self.assertEqual(client.post("/api/research/events",json={}).status_code,405)
                self.assertIsNone(app.state.engine)


if __name__=="__main__":unittest.main()
