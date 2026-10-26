from .dart import DartClient
from .news import NaverNews
from .settings import required, DataLimits
from .http_client import HttpClient
from .earnings import OfficialEarnings

class LiveProvider:
    def __init__(self, transport=None, upstream=()):
        # live에서 새 리포트 생성은 새 조회다. 기업코드의 명시적 일일 캐시만 유지한다.
        self.transport = transport or HttpClient(limits=DataLimits.from_env().model_copy(update={'cache_ttl': 0}))
        self.earnings = OfficialEarnings(self.transport)
        self.dart = DartClient(required('FINANCE_DART_API_KEY'), self.transport)
        self.news = None
        import os
        if os.environ.get('FINANCE_NAVER_CLIENT_ID') and os.environ.get('FINANCE_NAVER_CLIENT_SECRET'):
            self.news = NaverNews(required('FINANCE_NAVER_CLIENT_ID'), required('FINANCE_NAVER_CLIENT_SECRET'), self.transport)
        self.team_finance_url = os.environ.get('FINANCE_TEAM_AGENT_URL')
        self.team_financial_cache = {}
        from .supplied_data import to_evidence
        self.supplied = to_evidence(upstream)
        self.supplied_period_cache={}
        for result in upstream:
            if result.note:
                self.dart.warnings.append('선행 '+result.service+' 자료: '+result.note)
            if result.status not in ('ok','partial'):
                self.dart.warnings.append('선행 '+result.service+' 상태 '+result.status+': 누락 자료만 조회하여 보완')
        self.company = None
        self.analysis = False
        self.business_queries = []
        self.business_news_audit = []

    def prepare_analysis(self):
        """AI 분석은 정기보고서의 사업/위험 구절까지 확보한다. 명시 상한은 존중한다."""
        import os
        self.analysis = True
        updates = {}
        for key, default in (('bodies', 3), ('body_chars', 6000)):
            if 'FINANCE_DATA_' + key.upper() not in os.environ:
                updates[key] = default
        self.dart.limits = self.dart.limits.model_copy(update=updates)

    @property
    def warnings(self):
        return list(dict.fromkeys(self.dart.warnings + self.earnings.warnings + (self.news.warnings if self.news else ['네이버 뉴스 인증 설정 없음: 뉴스 자료 부족'])))

    def identify(self, query):
        self.company = self.dart.identify(query)
        return self.company

    def collect_indicators(self, request, code):
        if not self.company or self.company['code'] != code:
            raise ValueError('기업 식별을 먼저 실행하세요')
        return self.dart.indicators(self.company, request)

    def fetch(self, kind, request, code, target='latest'):
        if not self.company or self.company['code'] != code:
            raise ValueError('기업 식별을 먼저 실행하세요')
        if kind == 'news':
            from .research import search_plan
            plan = search_plan(request, self.company)
            query = plan['topics'][0] if len(plan['topics']) == 1 else (
                '실적' if not self.analysis and not plan['topics'] and 'financials' in plan['focus'] else None)
            if not self.news:
                return []
            documents = self.news.fetch(self.company, request, query=query)
            if self.analysis:
                from .research import business_candidates
                readable, _ = business_candidates(documents)
                enriched = {d.source_id:d for d in self.news.enrich(readable, request)}
                return [enriched.get(d.source_id,d) for d in documents]
            return documents
        if kind == 'disclosure':
            documents = [d for d in self.supplied if d.market][:5]
            try:
                documents += self.earnings.fetch(self.company, request)
            except (OSError, ValueError):
                self.earnings.warnings.append('공식 뉴스룸 연결 실패: 최신 실적 발표 조회 불완전')
            try:
                documents += self.dart.disclosures(self.company, request)
            except (OSError, ValueError):
                if not documents:
                    raise
                self.dart.warnings.append('DART 공시 조회 실패: 확보한 공식 기업 발표만 제공')
            return documents
        if kind == 'financial':
            cache_key = (code, request.as_of)
            if cache_key not in self.team_financial_cache:
                from .annual_history import collect
                self.team_financial_cache[cache_key] = collect(self.dart, self.company, request, supplied=self.supplied)
            supplied_financials=[d for d in self.supplied if d.financial]
            if supplied_financials:
                # History contains supplied values first and only missing cells filled.
                combined={}
                for d in [*self.team_financial_cache[cache_key],*supplied_financials]:
                    f=d.financial
                    combined[(f.year,f.quarter,f.basis,f.period,f.metric)]=d
                docs=list(combined.values())
                latest=max((d.financial.year,d.financial.quarter) for d in docs)
                year=latest[0]-(target=='previous_year')
                selected=[d for d in docs if (d.financial.year,d.financial.quarter)==(year,latest[1])]
                # Annual gaps were filled in collect(). For supplied interim periods,
                # fill only missing metrics at the exact same basis and period.
                if latest[1]!=4:
                    from .dart import financial_rows
                    from .harness import LimitExceeded
                    from .http_client import ProviderError
                    bases={(d.financial.basis,d.financial.period) for d in supplied_financials
                           if (d.financial.year,d.financial.quarter)==latest}
                    for basis, period in bases:
                        existing={d.financial.metric for d in selected if d.financial.basis==basis and d.financial.period==period}
                        missing={'매출액','영업이익','당기순이익'}-existing
                        if not missing: continue
                        if period!='분기':
                            self.dart.warnings.append('선행 누적 실적은 분기 계정과 혼합하지 않음: 누락 누적 값 미확보')
                            continue
                        period_key=(code,request.as_of,year,latest[1],basis)
                        if period_key not in self.supplied_period_cache:
                            try:
                                raw=self.dart.json('fnlttSinglAcntAll.json',corp_code=self.company['corp_code'],
                                    bsns_year=year,reprt_code={1:'11013',2:'11012',3:'11014'}[latest[1]],
                                    fs_div='CFS' if basis=='연결' else 'OFS').get('list',[])
                                # Financial comparison uses quarterly IS values, not cumulative totals.
                                raw=[row for row in raw if row.get('fs_div','CFS' if basis=='연결' else 'OFS')==('CFS' if basis=='연결' else 'OFS')
                                     and str(row.get('bsns_year',year))==str(year)
                                     and row.get('reprt_code',{1:'11013',2:'11012',3:'11014'}[latest[1]])=={1:'11013',2:'11012',3:'11014'}[latest[1]]]
                                self.supplied_period_cache[period_key]=financial_rows(raw,request,code,year,latest[1],basis)
                            except (ProviderError,LimitExceeded,ValueError):
                                self.supplied_period_cache[period_key]=[]
                                self.dart.warnings.append('선행 분기 실적의 누락 계정 조회 불완전')
                        selected += [d for d in self.supplied_period_cache[period_key]
                                     if d.financial.year==year and d.financial.metric in missing
                                     and d.financial.period=='분기']
                return selected
            documents = self.dart.financials(self.company, request, target)
            return documents
        raise ValueError('알 수 없는 자료 종류')

    def search_news(self, request, code, query):
        """주제 보완 검색만 지원. 기존 기간/페이지/HTTP 상한과 같은 인증 사용."""
        if not self.company or self.company['code'] != code:
            raise ValueError('기업 식별을 먼저 실행하세요')
        return self.news.fetch(self.company, request, query=query) if self.news else []

    def research_news(self, request, code, documents):
        """공식 본문 확인 → 사업 후보별 조회 → 중복 제거와 균형 선택."""
        from .research import search_plan
        if not self.company or self.company['code']!=code:
            raise ValueError('기업 식별을 먼저 실행하세요')
        if not self.news:
            return []
        from .business_research import build_dossier
        from .business_news import search_queries, diverse_news, matches_area, rank_area_news
        from .http_client import ProviderError
        dossier = build_dossier(documents, request, code)
        limits = getattr(self.news,'limits',DataLimits.from_env())
        topics = search_plan(request,self.company)['topics']
        plans=search_queries(dossier)
        banks=[]
        existing = {d.source_id for d in documents}
        for index,plan in enumerate(plans):
            query=plan['query'] + (' '+topics[0] if len(topics)==1 else '')
            record={**plan,'query':query,'source_ids':[],'status':'not_searched'}
            self.business_news_audit.append(record)
            remaining=getattr(self.transport,'limits',limits).http_calls-getattr(self.transport,'calls',0)
            if index>=limits.business_searches or remaining<=2:
                record['reason']='search_or_http_budget'
                continue
            if query in self.business_queries:
                record['reason']='already_searched'
                continue
            self.business_queries.append(query)
            try:
                # 각 검색은 한 페이지만 조회하고 전체 뉴스 개수는 기존 상한 안에서 분배한다.
                if hasattr(self.news,'limits'):
                    self.news.limits=limits.model_copy(update={'pages':1})
                found=self.news.fetch(self.company,request,query=query)
                direct=[d for d in found if d.source_id not in existing and matches_area(d,plan['area'])
                        and self.company['name'].replace(' ','').casefold() in d.title.replace(' ','').casefold()]
                direct=rank_area_news(direct,plan['area'])
                record.update(status='found' if direct else 'no_matching_news',source_ids=[d.source_id for d in direct])
                banks.append(direct)
            except (ProviderError,ValueError) as error:
                record.update(status='failed',reason=type(error).__name__)
                banks.append([])
            finally:
                if hasattr(self.news,'limits'): self.news.limits=limits
        selected=diverse_news(banks,limits.news)
        chosen={d.source_id for d in selected}
        for record in self.business_news_audit:
            record['selected_source_ids']=[sid for sid in record['source_ids'] if sid in chosen]
        self.news.warnings.append(f'공식 본문 사업별 뉴스 검색 {len(self.business_queries)}회; 중복·편중 조정 후 {len(selected)}건 선택')
        return self.news.enrich(selected,request)

    def financial_history_sources(self, code, as_of):
        return self.team_financial_cache.get((code, as_of), [])

    def supplied_report_sources(self):
        return self.supplied
