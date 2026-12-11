"""Invented provider payloads for offline conversion and pipeline tests."""
from __future__ import annotations

from datetime import date, datetime, time
from urllib.parse import urlsplit

import numpy as np
import polars as pl
import requests

from openqdata.biz_calendar import TZ_NY, session_open_close
from openqdata.massive import MassiveClient


def trades(day: date, count: int = 1000) -> pl.DataFrame:
    start, _, _ = session_open_close(day)
    ns = int(start.timestamp()) * 10**9 + np.arange(count) * 100_000_000
    return pl.DataFrame(dict(ts_ns=ns, price=np.full(count, 101.), size=np.full(count, 2.),
                             trade_code=np.zeros(count), sequence_number=np.arange(count)),
                        schema=MassiveClient.SCHEMA_TRADES)


def quotes(day: date) -> pl.DataFrame:
    result = trades(day)
    return result.select('ts_ns', pl.lit(100.).alias('bid_price'), pl.lit(10.).alias('bid_size'),
                         pl.lit(102.).alias('ask_price'), pl.lit(20.).alias('ask_size'),
                         'sequence_number').cast(MassiveClient.SCHEMA_QUOTES)


def contract(ticker: str = 'O:SPY240102C00475000', *, expiry: str = '2024-01-02', strike: float = 100.) -> dict:
    return dict(cfi='OCASPS', contract_type='call', exercise_style='american',
                expiration_date=expiry, primary_exchange='TEST', shares_per_contract=100,
                strike_price=strike, ticker=ticker, underlying_ticker='SPY')


def request(url: str, params: dict | None = None) -> dict:
    """Respond only to supported endpoint families, without reading any files."""
    path = urlsplit(url).path
    params = params or {}
    if path.startswith(('/v3/trades/', '/v3/quotes/')):
        day = date.fromisoformat(str(params['timestamp']))
        start, _, _ = session_open_close(day)
        ns = int(start.timestamp()) * 10**9
        option = '/O:' in path
        if '/trades/' in path:
            return {'results': [dict(price=.5 if option else 101., size=2., sequence_number=1,
                                     sip_timestamp=ns, conditions=[])]}
        return {'results': [dict(bid_price=.49 if option else 100., ask_price=.51 if option else 102.,
                                 bid_size=10., ask_size=20., sequence_number=1, sip_timestamp=ns)]}
    if path.startswith('/v2/aggs/ticker/'):
        start, end = [date.fromisoformat(x) for x in path.split('/')[-2:]]
        results = []
        for day in [d for d in np.arange(np.datetime64(start), np.datetime64(end) + np.timedelta64(1, 'D')).astype(date) if d.weekday() < 5]:
            ns = int(datetime.combine(day, time(12), TZ_NY).timestamp() * 1000)
            adjusted = str(params.get('adjusted', 'false')).lower() == 'true'
            scale = .25 if adjusted and '/AAPL/' in path and day < date(2020, 8, 31) else 1.
            results.append(dict(t=ns, o=101.*scale, h=104.*scale, l=100.*scale, c=103.*scale,
                                v=123456., vw=102.*scale, n=2345))
        return {'results': results}
    if path.startswith('/v1/open-close/'):
        day = path.rsplit('/', 1)[-1]
        if day == '2024-01-06':
            response = requests.Response()
            response.status_code = 404
            raise requests.HTTPError(response=response)
        # Prices move with the day of month; adjusted values before 2024-01-02 carry an invented 2:1 split.
        adjusted = str(params.get('adjusted', 'false')).lower() == 'true'
        scale = .5 if adjusted and date.fromisoformat(day) < date(2024, 1, 2) else 1.
        close = 100. + date.fromisoformat(day).day
        return dict(open=(close - 2.)*scale, close=close*scale, high=(close + 1.)*scale, low=(close - 3.)*scale,
                    volume=123456.)
    if path.startswith('/v3/reference/tickers/'):
        return {'results': dict(active=True, list_date='1990-01-02', ticker=path.rsplit('/', 1)[-1])}
    if path.startswith('/vX/reference/tickers/'):
        if path.split('/')[4] == 'META':
            return {'results': {'events': [
                dict(date='2022-06-09', type='ticker_change', ticker_change=dict(ticker='META')),
                dict(date='2012-05-18', type='ticker_change', ticker_change=dict(ticker='FB')),
            ]}}
        return {'results': {'events': []}}
    if path.startswith('/v3/reference/options/contracts/'):
        return {'results': contract(path.rsplit('/', 1)[-1])}
    if path == '/v3/reference/options/contracts':
        expiry = str(params.get('expiration_date', params.get('expiration_date.gte', '2024-01-02')))
        return {'results': [contract(expiry=expiry)]}
    if path == '/stocks/v1/dividends':
        return {'results': [dict(ticker='SPY', ex_dividend_date='2023-12-15', cash_amount=1.,
                                 split_adjusted_cash_amount=1., historical_adjustment_factor=1.)]}
    if path == '/stocks/v1/splits' and params.get('ticker') == 'XYZ':
        return {'results': [dict(ticker='XYZ', execution_date='2021-05-03', split_from=1., split_to=1.05,
                                 historical_adjustment_factor=1/1.05)]}
    if path == '/stocks/v1/splits':
        return {'results': [dict(ticker='AAPL', execution_date='2020-08-31', split_from=1., split_to=4.,
                                 historical_adjustment_factor=.25)]}
    raise AssertionError(f'Unexpected synthetic endpoint: {path} {params}')


