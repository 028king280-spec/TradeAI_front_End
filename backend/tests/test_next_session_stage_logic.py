import pytest
from datetime import datetime, date, time
from app.data.market_calendar import MarketCalendar, IST_ZONE
from app.options.next_session_engine import evaluate_next_session_recommendation


class TestMarketCalendarDeterministic:
    def test_trading_days_and_weekends(self):
        # 2026-11-25 is Wednesday (trading day)
        wed = datetime(2026, 11, 25, 10, 0, tzinfo=IST_ZONE)
        assert MarketCalendar.is_trading_day(wed) is True

        # 2026-11-28 is Saturday
        sat = datetime(2026, 11, 28, 10, 0, tzinfo=IST_ZONE)
        assert MarketCalendar.is_trading_day(sat) is False

        # 2026-11-29 is Sunday
        sun = datetime(2026, 11, 29, 10, 0, tzinfo=IST_ZONE)
        assert MarketCalendar.is_trading_day(sun) is False

    def test_nse_holidays(self):
        # 2026-01-26 is Republic Day (holiday)
        rep_day = date(2026, 1, 26)
        assert MarketCalendar.is_trading_day(rep_day) is False

        # 2026-11-24 is Gurunanak Jayanti (holiday)
        guru_day = date(2026, 11, 24)
        assert MarketCalendar.is_trading_day(guru_day) is False

    def test_target_trading_session_separation(self):
        # On Wednesday at 09:00 AM (pre-market): target is today (is_current=True)
        pre_market = datetime(2026, 11, 25, 9, 0, tzinfo=IST_ZONE)
        target, is_curr = MarketCalendar.get_target_trading_session(pre_market)
        assert target == date(2026, 11, 25)
        assert is_curr is True

        # On Wednesday at 11:30 AM (intraday): target is today (is_current=True)
        intraday = datetime(2026, 11, 25, 11, 30, tzinfo=IST_ZONE)
        target, is_curr = MarketCalendar.get_target_trading_session(intraday)
        assert target == date(2026, 11, 25)
        assert is_curr is True

        # On Wednesday at 16:00 PM (post-market / EOD): target is Thursday (is_current=False)
        post_market = datetime(2026, 11, 25, 16, 0, tzinfo=IST_ZONE)
        target, is_curr = MarketCalendar.get_target_trading_session(post_market)
        assert target == date(2026, 11, 26)
        assert is_curr is False

        # On Friday at 16:00 PM: target is next Monday
        friday_eod = datetime(2026, 11, 27, 16, 0, tzinfo=IST_ZONE)
        target, is_curr = MarketCalendar.get_target_trading_session(friday_eod)
        assert target == date(2026, 11, 30)
        assert is_curr is False

        # On Saturday at 12:00 PM: target is next Monday
        sat_noon = datetime(2026, 11, 28, 12, 0, tzinfo=IST_ZONE)
        target, is_curr = MarketCalendar.get_target_trading_session(sat_noon)
        assert target == date(2026, 11, 30)
        assert is_curr is False

    def test_previous_trading_sessions_warmup(self):
        # From Wednesday 2026-11-25: previous session is Monday 2026-11-23 (since Tuesday 2026-11-24 is holiday)
        wed = datetime(2026, 11, 25, 10, 0, tzinfo=IST_ZONE)
        prev_1 = MarketCalendar.get_previous_trading_sessions(1, wed)
        assert len(prev_1) == 1
        assert prev_1[0] == date(2026, 11, 23)

        # 3 previous sessions: Friday 20 Nov, Monday 23 Nov, [Tuesday 24 is holiday]
        prev_3 = MarketCalendar.get_previous_trading_sessions(3, wed)
        assert len(prev_3) == 3
        assert prev_3 == [date(2026, 11, 19), date(2026, 11, 20), date(2026, 11, 23)]


