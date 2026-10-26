"""시작 시 갱신한 CSV만 읽어서 종목/업종 코드를 찾는다. LLM 추측값은 사용하지 않는다."""
import json
from pathlib import Path
from master.io_utils import read_csv


class MasterLookupError(ValueError):
    pass


from execution_trace import traced

@traced('master/lookup.py · read_master_files')
def read_master_files(root):
    directory = Path(root) / 'master'
    marker = directory / 'ready.json'
    if not marker.exists():
        raise RuntimeError('마스터 준비가 완료되지 않았습니다. main.py 또는 llm_demo.py를 실행하세요')
    manifest = json.loads(marker.read_text(encoding='utf-8'))
    stocks, sectors, calendar = (read_csv(directory / name) for name in ('stocks.csv', 'upjong.csv', 'calendar.csv'))
    if [len(stocks), len(sectors), len(calendar)] != [manifest['stocks'], manifest['sectors'], manifest['calendar_days']]:
        raise RuntimeError('마스터 CSV와 갱신 기록이 다릅니다. 시작 갱신을 다시 실행하세요')
    aliases_path = directory / 'stock_aliases.csv'
    aliases = {r['stock_code']: r['aliases'] for r in read_csv(aliases_path)} if aliases_path.exists() else {}
    normalized_stocks = [{'name': r['한글명'], 'stock_code': r['단축코드'], 'market': r['시장'],
                          'aliases': aliases.get(r['단축코드'], ''), 'listing_date': r['상장일자'],
                          'group': r['그룹코드']} for r in stocks]
    normalized_sectors = [{'name': r['업종명'], 'sector_code': r['업종코드'], 'group': r['구분']} for r in sectors]
    for rows, code_field in ((normalized_stocks, 'stock_code'), (normalized_sectors, 'sector_code')):
        codes = [r[code_field] for r in rows]
        if not all(codes) or len(codes) != len(set(codes)):
            raise ValueError('마스터 식별자가 비었거나 중복되었습니다')
    return normalized_stocks, normalized_sectors, {r['bass_dt']: r for r in calendar}


class MasterIndex:
    def __init__(self, stocks, sectors):
        self.rows = {'stock': stocks, 'sector': sectors}

    def search(self, name, kind, *, limit=20):
        if kind not in self.rows:
            raise MasterLookupError('조회 종류는 stock 또는 sector여야 합니다')
        term = name.strip().casefold()
        if not term:
            raise MasterLookupError('검색할 이름이 필요합니다')
        rows = self.rows[kind]
        key = 'stock_code' if kind == 'stock' else 'sector_code'
        def names(row):
            return [row['name'].casefold(), row[key].casefold(), *row.get('aliases', '').casefold().split('|')]
        exact = [r for r in rows if term in names(r)]
        matches = exact or [r for r in rows if any(term in value for value in names(r))]
        if not matches:
            # 오타 후보도 다운로드한 마스터 안에서만 찾는다. 코드/영문 짧은 조각은 퍼지 추정하지 않는다.
            from difflib import SequenceMatcher
            ranked = sorted(((max(SequenceMatcher(None, term, value).ratio()
                                  for value in [r['name'].casefold(), *r.get('aliases', '').casefold().split('|')]
                                  if value), r) for r in rows), key=lambda item: -item[0]) if len(term)>=3 else []
            plausible = [(score,row) for score,row in ranked if score>=0.7]
            clear = bool(plausible) and (len(plausible)==1 or plausible[0][0]-plausible[1][0]>=0.08)
            return {'kind': kind, 'query': name, 'match_type': 'fuzzy' if plausible else 'not_found',
                    'total': len(plausible), 'matches': [row for _,row in plausible[:limit]],
                    'similarities': [round(score,4) for score,_ in plausible[:limit]],
                    'suggested_name': plausible[0][1]['name'] if clear else None,
                    'source': f"master/{'stocks' if kind == 'stock' else 'upjong'}.csv"}
        return {'kind': kind, 'query': name, 'match_type': 'exact' if exact else 'partial',
                'total': len(matches), 'matches': matches[:limit],
                'source': f"master/{'stocks' if kind == 'stock' else 'upjong'}.csv"}

    def resolve(self, name, kind):
        result = self.search(name, kind)
        if result['match_type'] != 'exact' or result['total'] != 1:
            choices = ', '.join(r['name'] for r in result['matches'][:5]) or '없음'
            raise MasterLookupError(f'{kind} 이름을 하나로 확정할 수 없습니다. 정확한 CSV 이름을 확인하세요. 후보: {choices}')
        return result['matches'][0]

    def question_matches(self, question, kind):
        """전체 마스터를 프롬프트에 넣지 않고 원문에 등장한 이름/별칭만 제공한다."""
        term = question.casefold()
        return [r for r in self.rows[kind] if any(n and n in term for n in
            [r['name'].casefold(), *r.get('aliases', '').casefold().split('|')])]
