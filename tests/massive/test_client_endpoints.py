"""Replay invented Massive responses; sockets stay blocked by conftest."""
import runpy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import polars as pl
import pytest

from openqdata.massive import MassiveClient

synthetic = runpy.run_path(str(Path(__file__).parents[1] / 'stored_data/synthetic_massive.py'))


@pytest.fixture
def responses():
    return runpy.run_path(str(Path(__file__).parents[1] / 'stored_data/synthetic_massive.py'))['responses']()


@pytest.fixture
def client(monkeypatch, responses):
    client = MassiveClient()
    for name in dir(MassiveClient):
        method = getattr(client, name)
        if callable(method) and hasattr(method, '__wrapped__'):
            monkeypatch.setattr(client, name, method.__wrapped__.__get__(client, MassiveClient))

    def get(url, params=None):
        path = urlsplit(url).path
        return runpy.run_path(str(Path(__file__).parents[1] / 'stored_data/synthetic_massive.py'))['request'](path, params)

    monkeypatch.setattr(client, 'get', get)
    return client


@pytest.mark.parametrize('name,args,kwargs,schema', [
    ('fetch_trades', ('KWR', date(2024, 1, 2)), {}, MassiveClient.SCHEMA_TRADES),
    ('fetch_quotes', ('KWR', date(2024, 1, 2)), {}, MassiveClient.SCHEMA_QUOTES),
    ('fetch_trades', ('O:SPY240102C00475000', date(2024, 1, 2)), {}, MassiveClient.SCHEMA_TRADES),
    ('fetch_quotes', ('O:SPY240102C00475000', date(2024, 1, 2)), {}, MassiveClient.SCHEMA_QUOTES),
    ('fetch_bars', ('KWR', date(2024, 1, 2), date(2024, 1, 2)), {'adjusted': False, 'timespan': 'day'}, MassiveClient.SCHEMA_BARS),
    ('get_dividends', ('SPY', date(2023, 12, 1), date(2024, 1, 3)), {}, MassiveClient.SCHEMA_DIVIDENDS),
    ('get_splits', ('AAPL', date(2020, 8, 28), date(2020, 9, 2)), {}, MassiveClient.SCHEMA_SPLITS),
    ('adjustment_factors', ('AAPL', date(2020, 8, 28), date(2020, 9, 2)), {}, {'date': pl.Date, 'adjfactor': pl.Float32}),
])
def test_frame_endpoint_schemas(client, name, args, kwargs, schema):
    result = getattr(client, name)(*args, **kwargs)
    assert result.height > 0
    assert result.schema == schema


def test_adjustment_factors_reject_a_date_with_one_close_only(client, monkeypatch):
    # adjusted and unadjusted bars are joined by date: a date missing from one side must not become a null factor
    def bars(ticker, start, end, adjusted, timespan):
        days = [date(2020, 8, 28), date(2020, 8, 31)] if adjusted else [date(2020, 8, 28), date(2020, 8, 31), date(2020, 9, 1)]
        return pl.DataFrame(dict(ts_ms=[datetime(d.year, d.month, d.day, 16) for d in days], close=[100.] * len(days)))
    monkeypatch.setattr(client, 'fetch_bars', bars)
    with pytest.raises(RuntimeError, match="missing, infinite or NaN adjustment factor.*2020-09-01"):
        client.adjustment_factors('AAPL', date(2020, 8, 28), date(2020, 9, 1))


def test_corporate_action_values(client):
    dividends = client.get_dividends('SPY', date(2023, 12, 1), date(2024, 1, 3))
    assert dividends.select('ex_dividend_date', 'cash_amount').rows() == [(date(2023, 12, 15), 1.)]
    splits = client.get_splits('AAPL', date(2020, 8, 28), date(2020, 9, 2))
    assert splits.select('execution_date', 'split_from', 'split_to').rows() == [(date(2020, 8, 31), 1, 4)]


