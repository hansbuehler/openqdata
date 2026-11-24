"""Contract rejection and split-coordinate checks with invented provider inputs."""
from __future__ import annotations

from datetime import date

import pytest
from click.testing import CliRunner

from openqdata.massive import MassiveClient
from openqdata.massive.options import contracts
from openqdata.massive.options.contracts import (
    REJECTED,
    ContractsFilter,
    filter_contracts,
)
from openqdata.pool import PoolConfig

# Option volume (contracts) on the previous business day and today; cash volume is volume * mid(open, close) / 1000
# at open = close = 0.5, so 2000 contracts are 1k USD. None means no daily summary.
VOLUMES = {'used': (2000., 2000.), 'prev_low': (500., 5000.), 'today_low': (5000., 500.),
           'prev_missing': (None, 2000.), 'no_trades_today': (2000., 2000.), 'no_previous': (2000., 2000.),
           'no_today': (2000., 2000.), 'expiry': (2000., 2000.), 'moneyness': (2000., 2000.), 'nms_only': (2000., 2000.)}


def _filter(monkeypatch, synthetic_massive, d: date, prev_d: date, contracts: list[dict], config: ContractsFilter,
            drop_no_trades_today: bool = False) -> dict[str, int]:
    """Run ``filter_contracts`` with an underlying at adjusted close 50 and unadjusted 999 (prev) / 100 (today)."""
    monkeypatch.setattr(MassiveClient, 'list_all_contracts_expiring_after_day', lambda *a, **kw: contracts)

    def summary(self, ticker, day, *, adjusted, can_be_none=False):
        assert day in (d, prev_d), day
        if ticker == 'SPY':
            close = 50. if adjusted else 999. if day == prev_d else 100.
            return dict(open=close, close=close, volume=10000.)
        assert not adjusted
        volume = VOLUMES[ticker][day == d]
        return None if volume is None else dict(open=.5, close=.5, volume=volume)

    def activity(self, ticker, day):
        if ticker == 'no_previous' and day == prev_d:
            return False, False
        if day == d:
            return ticker != 'no_today', ticker != 'no_trades_today'
        return True, True

    monkeypatch.setattr(MassiveClient, 'fetch_day_summary', summary)
    monkeypatch.setattr(MassiveClient, 'has_any_quotes_or_trades', activity)
    frame = filter_contracts.__wrapped__('SPY', d, config, exclude_half_days=True,
                                        drop_no_trades_today=drop_no_trades_today,
                                        pool_config=PoolConfig(num_workers=4, threading=True))
    assert frame['prev_bus_date'].unique().to_list() == [prev_d]
    return frame


@pytest.mark.parametrize('drop_no_trades_today', [False, True])
def test_filter_contracts_reject_codes(monkeypatch, synthetic_massive, drop_no_trades_today) -> None:
    expected = dict(used=REJECTED.USED, expiry=REJECTED.EXPIRY, moneyness=REJECTED.MONEYNESS,
                    nms_only=REJECTED.MONEYNESS,             # |NMS| > max_mns although |NMS5| <= max_mns
                    prev_low=REJECTED.VOLUME,                # the volume filter reads the previous day ...
                    today_low=REJECTED.USED,                 # ... not today
                    prev_missing=REJECTED.PREV_VOLUME_MISSING,
                    no_previous=REJECTED.PREV_NO_QUOTES_OR_TRADES, no_today=REJECTED.NO_TODAY_QUOTES,
                    no_trades_today=REJECTED.NO_TODAY_TRADES if drop_no_trades_today else REJECTED.USED)
    strikes = dict(moneyness=200., nms_only=107.5)
    contracts = [synthetic_massive['contract'](name, expiry='2024-06-21' if name == 'expiry' else '2024-01-19',
                                               strike=strikes.get(name, 100.)) for name in expected]
    frame = _filter(monkeypatch, synthetic_massive, date(2024, 1, 2), date(2023, 12, 29), contracts,
                    ContractsFilter(max_dte=25, max_mns=3., min_opt_vol_k=1.), drop_no_trades_today)
    assert dict(zip(frame['ticker'], frame['reject_code'], strict=True)) == expected
    # Moneyness is taken against the adjusted previous close rescaled to today's unadjusted level: 50 * 100 / 50.
    assert frame['spot_prev_close'].unique().to_list() == [999.]
    assert frame['spot_adj_prev_close'].unique().to_list() == [50.]
    assert frame['spot_ref_prev_close'].unique().to_list() == [100.]
    rows = {row['ticker']: row for row in frame.iter_rows(named=True)}
    assert rows['used']['days_to_exp'] == 12                 # 2024-01-02 to 2024-01-19 skips the MLK holiday
    assert (rows['used']['nms'], rows['used']['nms5']) == (0., 0.)
    assert (rows['nms_only']['nms'], rows['nms_only']['nms5']) == pytest.approx((3.3257, 2.8672), abs=1e-4)
    assert (rows['prev_low']['approx_cash_vol_prev_k'], rows['prev_low']['approx_cash_vol_today_k']) == (.25, 2.5)
    assert rows['prev_missing']['approx_cash_vol_prev_k'] is None


