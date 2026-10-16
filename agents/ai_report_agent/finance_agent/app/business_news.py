"""공식 사업 후보별 뉴스 계획과 순환 선택. 사업부의 확정 분류는 아니다."""
import re
from .business_research import hits, AREAS
from .research import _grams


def search_queries(dossier):
    plans=[]
    for area in dossier['areas']:
        text=' '.join(x['text'] for x in area['excerpts'])
        # 회사명에 따른 분기 없이 공시에 확인된 제품 어휘를 검색어로 사용한다.
        product=next((w for w in ('HBM','DRAM','NAND') if hits(text,(w,))),None)
        query=product if area['key']=='memory' and product else area['query']
        plans.append({'area':area['key'],'label':area['label'],'query':query,
                      'anchor_source_ids':area['anchor_source_ids']})
    return plans


def matches_area(document,key):
    terms=next(a[2] for a in AREAS if a[0]==key)
    return document.coverage!='title' and hits(document.title+' '+document.content,terms)


def rank_area_news(documents,key):
    terms=next(a[2] for a in AREAS if a[0]==key)
    # 사업 어휘가 제목에 있는 기사를 우선한다. 매매/수상/할인 기사에 요약상 사업
    # 언급이 있다는 이유만으로 해당 사업의 대표 기사가 되지 않도록 한다.
    return sorted(documents,key=lambda d:(
        bool(re.search(r'주가|지분율|외국인|INDEX|할인|페스타|어워드|수상',d.title,re.I)),
        not hits(d.title,terms),-d.published_at.timestamp(),d.source_id))


def diverse_news(banks, limit):
    """사업별 첫 기사를 먼저 선택. 거의 같은 사건 제목은 전역에서 하나만 남긴다."""
    selected=[]
    for rank in range(max((len(bank) for bank in banks),default=0)):
        for bank in banks:
            if rank>=len(bank): continue
            d=bank[rank]
            grams=_grams(d.title)
            duplicate=any(d.source_id==s.source_id or (
                d.published_at.date()==s.published_at.date() and
                (d.event_id and d.event_id==s.event_id or
                 len(grams & _grams(s.title))/max(1,len(grams | _grams(s.title)))>=0.6)) for s in selected)
            if not duplicate: selected.append(d)
            if len(selected)>=limit: return selected
    return selected