@pytest.mark.parametrize('name,args,kwargs,expected', [
    ('ticker_reference_data', ('KWR',), {}, dict(active=True, list_date=date(1990, 1, 2), ticker='KWR')),
    ('has_any_quotes_or_trades', ('KWR', date(2024, 1, 2)), {}, (True, True)),
    ('has_any_quotes', ('KWR', date(2024, 1, 2)), {}, True),
    ('has_any_trades', ('KWR', date(2024, 1, 2)), {}, True),
    # Unadjusted close is 100 + day of month; adjusted values before 2024-01-02 are halved.
    ('fetch_day_summary', ('KWR', date(2024, 1, 2)), {'adjusted': False},
     dict(open=100., close=102., high=103., low=99., volume=123456., afterHours=None, preMarket=None, adjusted=False)),
    ('fetch_day_summary', ('KWR', date(2023, 12, 29)), {'adjusted': True},
     dict(open=63.5, close=64.5, high=65., low=63., volume=123456., afterHours=None, preMarket=None, adjusted=True)),
    ('list_all_contracts_for_expiry', ('SPY', date(2024, 1, 2), date(2024, 1, 5)), {},
     [synthetic['contract'](expiry='2024-01-05')]),
    ('option_contract_overview', ('O:SPY240102C00475000',), {'as_of': date(2024, 1, 2)},
     synthetic['contract']('O:SPY240102C00475000')),
])
def test_endpoint_values(client, name, args, kwargs, expected):
    assert getattr(client, name)(*args, **kwargs) == expected


def test_consistent_prev_close_rescales_adjusted_previous_close(client, monkeypatch):
    # prev_close = adjusted previous close * unadjusted today / adjusted today = 40 * 100 / 50.
    # 2024-01-16 follows the MLK holiday, so the previous business day is Friday 2024-01-12.
    closes = {(date(2024, 1, 12), True): 40., (date(2024, 1, 12), False): 90.,
              (date(2024, 1, 16), True): 50., (date(2024, 1, 16), False): 100.}
    monkeypatch.setattr(MassiveClient, '_PREV_CLOSE_CACHE', {})
    monkeypatch.setattr(client, 'fetch_day_summary',
                        lambda ticker, d, *, adjusted, can_be_none=False: dict(close=closes[(d, adjusted)]))
    assert client.consistent_prev_close('KWR', date(2024, 1, 16)) == 80.


def test_trades_and_quotes_sorted_by_timestamp_then_sequence_in_new_york_time(client, monkeypatch):
    # July: New York is on daylight time, UTC-4. Rows arrive as (t2, 1), (t1, 5), (t1, 3).
    t1 = int(datetime(2024, 7, 15, 13, 30, tzinfo=timezone.utc).timestamp()) * 10**9
    t2 = t1 + 1
    keys = [(t2, 1), (t1, 5), (t1, 3)]
    trades = [dict(price=float(seq), size=1., sequence_number=seq, sip_timestamp=ts, conditions=[]) for ts, seq in keys]
    quotes = [dict(bid_price=float(seq), ask_price=seq + 1., bid_size=1., ask_size=1., sequence_number=seq, sip_timestamp=ts)
              for ts, seq in keys]
    # Documented schema, docs/massive/index.md "Trade and quote schema".
    documented = {
        'fetch_trades': (trades, {'ts_ns': pl.Datetime('ns', 'America/New_York'), 'price': pl.Float64, 'size': pl.Float64,
                                  'trade_code': pl.UInt32, 'sequence_number': pl.UInt64}),
        'fetch_quotes': (quotes, {'ts_ns': pl.Datetime('ns', 'America/New_York'), 'bid_price': pl.Float64,
                                  'bid_size': pl.Float64, 'ask_price': pl.Float64, 'ask_size': pl.Float64,
                                  'sequence_number': pl.UInt64}),
    }
    for name, (payload, schema) in documented.items():
        monkeypatch.setattr(client, 'get', lambda *a, payload=payload, **k: {'results': payload})
        result = getattr(client, name)('KWR', date(2024, 7, 15))
        assert dict(result.schema) == schema
        assert result['sequence_number'].to_list() == [3, 5, 1]
        assert result['ts_ns'].cast(pl.Int64).to_list() == [t1, t1, t2]
        first = result['ts_ns'][0]
        assert (first.hour, first.minute, first.utcoffset()) == (9, 30, timedelta(hours=-4))


def test_option_bars_accept_provider_ticker_in_cache_key(client):
    # Use the cache wrapper: the old UID failed before reaching the endpoint.
    result = MassiveClient.fetch_bars(client, 'O:SPY240102C00475000', date(2024, 1, 2),
                                      date(2024, 1, 2), adjusted=False, timespan='day', override_cache_mode='off')
    assert result.height > 0
    assert result.schema == MassiveClient.SCHEMA_BARS


