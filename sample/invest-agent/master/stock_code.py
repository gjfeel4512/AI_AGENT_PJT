'''코스피/코스닥 종목코드(kospi_code.mst, kosdaq_code.mst) 정제 후 stock_code.csv로 저장하는 파이썬 파일'''

import urllib.request
import ssl
import zipfile
import os
import pandas as pd

base_dir = os.getcwd()

# 시장별 마스터 파일 레이아웃
#   tail_len : 한 줄 끝에서부터 잘라낼 고정폭 영역 길이 (줄바꿈 포함)
#   field_specs / part2_columns : 고정폭 영역의 필드 폭과 컬럼명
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


def master_download(base_dir, market, verbose=False):
    cwd = os.getcwd()
    if (verbose): print(f"current directory is {cwd}")
    ssl._create_default_https_context = ssl._create_unverified_context

    urllib.request.urlretrieve(f"https://new.real.download.dws.co.kr/common/master/{market}_code.mst.zip",
                               os.path.join(base_dir, f"{market}_code.zip"))

    os.chdir(base_dir)
    if (verbose): print(f"change directory to {base_dir}")
    master_zip = zipfile.ZipFile(f'{market}_code.zip')
    master_zip.extractall()

    master_zip.close()

    if os.path.exists(f"{market}_code.zip"):
        os.remove(f"{market}_code.zip")


def get_master_dataframe(base_dir, market):
    spec = MARKETS[market]
    tail_len = spec["tail_len"]

    file_name = os.path.join(base_dir, f"{market}_code.mst")
    tmp_fil1 = os.path.join(base_dir, f"{market}_code_part1.tmp")
    tmp_fil2 = os.path.join(base_dir, f"{market}_code_part2.tmp")

    wf1 = open(tmp_fil1, mode="w", encoding="utf-8")
    wf2 = open(tmp_fil2, mode="w", encoding="utf-8")

    with open(file_name, mode="r", encoding="cp949") as f:
        for row in f:
            rf1 = row[0:len(row) - tail_len]
            rf1_1 = rf1[0:9].rstrip()
            rf1_2 = rf1[9:21].rstrip()
            rf1_3 = rf1[21:].strip()
            wf1.write(rf1_1 + ',' + rf1_2 + ',' + rf1_3 + '\n')
            rf2 = row[-tail_len:]
            wf2.write(rf2)

    wf1.close()
    wf2.close()

    # dtype=str : 005930 같은 종목코드의 앞자리 0이 숫자로 바뀌며 사라지는 것을 막는다
    part1_columns = ['단축코드', '표준코드', '한글명']
    df1 = pd.read_csv(tmp_fil1, header=None, names=part1_columns, encoding='utf-8', dtype=str)

    df2 = pd.read_fwf(tmp_fil2, widths=spec["field_specs"], names=spec["part2_columns"], dtype=str)

    df = pd.merge(df1, df2, how='outer', left_index=True, right_index=True)

    # clean temporary file and dataframe
    del (df1)
    del (df2)
    os.remove(tmp_fil1)
    os.remove(tmp_fil2)
    os.remove(file_name)  # 파싱이 끝난 원본 mst도 삭제

    print(f"{market} Done")

    return df


def load_stock_code(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'stock_code.csv')):
    """stock_code.csv를 읽는다. CSV에는 타입 정보가 없으므로 코드 컬럼을 문자열로 지정해야
    005930 같은 종목코드의 앞자리 0이 유지된다."""
    return pd.read_csv(path, dtype={'단축코드': str, '상장일자': str, '우선주': str}, encoding='utf-8-sig')


if __name__ == "__main__":
    frames = []
    for market in ("kospi", "kosdaq"):
        master_download(base_dir, market)
        frames.append(get_master_dataframe(base_dir, market))

    df = pd.concat(frames, ignore_index=True)

    # 그룹코드 ST(주식), EF(ETF)만 남기고 필요한 컬럼만 추린다
    df = df[df['그룹코드'].isin(['ST', 'EF'])]
    df = df[['단축코드', '한글명', '상장일자', '우선주']]

    # utf-8-sig : 엑셀에서 열어도 한글이 깨지지 않도록 BOM 포함
    df.to_csv(os.path.join(base_dir, 'stock_code.csv'), index=False, encoding='utf-8-sig')
    print(f"stock_code.csv 저장 완료 ({len(df)}건)")
