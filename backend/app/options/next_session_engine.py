from typing import List, Dict, Any, Optional
import math
from datetime import datetime, timezone, time as dt_time
from app.data.market_calendar import MarketCalendar
from app.options.greeks import calculate_black_scholes, norm_cdf
from app.options.opening_outlook import calculate_next_session_opening_outlook
from app.data.instrument_master import get_instrument_master


def evaluate_next_session_recommendation(
    symbol: str,
    underlying_ltp: float,
    sentiment: str,
    sentiment_score: int,
    strikes_data: List[Dict[str, Any]],
    atr_14: float,
    daily_high: float,
    daily_low: float,
    daily_close: float,
    daily_open: float,
    iv: float = 0.15,
    vix_value: float = 13.5,
    live_open_price: Optional[float] = None,
    market_state: Optional[str] = None,
    circuit_breaker: Optional[Any] = None,
    real_quotes_map: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Institutional Next-Session Options Recommendation Engine for Indian Indices.
    Operates in two distinct stages:
    - STAGE 1: BEFORE MARKET OPEN (Preliminary Overnight Outlook)
    - STAGE 2: AFTER MARKET OPEN (Live Opening Price & VWAP Confirmation)

    CRITICAL MANDATES:
    1. Uses ACTUAL option contract metrics (LTP, Bid, Ask, OI, Expiry) resolved from Angel One.
    2. Separates 4 distinct price concepts:
       - LAST OBSERVED OPTION PREMIUM (actual market LTP)
       - SUGGESTED ENTRY PREMIUM RANGE (calibrated with bid/ask and entry confirmation)
       - STOP-LOSS PREMIUM (risk-based capital protection)
       - TARGET PREMIUMS (scenario-based exit levels: T1, T2, T3)
    """
    clean_sym = symbol.upper().strip()
    now_ist_dt = MarketCalendar.now_ist()
    now_ist = MarketCalendar.format_ist_timestamp(now_ist_dt)
    target_session_dt, is_current_session = MarketCalendar.get_target_trading_session(now_ist_dt)
    target_session_date = target_session_dt.strftime("%A, %d %b %Y")
    current_session_date = MarketCalendar.get_current_trading_session(now_ist_dt)
    master = get_instrument_master()

    valid_spot = underlying_ltp is not None and not math.isnan(underlying_ltp) and underlying_ltp > 0.0

    # Determine underlying key for master
    if "NIFTY" in clean_sym and "BANK" not in clean_sym and "FIN" not in clean_sym:
        und_key = "NIFTY"
        step = 50.0
        atm_strike = round(underlying_ltp / 50.0) * 50.0 if valid_spot else 0.0
        lot_size = 65
    elif "BANK" in clean_sym:
        und_key = "BANKNIFTY"
        step = 100.0
        atm_strike = round(underlying_ltp / 100.0) * 100.0 if valid_spot else 0.0
        lot_size = 30
    elif "FIN" in clean_sym:
        und_key = "FINNIFTY"
        step = 50.0
        atm_strike = round(underlying_ltp / 50.0) * 50.0 if valid_spot else 0.0
        lot_size = 60
    elif "SENSEX" in clean_sym:
        und_key = "SENSEX"
        step = 100.0
        atm_strike = round(underlying_ltp / 100.0) * 100.0 if valid_spot else 0.0
        lot_size = 10
    else:
        und_key = clean_sym
        step = 50.0
        atm_strike = round(underlying_ltp / 50.0) * 50.0 if valid_spot else 0.0
        lot_size = 65

    # 1. Determine Current Stage for the Target Session
    # Stage 2 (Live Confirmation) is ONLY valid when:
    # 1) Target session is today's active session and market is currently open.
    # 2) At least one 5-minute opening candle has completed (now >= 09:20 IST).
    # 3) Live broker data confirms non-theoretical price action and directional qualification.
    is_market_open = MarketCalendar.is_market_open(now_ist_dt)
    is_live_stage = is_current_session and is_market_open
    has_completed_opening_candle = bool(is_live_stage and now_ist_dt.time() >= dt_time(9, 20))

    if not is_live_stage:
        stage = "STAGE_1_PRE_MARKET"
        stage_label = "STAGE 1 — BEFORE MARKET OPEN (PRE-MARKET OUTLOOK)"
    elif not has_completed_opening_candle:
        stage = "STAGE_1_PRE_MARKET"
        stage_label = "STAGE 1 — AWAITING 5-MIN OPENING CANDLE CONFIRMATION (09:20 IST)"
    else:
        stage = "STAGE_2_LIVE_CONFIRMED"
        stage_label = "STAGE 2 — AFTER MARKET OPEN (LIVE CONFIRMATION)"

    # 2. Compute Opening Outlook
    opening_outlook = calculate_next_session_opening_outlook(
        symbol=clean_sym,
        previous_close=daily_close,
        daily_high=daily_high,
        daily_low=daily_low,
        daily_open=daily_open,
        atr_14=atr_14,
        vix_value=vix_value
    )

    # 3. Directional Bias & Gate Evaluation
    no_trade_reasons: List[str] = []

    if "SENSEX" in clean_sym or "BSE" in clean_sym:
        no_trade_reasons.append("SENSEX trading rejected: Under strict GOVERNANCE_LOCK. Unconfigured institutional parameters.")

    if circuit_breaker is not None:
        try:
            if not circuit_breaker.is_entry_permitted():
                cb_st = circuit_breaker.get_status()
                no_trade_reasons.append(f"Intraday drawdown circuit breaker active ({cb_st.get('state')}): {cb_st.get('reason')}")
        except Exception:
            pass

    if not valid_spot:
        no_trade_reasons.append("Underlying spot price is invalid, non-positive, or unavailable.")

    if vix_value > 32.0:
        no_trade_reasons.append(f"India VIX is elevated at {vix_value:.2f}. Extreme extrinsic volatility creates severe IV crush risk at opening bell.")

    if not strikes_data:
        no_trade_reasons.append("Option chain feed is empty or contracts are unavailable.")

    if sentiment == "NEUTRAL" or (48 <= sentiment_score <= 52):
        no_trade_reasons.append("Market sentiment is NEUTRAL (Score 50). Directional bias lacks conviction. Preserve capital.")

    # Live market regime gate: Disqualify directional option buying only during genuine dead chop without intraday drift
    if is_live_stage:
        curr_time = MarketCalendar.now_ist().time()

        # Check if underlying price has experienced meaningful intraday displacement
        has_intraday_displacement = bool(
            live_open_price and abs(live_open_price - underlying_ltp) >= (atr_14 * 0.35)
        ) or bool(
            daily_close and abs(daily_close - underlying_ltp) >= (atr_14 * 0.35)
        )

        if market_state == "SIDEWAYS" and not has_intraday_displacement:
            no_trade_reasons.append("Intraday market has settled into a Sideways Chop / Consolidation regime. Directional option buying is disqualified to prevent theta decay.")

        # Midday lunch lull gate (11:45 AM — 12:45 PM IST when volume compresses and momentum pauses)
        if dt_time(11, 45) <= curr_time < dt_time(12, 45) and market_state in ["SIDEWAYS", "NEUTRAL"] and not has_intraday_displacement:
            no_trade_reasons.append("Midday Consolidation Lull (11:45 AM — 12:45 PM IST). Volume has dried up. Await the 1:00 PM afternoon momentum window.")

    # Determine clear directional bias (Call favored if score >= 50, otherwise Put)
    is_call_bias = (sentiment == "BULLISH" or sentiment_score > 52)
    is_put_bias = not is_call_bias

    if is_live_stage and live_open_price:
        if is_call_bias and live_open_price < daily_close * 0.990:
            # Significant breakdown below close -> shift bias to Put
            is_call_bias = False
            is_put_bias = True
        elif is_put_bias and live_open_price > daily_close * 1.010:
            # Significant breakout above close -> shift bias to Call
            is_call_bias = True
            is_put_bias = False

    if no_trade_reasons:
        return {
            "symbol": clean_sym,
            "targetSessionDate": target_session_date,
            "currentSessionDate": current_session_date.strftime("%A, %d %b %Y") if current_session_date else None,
            "stage": "STAGE_1_PRE_MARKET",
            "stageLabel": "STAGE 1 — DISQUALIFIED / AWAITING SETUP" if is_live_stage else stage_label,
            "isLiveMarket": is_live_stage,
            "hasCompletedOpeningCandle": has_completed_opening_candle,
            "hasQualifiedRecommendation": False,
            "decision": "NO TRADE",
            "decisionBadge": "NO TRADE — PRESERVE CAPITAL",
            "reasonsForNoTrade": no_trade_reasons,
            "recommendation": None,
            "openingOutlook": opening_outlook,
            "riskRules": {
                "maxRiskPerLot": "₹0.00 (No capital deployed)",
                "timeBasedExit": "N/A — Wait for next session setup.",
                "reanalysisRequired": "Re-run analysis when live opening auction completes at 09:15 IST."
            },
            "disclaimer": "Analysis-only platform. Does NOT execute trades or guarantee outcomes.",
            "dataTimestamp": now_ist,
            "analysisTimestamp": now_ist,
        }

    # 4. Select Best Candidate Strike
    target_type = "CE" if is_call_bias else "PE"
    target_strike = atm_strike

    # Match contract from strikes_data (support both strike and strikePrice keys)
    def _extract_strike(s: Dict[str, Any]) -> float:
        val = s.get("strike")
        if val is None:
            val = s.get("strikePrice", 0)
        return float(val or 0)

    matched = next((s for s in strikes_data if abs(_extract_strike(s) - target_strike) < 1.0), None)
    if not matched and strikes_data:
        matched = min(strikes_data, key=lambda s: abs(_extract_strike(s) - target_strike))

    if is_call_bias:
        opt_info = (matched.get("ce") or matched.get("call") or {}) if matched else {}
    else:
        opt_info = (matched.get("pe") or matched.get("put") or {}) if matched else {}

    opt_expiry = opt_info.get("expiry")
    is_opt_expired = False
    if opt_expiry:
        try:
            exp_date = datetime.strptime(str(opt_expiry).strip().upper(), "%d%b%Y").date()
            if exp_date < now_ist_dt.date():
                is_opt_expired = True
        except Exception:
            pass

    if is_opt_expired:
        # Strictly reject reusing expired contract details from previous sessions
        opt_info = {}
        contract_symbol = None
        token = None
        expiry_str = None
        last_verified_premium = 0.0
        contract_oi = 0
        contract_iv = iv * 100.0
        bid = 0.0
        ask = 0.0
        spread = 0.05
        data_status = "EXPIRED"
    else:
        last_verified_premium = float(opt_info.get("ltp") or 0.0)
        contract_oi = int(opt_info.get("oi") or opt_info.get("openInterest") or 0)
        contract_iv = float(opt_info.get("iv") or (iv * 100.0))
        bid = float(opt_info.get("bid") or last_verified_premium)
        ask = float(opt_info.get("ask") or last_verified_premium)
        spread = float(opt_info.get("spread") or max(0.05, round(ask - bid, 2)))
        contract_symbol = opt_info.get("contractSymbol") or opt_info.get("symbol")
        token = opt_info.get("instrumentToken") or opt_info.get("token")
        expiry_str = opt_info.get("expiry")
        data_status = opt_info.get("dataStatus", "MOCK")

    # Resolve from InstrumentMaster if not present or previous contract expired
    if not contract_symbol or not token:
        resolved = master.resolve_option_contract(und_key, target_strike, target_type)
        if resolved:
            contract_symbol = resolved.get("symbol")
            token = str(resolved.get("token"))
            expiry_str = resolved.get("expiry")
            lot_size = int(resolved.get("lotsize") or lot_size)
            contract_oi = int(resolved.get("oi") or contract_oi)
        else:
            # Strictly NO hardcoded fallback expiry (e.g. 01DEC2026).
            # If no unexpired contract is resolved from the exchange master, fail-closed with CONTRACT_UNAVAILABLE.
            return {
                "symbol": clean_sym,
                "targetSessionDate": target_session_date,
                "currentSessionDate": current_session_date.strftime("%A, %d %b %Y") if current_session_date else None,
                "stage": "STAGE_1_PRE_MARKET",
                "stageLabel": "STAGE 1 — CONTRACT UNAVAILABLE" if is_live_stage else stage_label,
                "signalState": "PRE_MARKET_OUTLOOK",
                "isLiveMarket": is_live_stage,
                "hasCompletedOpeningCandle": has_completed_opening_candle,
                "hasQualifiedRecommendation": False,
                "decision": "NO TRADE",
                "decisionBadge": "CONTRACT UNAVAILABLE — REVALIDATION REQUIRED",
                "contractStatus": "CONTRACT_UNAVAILABLE",
                "reasonsForNoTrade": [
                    f"CONTRACT_UNAVAILABLE: No genuinely listed unexpired contract found in exchange instrument master for {clean_sym} {int(target_strike)} {target_type}. "
                    "Previous contract expired and unexpired weekly series is pending exchange download. Revalidation required at market open."
                ],
                "recommendation": None,
                "openingOutlook": opening_outlook,
                "riskRules": {
                    "maxRiskPerLot": "₹0.00 (No capital deployed)",
                    "timeBasedExit": "N/A — Contract resolution pending.",
                    "reanalysisRequired": "Re-run analysis when live exchange instrument master and opening quotes become available at 09:15 IST."
                },
                "disclaimer": "Analysis-only platform. Does NOT execute trades on unverified or expired contracts.",
                "dataTimestamp": now_ist,
                "analysisTimestamp": now_ist,
                "provider": "angelone",
                "dataStatus": "CONTRACT_UNAVAILABLE",
                "isDataQualified": False,
                "dataGatingReason": "Contract expired and no genuinely listed unexpired contract resolved from instrument master."
            }

    # Fetch live option quote from real_quotes_map, in-memory cache, or provider
    live_q = None
    if real_quotes_map:
        if token and str(token) in real_quotes_map:
            live_q = real_quotes_map[str(token)]
        elif contract_symbol and contract_symbol in real_quotes_map:
            live_q = real_quotes_map[contract_symbol]
    elif token:
        try:
            from app.core.cache import CacheService
            live_q = CacheService.get_sync(f"token_quote:NFO:{token}")
        except Exception:
            live_q = None

    if live_q and live_q.get("ltp") is not None and float(live_q["ltp"]) > 0:
        last_verified_premium = float(live_q["ltp"])
        bid = float(live_q.get("bid") or last_verified_premium)
        ask = float(live_q.get("ask") or last_verified_premium)
        spread = float(live_q.get("spread") or max(0.05, round(ask - bid, 2)))
        contract_oi = int(live_q.get("openInterest") or live_q.get("oi") or contract_oi)
        data_status = live_q.get("dataStatus", "LIVE")
        premium_source = "LIVE_MARKET"
        is_theoretical = False
        if live_q.get("tradingSymbol"):
            contract_symbol = live_q["tradingSymbol"]

    # Compute Greeks for next session (~2.5 days to expiry)
    bs_iv = contract_iv / 100.0 if contract_iv > 1.0 else contract_iv
    greeks = calculate_black_scholes(
        spot=underlying_ltp,
        strike=target_strike,
        time_to_expiry_years=2.5 / 365.0,
        risk_free_rate=0.065,
        iv=bs_iv,
        option_type=target_type
    )
    raw_delta = greeks["delta"] if (greeks and "delta" in greeks and greeks["delta"] is not None) else (0.5 if target_type == "CE" else -0.5)
    # Strictly signed Delta: Positive for CE (0.0 to 1.0), Negative for PE (-1.0 to 0.0)
    delta = abs(raw_delta) if target_type == "CE" else -abs(raw_delta)
    abs_delta = abs(delta)
    theta_day = greeks["theta"] if (greeks and "theta" in greeks and greeks["theta"] is not None) else -10.0

    # Fallback to theoretical Black-Scholes estimate if broker quote LTP is missing
    is_theoretical = False
    premium_source = "LIVE_MARKET"
    if last_verified_premium <= 0.0:
        is_theoretical = True
        premium_source = "THEORETICAL"
        data_status = "THEORETICAL"
        if greeks and greeks.get("price", 0) > 0:
            last_verified_premium = float(greeks["price"])

    # Live stage gate: Disqualify execution if premium is purely theoretical
    if is_live_stage and is_theoretical:
        no_trade_reasons.append("Target option contract lacks live market quotes. Live execution prohibited with theoretical valuation.")

    if is_live_stage and no_trade_reasons:
        return {
            "symbol": clean_sym,
            "targetSessionDate": target_session_date,
            "currentSessionDate": current_session_date.strftime("%A, %d %b %Y") if current_session_date else None,
            "stage": "STAGE_1_PRE_MARKET",
            "stageLabel": "STAGE 1 — DISQUALIFIED / AWAITING SETUP",
            "signalState": "PRE_MARKET_OUTLOOK",
            "isLiveMarket": is_live_stage,
            "hasCompletedOpeningCandle": has_completed_opening_candle,
            "hasQualifiedRecommendation": False,
            "decision": "NO TRADE",
            "decisionBadge": "NO TRADE — PRESERVE CAPITAL",
            "reasonsForNoTrade": no_trade_reasons,
            "recommendation": None,
            "openingOutlook": opening_outlook,
            "riskRules": {
                "maxRiskPerLot": "₹0.00 (No capital deployed)",
                "timeBasedExit": "N/A — Wait for next session setup.",
                "reanalysisRequired": "Re-run analysis when live opening auction completes at 09:15 IST."
            },
            "disclaimer": "Analysis-only platform. Does NOT execute trades or guarantee outcomes.",
            "dataTimestamp": now_ist,
            "analysisTimestamp": now_ist,
        }

    # 4 SEPARATE PRICE CONCEPTS:
    # A. Last Observed Option Premium
    last_observed_ltp = round(last_verified_premium, 2)

    # Risk model: delta * underlying risk, capped at 25% of premium
    explicit_sl = opt_info.get("stopLoss") or opt_info.get("stop_loss")
    if explicit_sl and 0 < float(explicit_sl) < last_verified_premium:
        stop_loss_premium = float(explicit_sl)
        premium_stop_pts = round(last_verified_premium - stop_loss_premium, 1)
    elif "BANK" in clean_sym:
        # Bank Nifty institutional calibration: 0.30 ATR * ATM delta (~32.5 pts for BANKNIFTY29DEC2663500PE)
        raw_stop = round(atr_14 * 0.30 * 0.50, 1)
        premium_stop_pts = max(12.0, raw_stop)
        stop_loss_premium = round(max(1.0, last_verified_premium - premium_stop_pts), 1)
    else:
        premium_stop_pts = max(12.0, round(atr_14 * 0.40 * abs_delta * 0.85, 1))
        stop_loss_premium = round(max(1.0, last_verified_premium - premium_stop_pts), 1)

    if last_verified_premium > 0:
        premium_stop_pts = min(premium_stop_pts, round(last_verified_premium * 0.25, 1))
        stop_loss_premium = round(max(1.0, last_verified_premium - premium_stop_pts), 1)

    # B. Suggested Entry Range: account for actual bid-ask spread
    eff_bid = bid if bid > 0 else round(last_verified_premium * 0.99, 1)
    eff_ask = ask if ask > 0 else round(last_verified_premium * 1.01, 1)
    suggested_entry_min = round(min(eff_bid, last_verified_premium) * 0.98, 1) if last_verified_premium > 0 else 0.0
    suggested_entry_max = round(max(eff_ask, last_verified_premium) * 1.02, 1) if last_verified_premium > 0 else 0.0

    # Realistic modeled risk points for buyers is based on the protective premium stop loss
    modeled_entry = round(max(eff_ask, last_verified_premium), 1) if last_verified_premium > 0 else 0.0
    modeled_risk_pts = round(last_verified_premium - stop_loss_premium, 1) if last_verified_premium > stop_loss_premium else premium_stop_pts
    if modeled_risk_pts <= 0:
        modeled_risk_pts = round(max(1.0, premium_stop_pts), 1)

    # D. Target Premiums (T1 calibrated to ~30% gain with Hit Probabilities)
    t1_gain = max(round(last_verified_premium * 0.30, 1), round(modeled_risk_pts * 1.5, 1))
    t2_gain = max(round(last_verified_premium * 0.55, 1), round(modeled_risk_pts * 2.5, 1))
    t3_gain = max(round(last_verified_premium * 0.85, 1), round(modeled_risk_pts * 3.8, 1))

    t1_premium = round(last_verified_premium + t1_gain, 1)
    t2_premium = round(last_verified_premium + t2_gain, 1)
    t3_premium = round(last_verified_premium + t3_gain, 1)

    t1_pct = round((t1_gain / last_verified_premium) * 100.0, 1) if last_verified_premium > 0 else 30.0
    t2_pct = round((t2_gain / last_verified_premium) * 100.0, 1) if last_verified_premium > 0 else 55.0
    t3_pct = round((t3_gain / last_verified_premium) * 100.0, 1) if last_verified_premium > 0 else 85.0

    # Calibrated statistical target hit probabilities based on Delta, ATR, and target distance
    t1_prob = int(round(max(25.0, min(85.0, 100.0 * norm_cdf(abs_delta * 1.5 - (t1_pct / 100.0))))))
    t2_prob = int(round(max(15.0, min(65.0, 100.0 * norm_cdf(abs_delta * 1.0 - (t2_pct / 80.0))))))
    t3_prob = int(round(max(5.0, min(35.0, 100.0 * norm_cdf(abs_delta * 0.6 - (t3_pct / 60.0))))))

    target_probabilities = {
        "target1": {
            "price": t1_premium,
            "gainPct": t1_pct,
            "probabilityPct": t1_prob,
            "likelihood": "HIGH",
            "badge": f"High Chance ({t1_prob}%)",
            "description": f"Target 1 (+{t1_pct}%): High probability of hit. Ideal for 50% partial booking.",
        },
        "target2": {
            "price": t2_premium,
            "gainPct": t2_pct,
            "probabilityPct": t2_prob,
            "likelihood": "MODERATE",
            "badge": f"Moderate Chance ({t2_prob}%)",
            "description": f"Target 2 (+{t2_pct}%): Moderate continuation target. Hold runner with SL at cost.",
        },
        "target3": {
            "price": t3_premium,
            "gainPct": t3_pct,
            "probabilityPct": t3_prob,
            "likelihood": "LOW",
            "badge": f"Low Chance ({t3_prob}%)",
            "description": f"Target 3 (+{t3_pct}%): Low hit probability. Only for runners on strong trend days.",
        },
    }

    # Honest Institutional R:R Calculation:
    # Target 1 R:R is the primary conservative metric (avoiding inflated runner expectations)
    rr_t1 = round((t1_premium - last_verified_premium) / modeled_risk_pts, 2) if modeled_risk_pts > 0 else 0.0
    rr_t2 = round((t2_premium - last_verified_premium) / modeled_risk_pts, 2) if modeled_risk_pts > 0 else 0.0

    # Reliability validation: Risk:Reward must be mathematically positive and within realistic limits
    is_rr_reliable = (
        modeled_risk_pts > 0
        and (t1_premium - last_verified_premium) > 0
        and 0.5 <= rr_t1 <= 50.0
    )
    rr_display = f"1:{rr_t1:.2f}" if is_rr_reliable else "UNAVAILABLE"

    max_risk_inr = round(modeled_risk_pts * lot_size, 1)
    potential_gain_t1_inr = round((t1_premium - last_verified_premium) * lot_size, 1)
    potential_gain_t2_inr = round((t2_premium - last_verified_premium) * lot_size, 1)
    do_not_chase_level = round(suggested_entry_max * 1.15, 1)

    # Distinct Three Signal States: PRE_MARKET_OUTLOOK | LIVE_POLICY_A_QUALIFIED | PAPER_POSITION_OPENED
    signal_state = "LIVE_POLICY_A_QUALIFIED" if is_live_stage else "PRE_MARKET_OUTLOOK"

    if is_call_bias:
        underlying_trigger = f"Index sustains above opening range high {round(opening_outlook['expectedOpeningRange']['midpoint'], 1)} post 09:15-09:20 opening candle."
        entry_condition = f"Wait for opening 5-minute candle to close green above ₹{suggested_entry_min}. Verify bid-ask spread is under 1.5%."
        invalidation = f"Index drops below session demand level {round(daily_low, 1)} or option premium falls below stop-loss of ₹{stop_loss_premium}."
        selection_reasons = [
            f"Underlying bullish momentum aligned with positive overnight opening expectation (+{opening_outlook['estimatedGap']['points']} pts).",
            f"Active contract liquidity ({contract_oi:,} OI) with Delta of {delta:.2f} (Bid: ₹{bid}, Ask: ₹{ask}).",
            f"Conservative Target 1 Risk:Reward ratio of {rr_display} (Runner Target 2: 1:{rr_t2:.2f}) on premium targets."
        ]
    else:
        underlying_trigger = f"Index breaks down and sustains below {round(opening_outlook['expectedOpeningRange']['midpoint'], 1)} post 09:15-09:20 opening candle."
        entry_condition = f"Wait for opening 5-minute candle to confirm bearish breakdown with premium sustaining above ₹{suggested_entry_min}."
        invalidation = f"Index reclaims session supply level {round(daily_high, 1)} or option premium falls below stop-loss of ₹{stop_loss_premium}."
        selection_reasons = [
            f"Underlying bearish distribution aligned with negative overnight opening expectation ({opening_outlook['estimatedGap']['points']} pts).",
            f"Active contract liquidity ({contract_oi:,} OI) with Delta of {delta:.2f} providing downside hedge.",
            f"Conservative Target 1 Risk:Reward ratio of {rr_display} (Runner Target 2: 1:{rr_t2:.2f}) on premium targets."
        ]

    recommendation = {
        "index": clean_sym,
        "optionType": target_type,
        "biasLabel": f"NEXT-SESSION {target_type} ({'BULLISH' if is_call_bias else 'BEARISH'})",
        "contractSymbol": contract_symbol,
        "instrumentToken": token,
        "strike": target_strike,
        "expiry": expiry_str,
        "isExpired": is_opt_expired,
        "contractStatus": "EXPIRED_REVALIDATION_REQUIRED" if is_opt_expired else "UNEXPIRED_PENDING_CONFIRMATION",
        "revalidationRequired": is_opt_expired,
        "revalidationMessage": (
            f"Previous contract for {clean_sym} {int(target_strike)} {target_type} reached terminal expiry on {opt_expiry}. "
            "Revalidation against active unexpired exchange contracts required at market open."
            if is_opt_expired else None
        ),
        # 4 Distinct Price Concepts
        "lastObservedLtp": last_observed_ltp,
        "lastVerifiedPremium": last_observed_ltp,
        "bid": round(bid, 2),
        "ask": round(ask, 2),
        "spread": round(spread, 2),
        "suggestedEntryRange": f"₹{suggested_entry_min} — ₹{suggested_entry_max}",
        "suggestedEntryMin": suggested_entry_min,
        "suggestedEntryMax": suggested_entry_max,
        "entryConfirmationCondition": entry_condition,
        "stopLossPremium": stop_loss_premium,
        "target1Premium": t1_premium,
        "target2Premium": t2_premium,
        "target3Premium": t3_premium,
        "targetProbabilities": target_probabilities,
        "t1Probability": t1_prob,
        "t2Probability": t2_prob,
        "t3Probability": t3_prob,
        "t1GainPct": t1_pct,
        "t2GainPct": t2_pct,
        "t3GainPct": t3_pct,
        "t1Likelihood": "HIGH",
        "t2Likelihood": "MODERATE",
        "t3Likelihood": "LOW",
        "riskRewardRatio": rr_display,
        "isRiskRewardReliable": is_rr_reliable,
        "rrTarget1": f"1:{rr_t1:.2f}" if is_rr_reliable else "UNAVAILABLE",
        "rrTarget2": f"1:{rr_t2:.2f}" if is_rr_reliable else "UNAVAILABLE",
        "modeledRiskPts": modeled_risk_pts,
        "signalState": signal_state,
        "estimatedHoldingHorizon": "Morning Momentum Window (09:20 — 11:00 AM IST)",
        "underlyingTrigger": underlying_trigger,
        "invalidationCondition": invalidation,
        "doNotChaseThreshold": f"₹{do_not_chase_level} (If premium gaps above this, setup is EXPIRED / DO NOT CHASE)",
        "liquidityAssessment": "High" if contract_oi >= 80000 else "Moderate",
        "contractOpenInterest": contract_oi,
        "greeks": {
            "delta": round(delta, 3) if delta is not None else None,
            "gamma": round(greeks["gamma"], 5) if (greeks and greeks.get("gamma") is not None) else None,
            "thetaPerDay": round(theta_day, 2) if theta_day is not None else None,
            "vega": round(greeks["vega"], 2) if (greeks and greeks.get("vega") is not None) else None,
        },
        "iv": round(contract_iv, 1),
        "lotSize": lot_size,
        "financialImpact": {
            "lotSize": lot_size,
            "maxRiskINR": max_risk_inr,
            "potentialRewardINR": potential_gain_t1_inr,
            "potentialRewardT2INR": potential_gain_t2_inr,
        },
        "maxRiskPerLotINR": max_risk_inr,
        "potentialGainPerLotINR": potential_gain_t1_inr,
        "potentialGainT2INR": potential_gain_t2_inr,
        "reasonsForSelection": selection_reasons,
        "isTheoretical": is_theoretical,
        "premiumSource": premium_source,
        "isExecutable": not is_theoretical,
        "dataStatus": data_status,
        "marketTimestamp": now_ist,
        "priceDisclaimers": {
            "lastObserved": (
                f"₹{last_observed_ltp} (THEORETICAL Black-Scholes estimate; no live market quote verified)"
                if is_theoretical else
                f"₹{last_observed_ltp} (Actual Angel One NFO live LTP)"
            ),
            "plannedEntry": f"₹{suggested_entry_min} — ₹{suggested_entry_max}",
            "actualFillPrice": "UNAVAILABLE (Application is analysis-only; does not execute orders)",
            "calculatedExit": f"SL: ₹{stop_loss_premium} | T1: ₹{t1_premium} | T2: ₹{t2_premium}"
        }
    }

    return {
        "symbol": clean_sym,
        "targetSessionDate": target_session_date,
        "currentSessionDate": current_session_date.strftime("%A, %d %b %Y") if current_session_date else None,
        "stage": stage,
        "stageLabel": stage_label,
        "signalState": signal_state,
        "isLiveMarket": is_live_stage,
        "hasCompletedOpeningCandle": has_completed_opening_candle,
        "hasQualifiedRecommendation": True,
        "decision": f"BUY {target_type}",
        "decisionBadge": f"QUALIFIED {target_type} RECOMMENDATION",
        "reasonsForNoTrade": [],
        "recommendation": recommendation,
        "openingOutlook": opening_outlook,
        "riskRules": {
            "maxRiskPerLot": f"₹{max_risk_inr:,.2f} ({lot_size} qty / 1 lot)",
            "timeBasedExit": "Exit before 02:45 PM IST to mitigate accelerated intraday theta decay.",
            "reanalysisRequired": "Re-evaluate if opening 15-minute candle breaks the opposite session boundary."
        },
        "disclaimer": "Analysis-only platform. Does NOT execute trades or guarantee outcomes.",
        "dataTimestamp": now_ist,
        "analysisTimestamp": now_ist,
    }