def test_missing_day_summary(client):
    assert client.fetch_day_summary('KWR', date(2024, 1, 6), adjusted=False, can_be_none=True) is None


def test_pagination_replays_synthetic_pages(client, monkeypatch, responses):
    pages = iter(responses['pagination_pages'])
    monkeypatch.setattr(client, 'get', lambda *args, **kwargs: next(pages))
    result = client.paginate(client.BASE_URL + '/v3/reference/options/contracts', {})
    assert len(result) == 2
    assert len({p['ticker'] for p in result}) == 2


@pytest.mark.parametrize("ticker,trade_price,trade_size,trade_ns,bid,ask,quote_ns", [
    ("KWR", 101., 2., 1704205800000000000, 100., 102., 1704205800000000000),
    ("O:SPY240102C00475000", .5, 2., 1704205800000000000, .49, .51, 1704205800000000000),
])
def test_trade_and_quote_values(client, ticker, trade_price, trade_size, trade_ns, bid, ask, quote_ns):
    trades = client.fetch_trades(ticker, date(2024, 1, 2))
    quotes = client.fetch_quotes(ticker, date(2024, 1, 2))
    assert trades["price"][0] == pytest.approx(trade_price)
    assert trades["size"][0] == trade_size
    assert trades["ts_ns"].cast(pl.Int64)[0] == trade_ns
    assert quotes["bid_price"][0] == pytest.approx(bid)
    assert quotes["ask_price"][0] == pytest.approx(ask)
    assert quotes["ts_ns"].cast(pl.Int64)[0] == quote_ns


def test_daily_bar_values(client):
    bars = client.fetch_bars("KWR", date(2024, 1, 2), date(2024, 1, 2), adjusted=False, timespan="day")
    assert bars["ts_ms"].dt.date().to_list() == [date(2024, 1, 2)]
    assert bars.select("open", "high", "low", "close", "volume", "vwap", "num_trades").row(0) == pytest.approx(
        (101., 104., 100., 103., 123456., 102., 2345))


@pytest.mark.parametrize("name,schema", [
    ("fetch_trades", MassiveClient.SCHEMA_TRADES), ("fetch_quotes", MassiveClient.SCHEMA_QUOTES),
    ("fetch_bars", MassiveClient.SCHEMA_BARS),
])
def test_empty_market_responses_keep_schema(client, monkeypatch, name, schema):
    monkeypatch.setattr(client, "get", lambda *a, **k: {"results": []})
    args = ("KWR", date(2024, 1, 2)) + ((date(2024, 1, 2),) if name == "fetch_bars" else ())
    kwargs = {"adjusted": False, "timespan": "day"} if name == "fetch_bars" else {}
    result = getattr(client, name)(*args, **kwargs)
    assert result.is_empty() and result.schema == schema


def test_missing_reference_and_absent_observations(client, monkeypatch):
    monkeypatch.setattr(client, "get", lambda *a, **k: {"results": []})
    assert client.has_any_quotes("KWR", date(2024, 1, 2)) is False
    assert client.has_any_trades("KWR", date(2024, 1, 2)) is False
    with pytest.raises(FileNotFoundError):
        client.ticker_reference_data("KWR")


def test_invalid_bar_requests_fail_before_transport(client, monkeypatch):
    def blocked(*a, **k):
        raise AssertionError("Invalid bar request reached transport")
    monkeypatch.setattr(client, "get", blocked)
    with pytest.raises(ValueError, match="timespan"):
        client.fetch_bars("KWR", date(2024, 1, 2), date(2024, 1, 2), adjusted=False, timespan="invalid")
    with pytest.raises(ValueError, match="start date"):
        client.fetch_bars("KWR", date(2024, 1, 3), date(2024, 1, 2), adjusted=False, timespan="day")


def test_split_ratios_keep_fractions(client):
    # Massive reports stock dividends and odd splits with ratios that are not whole numbers
    splits = client.get_splits('XYZ', date(2021, 5, 1), date(2021, 5, 5))
    assert splits.select('split_from', 'split_to').rows() == [(1., 1.05)]