class TestNextSessionStageLogic:
    def _sample_strikes(self, atm_strike: float = 24000.0):
        return [
            {
                "strike": atm_strike,
                "ce": {
                    "contractSymbol": f"NIFTY{int(atm_strike)}CE",
                    "instrumentToken": "12345",
                    "expiry": "26NOV2026",
                    "ltp": 150.0,
                    "bid": 149.0,
                    "ask": 151.0,
                    "oi": 150000,
                    "iv": 14.5,
                    "dataStatus": "LIVE",
                },
                "pe": {
                    "contractSymbol": f"NIFTY{int(atm_strike)}PE",
                    "instrumentToken": "12346",
                    "expiry": "26NOV2026",
                    "ltp": 140.0,
                    "bid": 139.0,
                    "ask": 141.0,
                    "oi": 180000,
                    "iv": 14.8,
                    "dataStatus": "LIVE",
                },
            }
        ]

    def test_pre_market_stage_1(self, monkeypatch):
        # Simulate pre-market (08:30 AM IST on trading day)
        fake_now = datetime(2026, 11, 25, 8, 30, tzinfo=IST_ZONE)
        monkeypatch.setattr(MarketCalendar, "now_ist", lambda: fake_now)

        rec = evaluate_next_session_recommendation(
            symbol="NIFTY",
            underlying_ltp=24000.0,
            sentiment="BULLISH",
            sentiment_score=75,
            strikes_data=self._sample_strikes(24000.0),
            atr_14=120.0,
            daily_high=24100.0,
            daily_low=23900.0,
            daily_close=23950.0,
            daily_open=23920.0,
            vix_value=13.5,
        )

        assert rec["stage"] == "STAGE_1_PRE_MARKET"
        assert "BEFORE MARKET OPEN" in rec["stageLabel"]
        assert rec["targetSessionDate"] == "Wednesday, 25 Nov 2026"
        assert rec["isLiveMarket"] is False

    def test_market_open_awaiting_candle_confirmation(self, monkeypatch):
        # Simulate market open at 09:17 AM (before 09:20 opening 5m candle close)
        fake_now = datetime(2026, 11, 25, 9, 17, tzinfo=IST_ZONE)
        monkeypatch.setattr(MarketCalendar, "now_ist", lambda: fake_now)

        rec = evaluate_next_session_recommendation(
            symbol="NIFTY",
            underlying_ltp=24000.0,
            sentiment="BULLISH",
            sentiment_score=75,
            strikes_data=self._sample_strikes(24000.0),
            atr_14=120.0,
            daily_high=24100.0,
            daily_low=23900.0,
            daily_close=23950.0,
            daily_open=23920.0,
            vix_value=13.5,
        )

        # Must NOT be marked Stage 2 yet because 5m candle has not closed!
        assert rec["stage"] == "STAGE_1_PRE_MARKET"
        assert "AWAITING 5-MIN" in rec["stageLabel"]
        assert rec["isLiveMarket"] is True
        assert rec["hasCompletedOpeningCandle"] is False

    def test_live_confirmed_stage_2(self, monkeypatch):
        # Simulate market open at 09:25 AM (after 09:20, live verified quotes)
        fake_now = datetime(2026, 11, 25, 9, 25, tzinfo=IST_ZONE)
        monkeypatch.setattr(MarketCalendar, "now_ist", lambda: fake_now)

        rec = evaluate_next_session_recommendation(
            symbol="NIFTY",
            underlying_ltp=24050.0,
            sentiment="BULLISH",
            sentiment_score=75,
            strikes_data=self._sample_strikes(24050.0),
            atr_14=120.0,
            daily_high=24100.0,
            daily_low=23900.0,
            daily_close=23950.0,
            daily_open=23920.0,
            live_open_price=23980.0,
            vix_value=13.5,
        )

        assert rec["stage"] == "STAGE_2_LIVE_CONFIRMED"
        assert "LIVE CONFIRMATION" in rec["stageLabel"]
        assert rec["hasQualifiedRecommendation"] is True
        assert rec["decision"] == "BUY CE"
        assert rec["isLiveMarket"] is True
        assert rec["hasCompletedOpeningCandle"] is True

    def test_governance_locked_sensex_never_stage_2(self, monkeypatch):
        # Simulate live market for SENSEX
        fake_now = datetime(2026, 11, 25, 10, 0, tzinfo=IST_ZONE)
        monkeypatch.setattr(MarketCalendar, "now_ist", lambda: fake_now)

        rec = evaluate_next_session_recommendation(
            symbol="SENSEX",
            underlying_ltp=80000.0,
            sentiment="BULLISH",
            sentiment_score=75,
            strikes_data=self._sample_strikes(80000.0),
            atr_14=400.0,
            daily_high=80500.0,
            daily_low=79800.0,
            daily_close=79900.0,
            daily_open=79950.0,
            vix_value=13.5,
        )

        assert rec["hasQualifiedRecommendation"] is False
        assert rec["decision"] == "NO TRADE"
        assert rec["stage"] == "STAGE_1_PRE_MARKET"
        assert any("GOVERNANCE_LOCK" in r for r in rec["reasonsForNoTrade"])
