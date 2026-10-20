from types import SimpleNamespace
from datetime import date
from app.annual_history import collect, read_team_cache


def payload(year, accounts):
    return (year, {'fs_div': 'CFS', 'rcept_no': f'{year+1}0315000001', 'years': {str(year): accounts}})


class Dart:
    def __init__(self):
        self.calls = []
        self.warnings = []

    def json(self, endpoint, **params):
        self.calls.append(params)
        year = params['bsns_year']
        return {'list': [dict(sj_div='IS', account_id='ifrs-full_ProfitLoss',
            account_nm='당기순이익', currency='KRW', rcept_no=f'{year+1}0315000001',
            thstrm_amount='-100000000')]}


COMPANY = {'corp_code': '00126380', 'code': '005930'}
REQUEST = SimpleNamespace(as_of=date(2026, 10, 19))


def test_complete_db_means_no_dart_and_zero_is_preserved():
    dart = Dart()
    records = [payload(y, dict(revenue=0, operating_income=-20, net_income=30)) for y in range(2021, 2026)]
    sources = collect(dart, COMPANY, REQUEST, lambda *_: records)
    assert len(sources) == 15 and not dart.calls
    assert all(s.provider == 'team-db' for s in sources)
    assert sources[0].financial.value == 0


def test_only_missing_years_and_metrics_are_filled():
    dart = Dart()
    records = [payload(y, dict(revenue=100, operating_income=200, net_income=300)) for y in range(2021, 2026)]
    records[-1][1]['years']['2025']['net_income'] = None
    sources = collect(dart, COMPANY, REQUEST, lambda *_: records)
    assert [p['bsns_year'] for p in dart.calls] == [2025]
    assert len(sources) == 15
    last = sources[-1]
    assert last.financial.metric == '당기순이익' and last.financial.value == -1
    assert last.provider == 'opendart'
    assert sources[-2].provider == 'team-db'


def test_future_receipt_not_used_and_missing_not_zero():
    dart = Dart()
    request = SimpleNamespace(as_of=date(2026, 1, 1))
    record = payload(2025, dict(revenue=100, operating_income=200, net_income=300))
    sources = collect(dart, COMPANY, request, lambda *_: [record])
    assert not any(s.financial.year == 2025 for s in sources)
    assert not any(s.provider == 'team-db' for s in sources)


def test_db_connection_is_read_only(monkeypatch):
    import psycopg
    statements = []
    class Cursor:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def execute(self, query, params): statements.append((query, params))
        def fetchall(self): return []
    class Connection(Cursor):
        def cursor(self): return Cursor()
    def connect(**kwargs):
        assert 'default_transaction_read_only=on' in kwargs['options']
        return Connection()
    monkeypatch.setenv('FINANCE_TEAM_DATABASE_URL', 'postgresql://unused')
    monkeypatch.setattr(psycopg, 'connect', connect)
    assert read_team_cache('00126380', list(range(2021, 2026))) == []
    assert len(statements) == 1 and statements[0][0].startswith('SELECT ')
    # The team writer persists its DART fs_div as the cache key.
    assert statements[0][1] == ('00126380', 2021, 2025, 'CFS')
