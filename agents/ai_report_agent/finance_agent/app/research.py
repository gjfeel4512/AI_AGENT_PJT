"""무료 요청별 검색 계획, 보수적인 사건 묶음, 원문 구절 위치 연결.

관련성은 제한된 주제 어휘로 점검한다. 의미 추론/독립 출처 확인을 가장하지 않는다.
"""
import hashlib
import re
from datetime import timedelta
from .schemas import KST, EventGroup, EvidenceSpan, ClaimSupport
from .numeric_context import numbers

TOPICS = {
    '계약': ('계약', '수주', '공급계약', '공급 계약'),
    '원가': ('원가', '원재료', '원자재', '비용'),
    '소송': ('소송', '분쟁', '판결'),
    '투자': ('설비 투자', '설비투자', '시설 투자', '시설투자', '증설'),
    '제품': ('신제품', '제품 출시', '출시'),
    '배당': ('배당', '자사주'),
}
FOCUS_QUERY = {
    'financials': '잠정실적 실적 발표 매출액 영업이익', 'issues': '뉴스 공시 사건',
    'positives': '계약 수주 성장', 'risks': '원가 비용 소송 위험',
}


def topic_hits(text):
    compact = re.sub(r'\s+', '', text).casefold()
    return [topic for topic, words in TOPICS.items()
            if any(re.sub(r'\s+', '', word).casefold() in compact for word in words)]


def search_plan(request, company, focus=()):
    prompt = getattr(request, 'prompt', '')
    # 회사명 자체에 주제 단어가 들어가는 경우를 제외한다.
    prompt = prompt.replace(company['name'], '').replace(company['code'], '')
    excluded_topics = []
    for topic, words in TOPICS.items():
        if any(re.search(re.escape(word)+r'\s*(?:은|는|을|를)?\s*(?:빼|제외|말고|없이|생략)', prompt) for word in words):
            excluded_topics.append(topic)
    topics = [topic for topic in topic_hits(prompt) if topic not in excluded_topics]
    focus = getattr(request, 'focus', None) or focus or list(FOCUS_QUERY)
    query = ' '.join(dict.fromkeys(' '.join([
        *(word for topic in topics for word in TOPICS[topic]),
        *(FOCUS_QUERY[x] for x in focus),
    ]).split()))
    return {'query':query, 'topics':topics, 'excluded_topics':excluded_topics, 'focus':list(focus)}


def eligible(document, request, code):
    day = document.published_at.astimezone(KST).date()
    if document.company_code != code or day > request.as_of:
        return False
    if document.kind == 'financial' or document.provider == 'opendart_indicators':
        return True
    days = request.news_days if document.kind == 'news' else request.disclosure_days
    return day >= request.as_of-timedelta(days=days-1)


def candidates(documents, request, code, topics, excluded_topics=()):
    selected, excluded = [], []
    for d in documents:
        reason = None
        if not eligible(d, request, code):
            reason = 'company_or_date_out_of_scope'
        elif d.provider == 'opendart_indicators':
            pass
        elif d.kind != 'financial' and set(topic_hits(d.title+' '+d.content)) & set(excluded_topics):
            reason = 'explicitly_excluded_topic'
        elif d.kind != 'financial' and topics and not set(topic_hits(d.title+' '+d.content)) & set(topics):
            reason = 'requested_topic_not_found'
        if reason:
            excluded.append({'source_id':d.source_id, 'reason':reason})
        else:
            selected.append(d)
    return selected, excluded


def select_evidence(documents, ranked, max_chars):
    """계산에 필요한 재무 행을 먼저 확보하고 전체 JSON 길이 상한을 지킨다."""
    # 검색 백엔드 밖의 자료를 섞지 않고 원래 메타데이터를 사용한다.
    by_id = {d.source_id:d for d in documents}
    ordered = [d for d in documents if d.provider == 'opendart_indicators']
    ordered += sorted((d for d in documents if d.earnings_status),
                     key=lambda d: d.published_at, reverse=True)[:2]
    ordered += [d for d in documents if d.kind == 'financial']
    # 실적 외 사업 구조와 위험관리도 모델 입력에 들어가도록 정기보고서 본문을 보존한다.
    ordered += sorted((d for d in documents if d.kind == 'disclosure' and d.coverage == 'body'
                       and re.search(r'사업보고서|반기보고서|분기보고서', d.title)),
                      key=lambda d:d.published_at, reverse=True)[:1]
    rest = [by_id[d.source_id] for d in ranked if d.source_id in by_id and by_id[d.source_id].kind != 'financial']
    # 동일 사건의 시장 기사 여러 개가 사업 기사 공간을 선점하지 않게 한다.
    news = [d for d in rest if d.kind == 'news']
    news.sort(key=lambda d: (bool(re.search(r'코스피|주가|급락|급등|증시|ETF|시가총액|장중', d.title)),
                             d.coverage != 'body'))
    ordered += news[:3]
    ordered += rest
    selected, used, seen = [], 0, set()
    for d in ordered:
        if d.source_id in seen:
            continue
        seen.add(d.source_id)
        size = len(d.model_dump_json())
        if used+size <= max_chars:
            selected.append(d)
            used += size
    return selected