def responses() -> dict:
    """Two synthetic pagination pages and normal/closing-condition trade payloads."""
    pages = [{'results': [contract('SYNTHETIC-A')],
              'next_url': MassiveClient.BASE_URL + '/v3/reference/options/contracts?cursor=synthetic'},
             {'results': [contract('SYNTHETIC-B')]}]
    normal = request('/v3/trades/KWR', {'timestamp': '2024-01-02'})['results'][0]
    closing = dict(normal, conditions=[15], sequence_number=2, sip_timestamp=normal['sip_timestamp'] + 10**9)
    return dict(pagination_pages=pages, closing_trade_sample=[normal, closing])


def at(day: date, hh: int, mm: int, ss: int = 0, us: int = 0) -> int:
    """SIP timestamp in nanoseconds for New York wall-clock time on ``day``."""
    return int(datetime.combine(day, time(hh, mm, ss), TZ_NY).timestamp()) * 10**9 + us * 1000


def trade_condition_payload(day: date) -> list[dict]:
    """
    One ``/v3/trades`` page covering the condition and session-window matrix.

    Sequence numbers 1-12 are in session, one second apart, with one condition list each;
    13-15 are regular trades at 08:00, 16:00:00 and 16:00:01; 16 and 17 share 11:00:00.
    """
    conditions = [[8], [19], [15], [38], [25], [16], [9], [52], [53], [37], [], [14]]
    rows = [dict(price=100. + seq, size=100., sequence_number=seq, sip_timestamp=at(day, 10, 0, seq), conditions=c)
            for seq, c in enumerate(conditions, 1)]
    rows += [dict(price=99., size=100., sequence_number=13, sip_timestamp=at(day, 8, 0), conditions=[]),
             dict(price=98., size=100., sequence_number=14, sip_timestamp=at(day, 16, 0), conditions=[]),
             dict(price=97., size=100., sequence_number=15, sip_timestamp=at(day, 16, 0, 1), conditions=[]),
             dict(price=100., size=1., sequence_number=16, sip_timestamp=at(day, 11, 0), conditions=[]),
             dict(price=104., size=3., sequence_number=17, sip_timestamp=at(day, 11, 0), conditions=[])]
    return rows[::-1]   # provider order is not trusted


def quote_validity_payload(day: date) -> list[dict]:
    """
    One ``/v3/quotes`` page with valid and invalid quotes, keyed by ``sequence_number``.

    Valid: 1, 5 (one-sided zero size), 7 (08:00), 8 (16:00:00), 9 (16:00:01), 10 and 11 (shared 11:00:00).
    Invalid: 2 crossed, 3 locked, 4 zero bid, 6 both sizes zero, 12 crossed at 11:00:00.
    """
    def quote(seq, ts, bid, ask, bid_size=10., ask_size=20.):
        return dict(bid_price=bid, ask_price=ask, bid_size=bid_size, ask_size=ask_size, sequence_number=seq, sip_timestamp=ts)
    return [quote(12, at(day, 11, 0), 101., 100.),
            quote(11, at(day, 11, 0), 100.5, 101.5),
            quote(10, at(day, 11, 0), 100., 101.),
            quote(1, at(day, 10, 0, 0), 100., 101.),
            quote(2, at(day, 10, 0, 1), 101., 100.),
            quote(3, at(day, 10, 0, 2), 100., 100.),
            quote(4, at(day, 10, 0, 3), 0., 101.),
            quote(5, at(day, 10, 0, 4), 100., 101., bid_size=0., ask_size=5.),
            quote(6, at(day, 10, 0, 5), 100., 101., bid_size=0., ask_size=0.),
            quote(7, at(day, 8, 0), 100., 101.),
            quote(8, at(day, 16, 0), 100., 101.),
            quote(9, at(day, 16, 0, 1), 100., 101.)]


def trade_frame(day: date, rows: list[tuple]) -> pl.DataFrame:
    """``SCHEMA_TRADES`` frame from ``(sip_ns, price, size, trade_code, sequence_number)`` rows."""
    ns, price, size, code, seq = zip(*rows, strict=True)
    return pl.DataFrame(dict(ts_ns=pl.Series(ns, dtype=pl.Int64).cast(pl.Datetime('ns')).dt.replace_time_zone('UTC')
                             .dt.convert_time_zone(TZ_NY.key),
                             price=price, size=size, trade_code=code, sequence_number=seq),
                        schema=MassiveClient.SCHEMA_TRADES)
