from typing import List, Dict, Any, Optional
from app.core.cache import CacheService
from app.data.providers.factory import get_market_data_provider
from app.data.providers.mock_provider import MOCK_UNIVERSE

# Master directory of Indian stocks compatible with frontend search
# Real market metadata: Prices and scores are null by default until populated by verified market data providers
INDIAN_STOCKS_DIRECTORY = [
    {"symbol": "RELIANCE", "companyName": "Reliance Industries Limited", "exchange": "NSE", "category": "Large Cap", "sector": "Energy & Conglomerates", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "TCS", "companyName": "Tata Consultancy Services Limited", "exchange": "NSE", "category": "Large Cap", "sector": "IT", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "INFY", "companyName": "Infosys Limited", "exchange": "NSE", "category": "Large Cap", "sector": "IT", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "SBIN", "companyName": "State Bank of India", "exchange": "NSE", "category": "Large Cap", "sector": "Banking", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "LT", "companyName": "Larsen & Toubro Limited", "exchange": "NSE", "category": "Large Cap", "sector": "Infrastructure", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "HDFCBANK", "companyName": "HDFC Bank Limited", "exchange": "NSE", "category": "Large Cap", "sector": "Banking", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "ICICIBANK", "companyName": "ICICI Bank Limited", "exchange": "NSE", "category": "Large Cap", "sector": "Banking", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "AXISBANK", "companyName": "Axis Bank Limited", "exchange": "NSE", "category": "Large Cap", "sector": "Banking", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "MARUTI", "companyName": "Maruti Suzuki India Limited", "exchange": "NSE", "category": "Large Cap", "sector": "Auto", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "ITC", "companyName": "ITC Limited", "exchange": "NSE", "category": "Large Cap", "sector": "FMCG", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "SUNPHARMA", "companyName": "Sun Pharmaceutical Industries Limited", "exchange": "NSE", "category": "Large Cap", "sector": "Pharma", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "BHARTIARTL", "companyName": "Bharti Airtel Limited", "exchange": "NSE", "category": "Large Cap", "sector": "Telecom", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "ADANIENT", "companyName": "Adani Enterprises Limited", "exchange": "NSE", "category": "Large Cap", "sector": "Metals", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "M&M", "companyName": "Mahindra & Mahindra Limited", "exchange": "NSE", "category": "Large Cap", "sector": "Auto", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
    {"symbol": "KOTAKBANK", "companyName": "Kotak Mahindra Bank Limited", "exchange": "NSE", "category": "Large Cap", "sector": "Banking", "currentPrice": None, "change": None, "changePercent": None, "volume": None, "trend": "Neutral", "analysisScore": None, "isFno": True, "dataStatus": "DATA_UNAVAILABLE"},
]


class StockService:
    @classmethod
    async def search_stocks(
        cls,
        query: str = "",
        exchange: Optional[str] = "ALL",
        cap: Optional[str] = "ALL"
    ) -> List[Dict[str, Any]]:
        q = query.strip().upper()
        results = INDIAN_STOCKS_DIRECTORY

        if q:
            results = [
                s for s in results
                if q in s["symbol"].upper() or q in s["companyName"].upper()
            ]

        if exchange and exchange != "ALL":
            results = [s for s in results if s["exchange"] == exchange]

        if cap and cap != "ALL":
            results = [s for s in results if s["category"] == cap]

        # Enrich with live quotes from cache if available
        enriched = []
        for s in results:
            item = dict(s)
            cached = await CacheService.get(f"live_quote:{s['symbol']}")
            if cached and isinstance(cached, dict) and cached.get("currentPrice", 0) > 0:
                item["currentPrice"] = cached["currentPrice"]
                item["change"] = cached.get("change", item.get("change"))
                item["changePercent"] = cached.get("changePercent", item.get("changePercent"))
                item["trend"] = "Bullish" if (item.get("change") or 0) >= 0 else "Bearish"
                item["dataStatus"] = cached.get("dataStatus", "LIVE")
            else:
                item["dataStatus"] = "DATA_UNAVAILABLE"
            enriched.append(item)

        return enriched

    @classmethod
    async def get_stock_by_symbol(cls, symbol: str) -> Optional[Dict[str, Any]]:
        upper = symbol.upper()
        for s in INDIAN_STOCKS_DIRECTORY:
            if s["symbol"] == upper:
                return s
        return None
