"""공식 본문에서 발견한 사업 후보와 질문. 어휘 탐지이며 사업부 확정/답변 인증이 아니다."""
import re
from .research import eligible

# 기업명이 아닌 업종별 조사 어휘. 회사에 해당하는지는 공식 본문에서만 찾는다.
AREAS = (
    ('ev_battery', '전기차 배터리', ('전기차', '전기자동차', '자동차용', '자동차전지', 'EV'), '출하·고객 재고·가동률 변화가 수익성에 어떻게 연결되는가?', ('출하', '재고', '가동률', '수익성'), '전기차 배터리 가동률'),
    ('ess', 'ESS', ('ESS', '에너지저장', '에너지 저장'), '수주가 언제 출하·매출로 전환되며 투자 부담은 어떤가?', ('수주', '출하', '매출', '투자'), 'ESS 수주 공급'),
    ('small_battery', '소형전지', ('소형전지', '소형 전지', '전동공구'), '수요처별 출하와 제품 구성 변화가 손익에 어떤 영향을 주는가?', ('수요', '출하', '제품 구성', '손익'), '소형전지 수요'),
    ('materials', '전자재료', ('전자재료', '전자 재료'), '고객 생산량과 신제품 출시가 판매·수익성에 어떻게 연결되는가?', ('생산', '출시', '판매', '수익성'), '전자재료 실적'),
    ('memory', '메모리', ('HBM', 'DRAM', 'NAND', '메모리'), '가격·출하량·제품 구성이 이익을 어떻게 바꾸며 공급 제약은 있는가?', ('가격', '출하', '공급', '수율'), '메모리 가격 출하'),
    ('foundry', '파운드리', ('파운드리', 'foundry'), '가동률·수율 개선이 감가상각과 투자 부담을 상쇄하는가?', ('가동률', '수율', '감가상각', '투자'), '파운드리 가동률'),
    ('system_lsi', '시스템반도체', ('System LSI', '시스템LSI', '시스템 LSI', '시스템반도체'), '신제품 채택과 고객 수요가 출하 및 개발 비용 회수에 어떻게 연결되는가?', ('채택', '출하', '개발', '수요'), '시스템반도체 공급'),
    ('mobile', '모바일', ('스마트폰', '모바일', 'MX'), '판매량과 부품 원가 변화가 이익에 어떤 방향으로 작용하는가?', ('판매', '원가', '비용', '이익'), '스마트폰 원가 판매'),
    ('display', '디스플레이', ('디스플레이', 'OLED', 'LCD'), '고객 수요와 제품 구성·설비 부담이 수익성을 어떻게 바꾸는가?', ('수요', '제품 구성', '설비', '수익성'), '디스플레이 수익성'),
    ('appliances', '가전·TV', ('가전', 'TV', '냉장고', '세탁기'), '판매량·제품 구성·원가가 수익성을 어떻게 바꾸는가?', ('판매', '수요', '원가', '수익성'), '가전 TV 실적'),
    ('automotive', '전장·오디오', ('전장', '하만', 'Harman'), '고객 생산과 수주가 언제 매출·이익으로 전환되는가?', ('수주', '매출', '생산', '이익'), '전장 수주 실적'),
    ('lng', 'LNG', ('LNG', '액화천연가스'), '계약·가격과 공급 일정이 매출 및 현금흐름에 어떻게 연결되는가?', ('계약', '가격', '공급', '현금'), 'LNG 계약 공급'),
)


def hits(text, words):
    return any(re.search(r'(?<![A-Za-z0-9])' + re.escape(w) + (r'\d*[A-Z]*' if w=='HBM' else '') + r'(?![A-Za-z0-9])', text, re.I)
               if w.isascii() else w.casefold() in text.casefold() for w in words)


def business_mentions(text, key, terms):
    """소재의 전방 제품이나 보유 주식을 제조 사업으로 승격하지 않는다."""
    spans = list(re.finditer(r'[^\n.!?。]+', text))
    found = []
    for span in spans:
        sentence = span.group()
        if not hits(sentence, terms):
            continue
        if key in ('memory', 'mobile', 'display', 'foundry', 'system_lsi', 'appliances', 'automotive'):
            if any(w in sentence for w in ('소재', '전자재료', '주식', '지분', '전동공구', '소형전지', '소형 전지')):
                continue
            own = any(w in sentence for w in ('당사', '사업부', '사업 부문', '제조', '생산', '판매', '공급'))
            own = own or (key=='system_lsi' and bool(re.match(r'\s*System LSI는',sentence,re.I)))
            if not own:
                continue
        if key == 'ev_battery' and not hits(sentence, ('전지', '배터리')):
            continue
        found.append(span)
    return found


def build_dossier(documents, request, code):
    docs = [d for d in documents if eligible(d, request, code)]
    official = [d for d in docs if d.kind == 'disclosure' and d.coverage == 'body'
                and d.provider in ('opendart', 'samsung_newsroom')
                and (any(w in d.title for w in ('사업보고서', '반기보고서', '분기보고서'))
                     or d.earnings_status)]
    # DART와 공식 발표 외 제공자의 문서를 공식 자료로 승격하지 않는다.
    areas = []
    for key, label, terms, question, drivers, query in AREAS:
        anchors = [d for d in official if business_mentions(d.content, key, terms)]
        if not anchors:
            continue
        excerpts = []
        for d in anchors:
            matches=business_mentions(d.content,key,terms)
            if key=='memory':
                matches.sort(key=lambda m:not hits(m.group(),('HBM',)))
            for match in matches:
                if hits(match.group(), terms):
                    # 저장한 위치가 항상 실제 입력 본문과 일치하도록 한다.
                    start, end = match.start(), min(match.end(), match.start()+500)
                    excerpts.append(dict(source_id=d.source_id, start=start, end=end,
                                         text=d.content[start:end]))
                    break
        related = [d.source_id for d in docs if d.coverage != 'title' and any(
            hits(sentence, terms) and hits(sentence, drivers)
            for sentence in re.split(r'[\n.!?。]', d.content))]
        areas.append(dict(key=key, label=label, question=question, query=query,
                          anchor_source_ids=[d.source_id for d in anchors], excerpts=excerpts,
                          related_source_ids=related,
                          status='reference_found' if related else 'needs_research'))
    return dict(method='official_body_lexical_candidates', areas=areas,
                limitation='공식 본문의 사업 어휘 후보이며 독립 사업부·매출 기여·질문 답변의 확인을 뜻하지 않음. '
                           '경쟁사 언급이나 과거 사업일 수 있어 모델은 문맥과 기준일을 확인해야 함.',
                missing=[] if areas else ['공식 본문에서 사업 구조 후보를 확보하지 못함'])
