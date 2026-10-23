"""추가 LLM 없이 제한된 요청 표현을 검증하고 초점을 확정한다."""
import re
from typing import Literal
from pydantic import Field, model_validator
from .supervisor_input import UpstreamResult, SupervisorReportInput
from .schemas import Request

Focus = Literal['financials', 'issues', 'positives', 'risks']
FOCUS_NAMES = {'financials': '실적', 'issues': '주요 이슈', 'positives': '긍정 요인', 'risks': '위험 요인'}
ALIASES = {'005930': ('삼성전자',), '000660': ('SK하이닉스', '하이닉스'),
           '005380': ('현대자동차', '현대차'), '900001': ('데모전자',), '900002': ('빈자료기업',)}
FOCUS_WORDS = {'financials': ('실적', '매출', '영업이익', '재무'),
               'issues': ('뉴스', '이슈', '공시'),
               'positives': ('긍정', '성장 요인'), 'risks': ('위험', '리스크')}


class ServiceRequest(Request):
    mode: Literal['mock', 'public', 'live'] = 'mock'
    prompt: str = Field(default='', max_length=1000)
    focus: list[Focus] = Field(default_factory=list, max_length=4)
    writer: Literal['template', 'bedrock'] = 'template'
    upstream: list[UpstreamResult] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def validate_upstream(self):
        if self.upstream:
            SupervisorReportInput(request_id='service-validation',task_id='service-report',
                company=self.company,as_of=self.as_of,prompt=self.prompt or '리포트',upstream=self.upstream)
        return self



def resolve_focus(prompt, checked):
    """연결된 항목의 제외/단독 범위를 읽고 모순은 추측하지 않는다."""
    lookup = {word:focus for focus, words in FOCUS_WORDS.items() for word in words}
    matches = list(re.finditer('|'.join(map(re.escape, sorted(lookup, key=len, reverse=True))), prompt))
    groups = []
    for match in matches:
        if groups and re.fullmatch(r'(?:요인|항목|관련|분석|과|와|및|그리고|하고|은|는|을|를|[·,/\s])*',
                                   prompt[groups[-1][-1].end():match.start()]):
            groups[-1].append(match)
        else:
            groups.append([match])
    included, excluded, only = set(), set(), set()
    for group in groups:
        topics = {lookup[m[0]] for m in group}
        tail = prompt[group[-1].end():]
        suffix = r'\s*(?:(?:요인|항목|분석)\s*)?(?:(?:은|는|을|를|도)\s*)?(?:(?:모두|전부)\s*)?'
        if re.match(suffix+r'(?:빼|제외|말고|없이|생략|넣지|포함하지|다루지)', tail):
            excluded |= topics
        else:
            included |= topics
            if re.match(suffix+r'만', tail):
                only |= topics
    if excluded & (included | only):
        raise ValueError('같은 분석 항목을 포함하면서 제외하는 모순 요청입니다. 요청 문장을 일치시켜 주세요.')
    if excluded & set(checked):
        raise ValueError('선택한 분석 항목과 문장의 제외 요청이 충돌합니다. 체크 항목을 해제해 주세요.')
    if only and (set(checked) | included) - only:
        raise ValueError('단독 분석 요청과 다른 분석 항목이 충돌합니다. 요청 문장과 체크 항목을 일치시켜 주세요.')
    selected = list(dict.fromkeys([*checked, *(x for x in FOCUS_WORDS if x in included)]))
    if not selected and excluded:
        selected = [x for x in FOCUS_WORDS if x not in excluded]
    if excluded and not selected:
        raise ValueError('모든 분석 항목을 제외했습니다. 분석할 항목을 하나 이상 지정해 주세요.')
    return selected


