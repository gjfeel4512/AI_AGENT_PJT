"""공개 마스터 다운로드·원자적 CSV 저장. 작업 폴더와 SSL 전역 설정을 바꾸지 않는다."""
import csv
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

import requests


def download_master(filename, session=requests):
    response = session.get(f'https://new.real.download.dws.co.kr/common/master/{filename}.zip', timeout=(10, 60))
    response.raise_for_status()
    # extractall 대신 필요한 파일만 메모리에서 읽어 경로 탈출/불필요한 파일 생성을 피한다.
    with ZipFile(BytesIO(response.content)) as archive:
        return archive.read(filename)


def write_csv(path, rows, fields):
    """쓰기 도중 실패해도 기존 정상 CSV를 덮어쓰지 않는다."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with NamedTemporaryFile('w', encoding='utf-8-sig', newline='', dir=path.parent, delete=False) as f:
            temp = Path(f.name)
            writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(rows)
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def read_csv(path):
    # csv.DictReader는 타입을 추측하지 않으므로 005930·0001이 그대로 유지된다.
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))
