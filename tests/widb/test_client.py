"""Exercise the WIDB query layer against an in-memory SQLite stand-in for IvyDB.

Only the transport is replaced: SQL text, table resolution and conversions are the
package's own. The provider caches are bypassed by calling the undecorated methods.
"""
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.pool import StaticPool

import openqdata.widb.client as client_module
import openqdata.widb.connection as transport
from openqdata.widb.client import WIDBClient, WRDSCredentials

DAY = date(2005, 11, 21)
OPTION_COLUMNS = ("secid, date, symbol, optionid, am_settlement, cp_flag, strike_price, exdate, best_bid, best_offer, "
                  "volume, open_interest, impl_volatility, ss_flag, delta, gamma, vega, theta, expiry_indicator, contract_size")


def ivydb(library: str, tables: dict[str, tuple[str, list[str]]]) -> transport.PostgreSQLConnection:
    """An IvyDB-like schema ``library`` holding ``tables`` as (columns, rows)."""
    engine = create_engine("sqlite://", poolclass=StaticPool)  # one connection keeps the attached schema
    with engine.begin() as connection:
        connection.execute(text(f"ATTACH DATABASE ':memory:' AS {library}"))
        for name, (columns, rows) in tables.items():
            connection.execute(text(f"CREATE TABLE {library}.{name} ({columns})"))
            for row in rows:
                connection.execute(text(f"INSERT INTO {library}.{name} VALUES ({row})"))
    conn = object.__new__(transport.PostgreSQLConnection)
    conn.engine = engine
    return conn


def option_row(secid: int, day: str, symbol: str, strike_price_k: int) -> str:
    return f"{secid}, '{day}', '{symbol}', 7, 0, 'C', {strike_price_k}, '2006-01-20', 1.5, 1.7, 3, 40, .2, '0', .5, .01, 2., -1., 'w', 100"


@pytest.fixture
def connect(monkeypatch):
    """Install a stub connection and bypass the provider caches."""
    monkeypatch.setattr(client_module, "_TABLES_CACHE", {})
    monkeypatch.setattr(WIDBClient, "_credentials", WRDSCredentials(username="fixture"))
    for name in ["ticker_to_secid_map", "options", "zero_curve", "forwards", "spot_price"]:
        monkeypatch.setattr(WIDBClient, name, getattr(WIDBClient, name).__wrapped__)

    def install(conn: transport.PostgreSQLConnection) -> WIDBClient:
        monkeypatch.setattr(WIDBClient, "connect", staticmethod(lambda: conn))
        return WIDBClient()
    return install


@pytest.fixture
def client(connect) -> WIDBClient:
    return connect(ivydb("optionm_all", {
        # The year partition and the unpartitioned table hold different strikes.
        "opprcd2005": (OPTION_COLUMNS, [option_row(108105, "2005-11-21", "SPX A", 1250000),
                                        option_row(108105, "2005-11-22", "SPX B", 1260000),
                                        option_row(999, "2005-11-21", "OTHER", 50000)]),
        "opprcd": (OPTION_COLUMNS, [option_row(108105, "2005-11-21", "SPX BASE", 1000),
                                    option_row(108105, "2006-03-01", "SPX 2006", 1300500)]),
        "secprd": ("secid, date, close", ["108105, '2005-11-21', 1250.5", "108105, '2005-11-18', 1240.25"]),
        "zerocd": ("date, days, rate", ["'2005-11-21', 365, 4.4", "'2005-11-21', 7, 3.9", "'2005-11-22', 7, 9.9"]),
        "fwdprd2005": ("secid, date, expiration, amsettlement, forwardprice",
                       ["108105, '2005-11-21', '2006-01-20', 1, 1255.5", "999, '2005-11-21', '2006-01-20', 0, 1."]),
        "securd": ("ticker, secid", ["'SPX', 108105", "'XYZ', 999"]),
    }))


def test_options_use_year_partition_and_convert_strikes(client) -> None:
    result = client.options(108105, DAY)
    assert set(result.columns) <= WIDBClient.OPTION_COLS
    assert result.symbol.tolist() == ["SPX A"]  # matches secid and date, from opprcd2005 not opprcd
    assert result.strike_price.tolist() == [1250.]  # thousandths of a point to index points
    assert result.exercise_style.tolist() == ["E"]
    # Without a 2006 partition the unpartitioned table is used.
    later = client.options(108105, date(2006, 3, 1))
    assert later.symbol.tolist() == ["SPX 2006"] and later.strike_price.tolist() == [1300.5]


def test_spot_zero_curve_forwards_and_secid_queries(client) -> None:
    assert client.spot_price(108105, DAY) == 1250.5
    assert client.spot_price(108105, date(2005, 11, 18)) == 1240.25
    with pytest.raises(LookupError, match="No spot price"):
        client.spot_price(108105, date(2005, 11, 22))
    curve = client.zero_curve(DAY)
    assert curve[["days", "rate"]].to_dict("list") == {"days": [7, 365], "rate": [3.9, 4.4]}  # ascending days
    forwards = client.forwards(108105, DAY)
    assert forwards.to_dict("records") == [dict(date="2005-11-21", exdate="2006-01-20", am_settlement=1, forward_price=1255.5)]
    assert client.lookup_secid("SPX") == 108105 and client.lookup_ticker(999) == "XYZ"
    with pytest.raises(LookupError, match="'QQQ' not found"):
        client.lookup_secid("QQQ")


def test_library_fallback_and_missing_tables(connect) -> None:
    client = connect(ivydb("optionm", {"secprd2005": ("secid, date, close", ["1, '2005-11-21', 10."])}))
    # optionm_all is absent: use optionm; secprd falls back to its year partition.
    assert client.spot_price(1, DAY) == 10.
    with pytest.raises(RuntimeError, match=r"opprcd2005', 'opprcd'\] in library 'optionm'"):
        client.options(1, DAY)
    other = connect(ivydb("other", {}))
    with pytest.raises(RuntimeError, match="optionm_all' or 'optionm'"):
        other.zero_curve(DAY)
