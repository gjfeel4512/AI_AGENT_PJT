"""복사한 그래프 테스트는 테스트 전용 CSV를 사용한다. 운영 CSV/통신을 대체하지 않는다."""
import json
from pathlib import Path
import sys
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def isolated_master_csv(tmp_path, monkeypatch):
    from master.io_utils import write_csv
    import ontology.loader as loader
    from master.lookup import read_master_files
    directory = tmp_path / 'master'
    write_csv(directory / 'stocks.csv', [
        {'단축코드':'005930','한글명':'삼성전자','시장':'KOSPI','상장일자':'19750611','그룹코드':'ST'},
        {'단축코드':'000660','한글명':'SK하이닉스','시장':'KOSPI','상장일자':'19961226','그룹코드':'ST'},
        {'단축코드':'069500','한글명':'KODEX 200','시장':'KOSPI','상장일자':'20021014','그룹코드':'EF'}],
        ['단축코드','한글명','시장','상장일자','그룹코드'])
    write_csv(directory / 'upjong.csv', [{'구분':'0','업종코드':'0001','업종명':'종합'},
        {'구분':'4','업종코드':'4003','업종명':'KRX 반도체'}], ['구분','업종코드','업종명'])
    from datetime import date, timedelta
    days=[date(2026,1,1)+timedelta(days=n) for n in range(365)]
    write_csv(directory / 'calendar.csv', [{'bass_dt':d.strftime('%Y%m%d'), 'opnd_yn':'Y' if d.weekday()<5 else 'N',
        'bzdy_yn':'Y' if d.weekday()<5 else 'N'} for d in days], ['bass_dt','opnd_yn','bzdy_yn'])
    (directory / 'ready.json').write_text(json.dumps({'stocks':3,'sectors':2,'calendar_days':365}))
    monkeypatch.setattr(loader, 'read_master_files', lambda root:
        read_master_files(tmp_path if Path(root).resolve() == ROOT else root))
    return tmp_path
