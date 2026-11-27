from typing import Optional
from pydantic import BaseModel


class StockSearchItem(BaseModel):
    symbol: str
    companyName: str
    exchange: str
    category: str
    sector: str
    currentPrice: Optional[float] = None
    change: Optional[float] = None
    changePercent: Optional[float] = None
    volume: Optional[str] = None
    trend: Optional[str] = "Neutral"
    analysisScore: Optional[int] = None
    isFno: bool = True
    dataStatus: Optional[str] = "DATA_UNAVAILABLE"


class StockQuote(BaseModel):
    symbol: str
    companyName: str
    exchange: str
    currentPrice: Optional[float] = None
    change: Optional[float] = None
    changePercent: Optional[float] = None
    openPrice: Optional[float] = None
    dayHigh: Optional[float] = None
    dayLow: Optional[float] = None
    previousClose: Optional[float] = None
    volume: Optional[float] = None
    vwap: Optional[float] = None
    timestamp: str
    dataStatus: str = "MOCK"  # LIVE, MOCK, STALE, UNAVAILABLE, MARKET_CLOSED, DATA_OFFLINE
    feedStatus: Optional[str] = None
    isTradeQualified: Optional[bool] = False
    is_mock: Optional[bool] = False
    is_synthetic: Optional[bool] = False
    provider: Optional[str] = None
    marketCalendar: Optional[str] = None
    priceLabel: Optional[str] = None
    originalQuoteTimestamp: Optional[str] = None
    tradingSessionDate: Optional[str] = None
    retrievalTimestamp: Optional[str] = None
    quoteSource: Optional[str] = None
    apiGeneratedAt: Optional[str] = None
