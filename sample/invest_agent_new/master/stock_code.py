"""KOSPI/KOSDAQ 주식·ETF 마스터를 파싱하고 stocks.csv에 저장한다.

KIS 공식 고정폭 레이아웃을 유지하며 시장과 문자열 코드를 보존한다.
"""
if __name__ == '__main__':
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pathlib import Path
from master.io_utils import download_master, read_csv, write_csv

MARKETS = {
    "kospi": {
        "tail_len": 228,
        "field_specs": [2, 1, 4, 4, 4,
                        1, 1, 1, 1, 1,
                        1, 1, 1, 1, 1,
                        1, 1, 1, 1, 1,
                        1, 1, 1, 1, 1,
                        1, 1, 1, 1, 1,
                        1, 9, 5, 5, 1,
                        1, 1, 2, 1, 1,
                        1, 2, 2, 2, 3,
                        1, 3, 12, 12, 8,
                        15, 21, 2, 7, 1,
                        1, 1, 1, 1, 9,
                        9, 9, 5, 9, 8,
                        9, 3, 1, 1, 1
                        ],
        "part2_columns": ['그룹코드', '시가총액규모', '지수업종대분류', '지수업종중분류', '지수업종소분류',
                          '제조업', '저유동성', '지배구조지수종목', 'KOSPI200섹터업종', 'KOSPI100',
                          'KOSPI50', 'KRX', 'ETP', 'ELW발행', 'KRX100',
                          'KRX자동차', 'KRX반도체', 'KRX바이오', 'KRX은행', 'SPAC',
                          'KRX에너지화학', 'KRX철강', '단기과열', 'KRX미디어통신', 'KRX건설',
                          'Non1', 'KRX증권', 'KRX선박', 'KRX섹터_보험', 'KRX섹터_운송',
                          'SRI', '기준가', '매매수량단위', '시간외수량단위', '거래정지',
                          '정리매매', '관리종목', '시장경고', '경고예고', '불성실공시',
                          '우회상장', '락구분', '액면변경', '증자구분', '증거금비율',
                          '신용가능', '신용기간', '전일거래량', '액면가', '상장일자',
                          '상장주수', '자본금', '결산월', '공모가', '우선주',
                          '공매도과열', '이상급등', 'KRX300', 'KOSPI', '매출액',
                          '영업이익', '경상이익', '당기순이익', 'ROE', '기준년월',
                          '시가총액', '그룹사코드', '회사신용한도초과', '담보대출가능', '대주가능'
                          ],
    },
    "kosdaq": {
        "tail_len": 222,
        "field_specs": [2, 1, 4, 4, 4,
                        1, 1, 1, 1, 1,
                        1, 1, 1, 1, 1,
                        1, 1, 1, 1, 1,
                        1, 1, 1, 1, 1,
                        1, 9, 5, 5, 1,
                        1, 1, 2, 1, 1,
                        1, 2, 2, 2, 3,
                        1, 3, 12, 12, 8,
                        15, 21, 2, 7, 1,
                        1, 1, 1, 9, 9,
                        9, 5, 9, 8, 9,
                        3, 1, 1, 1
                        ],
        "part2_columns": ['그룹코드', '시가총액규모', '지수업종대분류', '지수업종중분류', '지수업종소분류',
                          '벤처기업', '저유동성', 'KRX', 'ETP', 'KRX100',
                          'KRX자동차', 'KRX반도체', 'KRX바이오', 'KRX은행', 'SPAC',
                          'KRX에너지화학', 'KRX철강', '단기과열', 'KRX미디어통신', 'KRX건설',
                          '투자주의환기', 'KRX증권', 'KRX선박', 'KRX섹터_보험', 'KRX섹터_운송',
                          'KOSDAQ150', '기준가', '매매수량단위', '시간외수량단위', '거래정지',
                          '정리매매', '관리종목', '시장경고', '경고예고', '불성실공시',
                          '우회상장', '락구분', '액면변경', '증자구분', '증거금비율',
                          '신용가능', '신용기간', '전일거래량', '액면가', '상장일자',
                          '상장주수', '자본금', '결산월', '공모가', '우선주',
                          '공매도과열', '이상급등', 'KRX300', '매출액', '영업이익',
                          '경상이익', '당기순이익', 'ROE', '기준년월', '시가총액',
                          '그룹사코드', '회사신용한도초과', '담보대출가능', '대주가능'
                          ],
    },
}


from execution_trace import traced

@traced('master/stock_code.py · parse_master')
def parse_master(data, market):
    spec = MARKETS[market]
    widths, columns = spec['field_specs'], spec['part2_columns']
    tail_size = sum(widths)  # 공식 tail_len에서 줄바꿈 1자리를 제외한 길이
    rows = []
    for number, row in enumerate(data.decode('cp949').splitlines(), 1):
        if len(row) < 21 + tail_size:
            raise ValueError(f'{market} 마스터 {number}행 길이 오류')
        prefix, suffix = row[:-tail_size], row[-tail_size:]
        result = {'단축코드': prefix[:9].strip(), '표준코드': prefix[9:21].strip(),
                  '한글명': prefix[21:].strip(), '시장': market.upper()}
        offset = 0
        for width, column in zip(widths, columns):
            result[column] = suffix[offset:offset + width].strip()
            offset += width
        if not result['단축코드'] or not result['한글명']:
            raise ValueError(f'{market} 마스터 {number}행 식별자 누락')
        rows.append(result)
    if not rows:
        raise ValueError(f'{market} 마스터가 비어 있습니다')
    return rows


@traced('master/stock_code.py · refresh_stock_codes')
def refresh_stock_codes(directory, *, downloader=download_master):
    rows = []
    for market in ('kospi', 'kosdaq'):
        parsed = parse_master(downloader(f'{market}_code.mst'), market)
        rows.extend(r for r in parsed if r['그룹코드'] in {'ST', 'EF'})
    if not rows:
        raise ValueError('주식/ETF 종목 데이터가 없습니다')
    fields = ['단축코드', '표준코드', '한글명', '시장', '그룹코드', '상장일자', '우선주',
              '지수업종대분류', '지수업종중분류', '지수업종소분류']
    write_csv(Path(directory) / 'stocks.csv', rows, fields)
    return len(rows)


def load_stock_code(path=None):
    return read_csv(path or Path(__file__).resolve().parent / 'stocks.csv')


if __name__ == '__main__':
    print(f'종목 마스터 갱신: {refresh_stock_codes(Path(__file__).resolve().parent)}건')
