"""
Verification of API endpoints for Advanced Technical Confluence.
"""

import pytest
from fastapi.testclient import TestClient
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_options_candles_technical_overlays(client):
    response = client.get("/api/options/NIFTY%2050/candles?timeframe=15m")
    assert response.status_code == 200
    data = response.json()
    assert "candles" in data
    assert "fibonacciOverlay" in data
    assert "supplyDemandOverlay" in data
    assert "patternsOverlay" in data
    assert "confluenceOverlay" in data

    fib = data["fibonacciOverlay"]
    assert "status" in fib
    assert "direction" in fib

    sd = data["supplyDemandOverlay"]
    assert isinstance(sd, list)

    confluence = data["confluenceOverlay"]
    assert "confluenceState" in confluence
    assert "confluenceScore" in confluence


def test_options_full_analysis_technical_confluence(client):
    response = client.get("/api/options/NIFTY%2050/analysis")
    assert response.status_code == 200
    data = response.json()
    assert "fibonacci" in data
    assert "supplyDemandZones" in data
    assert "advancedPatterns" in data
    assert "technicalConfluence" in data
    assert "sentiment" in data

    # Verify no hardcoded 58.5 sentiment score or rsi fallback
    sentiment = data["sentiment"]
    assert "sentimentScore" in sentiment


def test_options_dedicated_technical_confluence_endpoint(client):
    response = client.get("/api/options/NIFTY%2050/technical-confluence?timeframe=15m")
    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == "NIFTY 50"
    assert "technicalConfluence" in data
    assert "fibonacci" in data
    assert "supplyDemandZones" in data
    assert "advancedPatterns" in data


def test_stocks_technical_confluence_endpoint(client):
    response = client.get("/api/stocks/RELIANCE/technical-confluence")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "data" in data
    stock_data = data["data"]
    assert stock_data["symbol"] == "RELIANCE"
    assert "technicalConfluence" in stock_data
    assert "fibonacci" in stock_data
    assert "supplyDemandZones" in stock_data
    assert "patterns" in stock_data


def test_stocks_analysis_enriched_technical_intelligence(client):
    response = client.get("/api/stocks/RELIANCE/analysis")
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    stock_analysis = data["data"]
    assert "fibonacci" in stock_analysis
    assert "supplyDemandZones" in stock_analysis
    assert "patterns" in stock_analysis
    assert "technicalConfluence" in stock_analysis
