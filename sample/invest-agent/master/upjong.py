'''업종코드(idxcode.mst) 정제 후 upjong.csv로 저장하는 파이썬 파일'''

import pandas as pd
import urllib.request
import ssl
import zipfile
import os

base_dir = os.getcwd()

def get_sector_master_dataframe(base_dir):

    ssl._create_default_https_context = ssl._create_unverified_context
    urllib.request.urlretrieve("https://new.real.download.dws.co.kr/common/master/idxcode.mst.zip",
                               os.path.join(base_dir, "idxcode.zip"))
    os.chdir(base_dir)

    idxcode_zip = zipfile.ZipFile('idxcode.zip')
    idxcode_zip.extractall()
    idxcode_zip.close()

    file_name = os.path.join(base_dir, "idxcode.mst")

    # 한 줄 구성: [0] 구분 1자리 + [1:5] 업종코드 4자리 + [5:] 업종명 (공백 패딩)
    rows = []
    with open(file_name, mode="r", encoding="cp949") as f:
        for row in f:
            tcode = row[1:5]  # 업종코드 4자리 (맨 앞 1자리 제거)
            tname = row[5:].rstrip()  # 업종명
            rows.append([tcode, tname])

    df = pd.DataFrame(rows, columns=['업종코드', '업종명'])

    # 다 쓴 zip과 원본 mst 삭제
    os.remove("idxcode.zip")
    os.remove(file_name)

    return df


def load_upjong(path=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'upjong.csv')):
    """upjong.csv를 읽는다. 0001 같은 업종코드의 앞자리 0이 유지되도록 문자열로 지정한다."""
    return pd.read_csv(path, dtype={'업종코드': str}, encoding='utf-8-sig')


if __name__ == "__main__":
    df2 = get_sector_master_dataframe(base_dir)
    # utf-8-sig : 엑셀에서 열어도 한글이 깨지지 않도록 BOM 포함
    df2.to_csv(os.path.join(base_dir, 'upjong.csv'), index=False, encoding='utf-8-sig')
    print(f"upjong.csv 저장 완료 ({len(df2)}건)")
