"""Read-only constituent movers; never imported by prediction or execution engines."""
import asyncio
import csv
import io
import math
import re
from datetime import datetime, timezone

import httpx
from app.core.cache import CacheService
from app.data.market_calendar import MarketCalendar, IST_ZONE
from app.data.providers.factory import get_market_data_provider

SOURCES = {
    'NIFTY50': 'https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv',
    'BANKNIFTY': 'https://www.niftyindices.com/IndexConstituent/ind_niftybanklist.csv',
}
_locks = {key: asyncio.Lock() for key in SOURCES}


def parse_members(text, index):
    reader = csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
    fields = {'Symbol', 'Company Name', 'Industry', 'ISIN Code', 'Series'}
    if not fields.issubset(reader.fieldnames or []):
        raise ValueError('Official constituent CSV schema unavailable')
    members = []
    for row in reader:
        symbol = row['Symbol'].strip()
        isin = row['ISIN Code'].strip()
        if not re.fullmatch(r'[A-Z0-9&_.-]{1,30}', symbol) or not re.fullmatch(r'IN[A-Z0-9]{10}', isin) or row['Series'].strip() != 'EQ':
            raise ValueError('Invalid constituent identity')
        members.append({'symbol': symbol, 'companyName': row['Company Name'].strip(), 'sector': row['Industry'].strip(), 'isin': isin})
    if not members or len({m['symbol'] for m in members}) != len(members) or len({m['isin'] for m in members}) != len(members):
        raise ValueError('Missing or duplicate constituents')
    if index == 'NIFTY50' and len(members) != 50:
        raise ValueError('Incomplete NIFTY 50 snapshot')
    if index == 'BANKNIFTY' and not 10 <= len(members) <= 30:
        raise ValueError('Unexpected bank index coverage; review official methodology')
    return members


def valid_quote(quote, now, session):
    if not isinstance(quote, dict) or quote.get('is_mock') or quote.get('is_synthetic'):
        return None
    status = str(quote.get('dataStatus', '')).upper()
    stamp = quote.get('originalQuoteTimestamp') or quote.get('timestamp')
    source = quote.get('quoteSource') or quote.get('provider')
    try:
        observed = datetime.fromisoformat(str(stamp).replace('Z', '+00:00'))
        price, change = float(quote['currentPrice']), float(quote['changePercent'])
        if observed.tzinfo is None or not source or not math.isfinite(price) or not math.isfinite(change) or price <= 0:
            return None
        age = (now - observed).total_seconds()
        if age < 0:
            return None
        if status in ('LIVE', 'VERIFIED_LIVE'):
            if age > 300:
                return None
        elif status in ('EOD', 'VERIFIED_EOD', 'MARKET_CLOSED'):
            if str(quote.get('tradingSessionDate')) != str(session):
                return None
            if observed.astimezone(IST_ZONE).date() != session:
                return None
        else:
            return None
    except (ValueError, TypeError, KeyError):
        return None
    return {'currentPrice': price, 'changePercent': change, 'source': source,
            'sourceTimestamp': stamp, 'dataStatus': status}


def summarize(members, quotes, now, session):
    items = []
    for member in members:
        value = valid_quote(quotes.get(member['symbol']), now, session)
        items.append({**member, **(value or {'currentPrice': None, 'changePercent': None,
            'source': None, 'sourceTimestamp': None, 'dataStatus': 'UNAVAILABLE'}),
            'available': value is not None, 'missingReason': None if value else 'Fresh authorized quote, source or timestamp unavailable'})
    valid = [m for m in items if m['available']]
    valid.sort(key=lambda m: (-abs(m['changePercent']), m['symbol']))
    return {'items': valid + [m for m in items if not m['available']],
            'coverage': {'total': len(members), 'available': len(valid),
                         'advancing': sum(m['changePercent'] > 0 for m in valid),
                         'declining': sum(m['changePercent'] < 0 for m in valid),
                         'unchanged': sum(m['changePercent'] == 0 for m in valid)},
            'weightedContribution': None, 'predictionEnabled': False,
            'method': 'Absolute daily price change; not a validated trend or composite score',
            'limitation': 'Partial unweighted breadth only. Official weights, synchronized index returns and relative-volume baselines are not available.'}


async def get_focus(index):
    if index not in SOURCES:
        raise ValueError('Unsupported index')
    async with _locks[index]:
        key = f'index-stock-focus:{index}'
        cached = await CacheService.get(key)
        if cached:
            return cached
        now = datetime.now(timezone.utc)
        result = {'index': index, 'mode': 'OBSERVATION_ONLY', 'source': SOURCES[index],
                  'observationTimestamp': now.isoformat(), 'sourceDocumentDate': None,
                  'membershipScope': 'Current retrieved snapshot only; not historical membership',
                  'items': [], 'predictionEnabled': False}
        try:
            member_key = f'index-members:{index}:{now.date()}'
            snapshot = await CacheService.get(member_key)
            if not snapshot:
                async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
                    response = await client.get(SOURCES[index])
                    response.raise_for_status()
                    members = parse_members(response.text, index)
                snapshot = {'members': members, 'retrievedAt': now.isoformat()}
                await CacheService.set(member_key, snapshot, ttl_seconds=3600)
            members = snapshot['members']
            result['membershipRetrievedAt'] = snapshot['retrievedAt']
        except (httpx.HTTPError, ValueError):
            result.update(dataStatus='UNAVAILABLE', missingReason='Official current constituent download unavailable or invalid. No hardcoded list substituted.')
            await CacheService.set(key, result, ttl_seconds=60)
            return result
        provider = get_market_data_provider()
        semaphore = asyncio.Semaphore(3)
        async def quote(member):
            symbol = member['symbol']
            cached_quote = await CacheService.get(f'live_quote:{symbol}')
            if cached_quote:
                return symbol, cached_quote
            async with semaphore:
                try:
                    value = await asyncio.wait_for(provider.get_quote(symbol), timeout=5)
                    return symbol, value
                except Exception:
                    return symbol, None
        tasks = [asyncio.create_task(quote(m)) for m in members]
        try:
            done, waiting = await asyncio.wait(tasks, timeout=10)
            quotes = dict(t.result() for t in done)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        session = MarketCalendar.get_current_trading_session()
        if session is None:
            session = MarketCalendar.get_previous_trading_sessions(1)[0]
        result.update(summarize(members, quotes, datetime.now(timezone.utc), session))
        result['dataStatus'] = 'AVAILABLE' if result['coverage']['available'] == len(members) else 'PARTIAL' if result['coverage']['available'] else 'UNAVAILABLE'
        await CacheService.set(key, result, ttl_seconds=30)
        return result
