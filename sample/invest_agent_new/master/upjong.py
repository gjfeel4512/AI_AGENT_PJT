"""idxcode.mst를 upjong.csv로 저장. 구분/업종코드는 문자열로 보존한다."""
if __name__ == '__main__':
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pathlib import Path
from master.io_utils import download_master, read_csv, write_csv


from execution_trace import traced

@traced('master/upjong.py · parse_sector_master')
def parse_sector_master(data):
    rows = []
    for number, line in enumerate(data.decode('cp949').splitlines(), 1):
        # 실제 파일의 99999 + 공백 행은 이름 없는 예약 구분이다. 조회 후보에 포함하지 않는다.
        if line[:5] == '99999' and not line[5:].strip():
            continue
        if len(line) < 6 or not line[1:5].strip() or not line[5:].strip():
            raise ValueError(f'업종 마스터 {number}행 형식 오류')
        # 첫 글자 구분을 삭제하지 않는다. ETF 등 문자로 시작하는 코드도 존재한다.
        rows.append({'구분': line[0], '업종코드': line[1:5], '업종명': line[5:].strip()})
    if not rows:
        raise ValueError('업종 마스터가 비어 있습니다')
    return rows


@traced('master/upjong.py · refresh_sector_codes')
def refresh_sector_codes(directory, *, downloader=download_master):
    rows = parse_sector_master(downloader('idxcode.mst'))
    write_csv(Path(directory) / 'upjong.csv', rows, ['구분', '업종코드', '업종명'])
    return len(rows)


def load_upjong(path=None):
    return read_csv(path or Path(__file__).resolve().parent / 'upjong.csv')


if __name__ == '__main__':
    print(f'업종 마스터 갱신: {refresh_sector_codes(Path(__file__).resolve().parent)}건')