@pytest.mark.parametrize('max_mns,max_mns5,expected', [
    (3.5, None, REJECTED.USED),          # NMS 3.33 passes; NMS5 is not checked
    (3.5, 2.8, REJECTED.MONEYNESS),      # NMS5 2.87 fails max_mns5
    (3.5, 2.9, REJECTED.USED),
])
def test_filter_contracts_nms5_applies_only_through_max_mns5(monkeypatch, synthetic_massive, max_mns, max_mns5, expected):
    contracts = [synthetic_massive['contract']('used', expiry='2024-01-19'),
                 synthetic_massive['contract']('nms_only', expiry='2024-01-19', strike=107.5)]
    frame = _filter(monkeypatch, synthetic_massive, date(2024, 1, 2), date(2023, 12, 29), contracts,
                    ContractsFilter(max_dte=25, max_mns=max_mns, max_mns5=max_mns5, min_opt_vol_k=1.))
    assert frame['reject_code'].to_list() == [REJECTED.USED, expected]


def test_filter_contracts_keeps_chain_when_all_statically_rejected(monkeypatch, synthetic_massive):
    contracts = [synthetic_massive['contract']('expiry', expiry='2024-06-21'),
                 synthetic_massive['contract']('moneyness', expiry='2024-01-19', strike=200.)]
    frame = _filter(monkeypatch, synthetic_massive, date(2024, 1, 2), date(2023, 12, 29), contracts,
                    ContractsFilter(max_dte=25, max_mns=3., min_opt_vol_k=1.))
    assert frame['reject_code'].to_list() == [REJECTED.MONEYNESS, REJECTED.EXPIRY]


def test_filter_contracts_counts_business_days_to_expiry(monkeypatch, synthetic_massive) -> None:
    # Friday 2024-01-12: Monday 2024-01-15 is MLK day, so Wednesday 2024-01-17 is two business days out.
    contracts = [synthetic_massive['contract']('used', expiry='2024-01-17'),
                 synthetic_massive['contract']('expiry', expiry='2024-01-18')]
    frame = _filter(monkeypatch, synthetic_massive, date(2024, 1, 12), date(2024, 1, 11), contracts,
                    ContractsFilter(max_dte=2, max_mns=3., min_opt_vol_k=1.))
    assert frame.select('ticker', 'days_to_exp', 'reject_code').rows() == [
        ('used', 2, REJECTED.USED), ('expiry', 3, REJECTED.EXPIRY)]


@pytest.mark.parametrize("flag,exclude_half_days", [([], True), (["--halfdays"], False)])
def test_contracts_cli_honours_halfdays_and_passes_dates(monkeypatch, flag, exclude_half_days):
    seen = []
    monkeypatch.setattr(contracts, "filter_contracts_between", lambda ticker, date_range, **kw: seen.append((ticker, date_range)))
    result = CliRunner().invoke(contracts.main, ["SPY", "QQQ", "--period", "2024-12-20", "2024-12-31", "--workers", "0", *flag])
    assert result.exit_code == 0, result.output
    assert [t for t, _ in seen] == ["SPY", "QQQ"]
    for _, date_range in seen:
        assert date_range.exclude_half_days is exclude_half_days
        assert (date_range.start, date_range.end) == (date(2024, 12, 20), date(2024, 12, 31))
        assert type(date_range.start) is date and "00:00" not in str(date_range)