def plan(request: ServiceRequest):
    original_prompt = request.prompt.strip()
    prompt = original_prompt
    # Normalize known company names only; preserve the original question and scope.
    for alias in sorted({name for names in ALIASES.values() for name in names},key=len,reverse=True):
        pattern = r'\s*'.join(map(re.escape,alias))
        prompt = re.sub(pattern,lambda match:alias,prompt,flags=re.IGNORECASE)
    company = re.sub(r'\s+','',request.company.strip())
    canonical = next((code for code, aliases in ALIASES.items()
                      if company == code or company.casefold() in [x.casefold() for x in aliases]), company)
    mentioned = {code for code, aliases in ALIASES.items()
                 if code in prompt or any(alias.casefold() in prompt.casefold() for alias in aliases)}
    mentioned |= set(re.findall(r'(?<!\d)\d{6}(?!\d)', prompt))
    if re.search(r'어제|그제|오늘|내일|지난\s*(주|달|해|분기)|이번\s*(주|달|해|분기)|작년|올해|전년\s*기준', prompt):
        raise ValueError('상대 날짜는 해석하지 않습니다. 기준일 입력란에 날짜를 지정하고 문장에는 YYYY-MM-DD를 사용해 주세요.')
    if mentioned and mentioned != {canonical}:
        raise ValueError('한 기업만 분석할 수 있습니다. 요청 문장과 선택 기업을 일치시켜 주세요.')
    names = {company.casefold(), canonical, *(x.casefold() for x in ALIASES.get(canonical, ()))}
    for name in re.findall(r'[가-힣A-Za-z0-9]+?(?:전자|자동차|하이닉스|기업|주식회사)', prompt):
        if name.casefold() not in names:
            raise ValueError('요청에 다른 기업 또는 확인할 수 없는 기업 이름이 있습니다. 선택 기업과 일치시켜 주세요.')
    # 회사가 들어가는 문장의 앞부분은 선택 기업과 일치해야 한다.
    # 임의의 다른 회사 이름을 무시하고 선택 기업의 보고서를 만들지 않는다.
    residual = prompt
    for name in sorted({company, canonical, *ALIASES.get(canonical, ())}, key=len, reverse=True):
        residual = re.sub(re.escape(name), '', residual, flags=re.IGNORECASE)
    # 검색에서 지원하는 사건 주제는 기업 이름으로 오해하지 않는다.
    from .research import TOPICS
    for word in sorted({word for words in TOPICS.values() for word in words}, key=len, reverse=True):
        residual = residual.replace(word, '')
    prefix = re.split(r'실적|매출|영업이익|재무|뉴스|이슈|공시|긍정|위험|리스크|성장|보고서|리포트|분석|정리|요약', residual, maxsplit=1)[0]
    prefix = re.sub(r'\d{4}-\d{2}-\d{2}|잠정|확정|최신|발표|최근|기준으로|기준|중심으로|대해서|대해|관련|주제로|현재|이번|요인|항목|먼저|그리고|만|은|는|의|을|를|과|와|도|에|[, .·]', '', prefix)
    if prefix:
        raise ValueError('요청의 기업 이름이나 표현을 확인할 수 없습니다. 선택 기업 이름과 분석 항목만 명확히 적어 주세요.')
    if any(term in prompt for term in ('목표주가', '주가 예측', '매수', '매도', '수익률 예측')):
        raise ValueError('실적·이슈·긍정·위험 분석만 지원합니다. 투자추천 요청은 제외해 주세요.')
    dates = re.findall(r'\d{4}-\d{2}-\d{2}', prompt)
    if dates and set(dates) != {str(request.as_of)}:
        raise ValueError('문장의 날짜와 선택 기준일을 일치시켜 주세요.')
    if re.search(r'\d+\s*(일|주|개월|년)\s*(동안|간|치)', prompt):
        raise ValueError('기간은 뉴스/공시 기간 입력란에서 지정해 주세요.')
    if re.search(r'\d+\s*(일|주|개월|년|분기)', prompt):
        raise ValueError('날짜는 YYYY-MM-DD로, 자료 기간은 뉴스/공시 기간 입력란에서 지정해 주세요.')
    selected = resolve_focus(prompt, request.focus)
    if prompt and not selected and not any(word in prompt for word in ('보고서', '리포트', '분석', '정리', '요약')):
        raise ValueError('지원 요청 예: 최근 실적과 위험 요인을 정리해줘. 기업과 기준일도 확인해 주세요.')
    if request.writer == 'bedrock' and request.mode == 'mock':
        raise ValueError('데모 데이터는 유료 AI 작성에 사용할 수 없습니다.')
    return request.model_copy(update={'company': canonical, 'prompt': original_prompt, 'focus': selected})


class FocusedModel:
    """요청 초점에 따라 섹션을 선택한다. 실적 표/출처는 graph가 계속 보존한다."""
    def __init__(self, model, focus):
        self.model, self.focus = model, focus

    def __getattr__(self, name):
        return getattr(self.model, name)

    def write(self, evidence, comparisons):
        draft = self.model.write(evidence, comparisons)
        if self.focus:
            for section in ('issues', 'positives', 'risks'):
                if section not in self.focus:
                    setattr(draft, section, [])
            draft.watch_items.insert(0, '요청한 항목: '+', '.join(FOCUS_NAMES[x] for x in self.focus)
                                     +'. 선택하지 않은 분석 항목은 생략하며 실적 비교표와 출처는 기본 제공됩니다.')
        return draft