def business_candidates(documents):
    """기업 사업 분석에서 시황/다른 회사 실적 기사를 제외한다. 의미 검증이 아님."""
    selected, excluded = [], []
    for d in documents:
        market = d.kind == 'news' and re.search(r'코스피|급락|급등|하락 마감|주가|증시|ETF|장중|상승 마감|외국인|순매도|순매수|매도세|매수세', d.title)
        business = re.search(r'HBM|공장|증설|신제품|계약|수주|생산|용수|연구소|자회사|IPO|합병|인수', d.title)
        if market and not business:
            excluded.append({'source_id':d.source_id,'reason':'market_news_without_company_business_event'})
        else:
            selected.append(d)
    return selected, excluded


def uncovered(topics, evidence):
    # 제목은 검색 후보를 찾는 데만 사용한다. 확보한 본문/요약에도
    # 주제가 있어야 분석 근거를 확보한 것으로 판단한다.
    found = {topic for d in evidence if not d.financial and d.coverage != 'title'
             for topic in topic_hits(d.content)}
    return [topic for topic in topics if topic not in found]


def _grams(text):
    text = re.sub(r'\s+|[^\w가-힣]', '', text).casefold()
    return {text[i:i+2] for i in range(len(text)-1)}


def group_events(evidence):
    """같은 제공자 사건 ID 또는 날짜/제목이 강하게 겹치는 자료의 잠정 묶음."""
    groups = []
    for d in sorted((d for d in evidence if not d.financial), key=lambda d:(d.published_at,d.source_id)):
        matched = None
        basis = None
        for group in groups:
            # 대표 자료와만 비교해 연쇄 유사성으로 다른 사건이 합쳐지는 것을 줄인다.
            other = group['documents'][0]
            if d.company_code != other.company_code:
                continue
            day1, day2 = d.event_date or d.published_at.astimezone(KST).date(), other.event_date or other.published_at.astimezone(KST).date()
            # 공시 제목으로 만든 ID는 다음 분기에도 반복된다. 날짜가 먼 발표를 합치지 않는다.
            if d.event_id and d.event_id == other.event_id and abs((day1-day2).days) <= 1:
                matched, basis = group, 'provider_event_id'
                break
            left, right = _grams(d.title), _grams(other.title)
            overlap = len(left & right)/len(left | right) if left | right else 0
            if abs((day1-day2).days)<=1 and overlap>=0.72 and set(topic_hits(d.title)) & set(topic_hits(other.title)):
                matched, basis = group, 'similar_title_and_date'
                break
        if matched is None:
            groups.append({'documents':[d], 'basis':'single_source'})
        else:
            matched['documents'].append(d)
            if basis == 'similar_title_and_date' or matched['basis'] == 'single_source':
                matched['basis'] = basis
    result = []
    for group in groups:
        docs = group['documents']
        representative = min(docs,key=lambda d:({'body':0,'summary':1,'title':2}[d.coverage],d.source_id))
        ids = sorted(d.source_id for d in docs)
        digest = hashlib.sha256('|'.join(ids).encode()).hexdigest()[:16]
        result.append(EventGroup(event_id='EVENT-'+digest, title=representative.title,
                                 source_ids=ids, grouping_basis=group['basis']))
    return result


def _tokens(text):
    # 한글은 조사 차이를 완화하는 2글자 특징, 영어/숫자는 단어 일치를 쓴다.
    result = set()
    for word in re.findall(r'[가-힣]+|[a-zA-Z]+|\d+(?:\.\d+)?',text.casefold()):
        if re.search('[가-힣]', word):
            result |= {word[i:i+2] for i in range(len(word)-1)}
        else:
            result.add(word)
    return result - {'이다','니다','한다','했다','으로','에서','대한','확인','필요','요인','출처','자료','미확','확보','검색','요약'}


def locate_excerpt(claim, source):
    if claim.reasoning and claim.reasoning.evidence_quote:
        quote = claim.reasoning.evidence_quote
        start = source.content.find(quote)
        if start >= 0:
            return EvidenceSpan(source_id=source.source_id,field='content',start=start,end=start+len(quote),
                                text=quote,coverage=source.coverage)
    terms = _tokens(claim.text)
    options = []
    for field in ('content','title'):
        text = getattr(source,field)
        # 원문 위치를 유지하며 문장/행 경계로 나누고 긴 구절은 최대 280자로 제한한다.
        for match in re.finditer(r'[^\n。!?]+[。!?]?|[^\n]+',text):
            start, end = match.span()
            while start<end and text[start].isspace(): start += 1
            while end>start and text[end-1].isspace(): end -= 1
            for offset in range(start,end,240):
                stop=min(end,offset+280)
                chunk=text[offset:stop]
                hits=terms & _tokens(chunk)
                if hits:
                    options.append((len(hits), field=='content', -offset, field, offset, stop, chunk))
    if not options:
        return None
    _,_,_,field,start,end,text=max(options)
    return EvidenceSpan(source_id=source.source_id,field=field,start=start,end=end,text=text,coverage=source.coverage)


def link_claims(draft, evidence, comparisons):
    by_id={d.source_id:d for d in evidence}
    links=[]
    for section in ('summary','issues','positives','risks'):
        for index,claim in enumerate(getattr(draft,section)):
            excerpts=[span for sid in claim.source_ids if sid in by_id
                      if (span:=locate_excerpt(claim,by_id[sid])) is not None]
            calculation=[]
            for c in comparisons:
                values={c.current,c.previous,c.yoy_percent}-{None}
                if c.metric in claim.text and values & numbers(claim.text) and set(c.source_ids)<=set(claim.source_ids):
                    calculation=c.source_ids
                    break
            links.append(ClaimSupport(section=section,index=index,status='located' if excerpts else 'not_located',
                                      excerpts=excerpts,calculation_source_ids=calculation))
    return links
