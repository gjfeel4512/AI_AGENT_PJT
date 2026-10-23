"""단일 Agent: 수집 → 검색/점검 → 선택적 추가 조회 → 작성 → 검증 → 저장."""
import time
from datetime import datetime, timezone
from uuid import uuid4
from pathlib import Path
from typing import TypedDict
from langgraph.graph import START, END, StateGraph
from .schemas import Request, Evidence, Report, Execution, AnalysisStatus, RetrievalReview
from .harness import Budget, Limits
from .providers import SampleProvider, DataProvider
from .retrieval import LocalSearch, SearchProvider, deduplicate
from .financials import compare
from .models import MockModel, ReportModel
from .output import save
from .research import search_plan, candidates, select_evidence, uncovered, TOPICS, group_events, link_claims, topic_hits

class AgentState(TypedDict, total=False):
    request: Request
    company: dict
    documents: list[Evidence]
    evidence: list[Evidence]
    pending: list[tuple[str, str]]
    attempted: list[tuple[str, str]]
    missing: list[str]
    trace: list[str]
    report: Report
    paths: list[str]
    review_path: str
    search_plan: dict
    queries: list[str]
    rounds: int
    candidates: list[Evidence]
    excluded: list[dict]
    fetch_errors: list[str]
    additional_news_queries: list[str]
    retrieval: RetrievalReview
    business_research: dict
    indicators: list

def build_graph(budget: Budget, output: Path, provider: DataProvider,
                search: SearchProvider, model: ReportModel, mode='mock'):
    def fetch(s, kind, target='latest'):
        req, code = s['request'], s['company']['code']
        docs = budget.tool(kind, (code, req.model_dump_json(), target),
                           lambda: provider.fetch(kind, req, code, target))
        budget.collect(docs)
        return docs

    def collect(s):
        if getattr(model, 'paid', False) and callable(getattr(provider, 'prepare_analysis', None)):
            provider.prepare_analysis()
        company = budget.tool('identify', s['request'].company,
                              lambda: provider.identify(s['request'].company))
        context = {**s, 'company': company}
        docs, errors = [], []
        for kind in ('disclosure', 'financial'):
            try:
                docs += fetch(context, kind)
            except (OSError, ValueError) as e:
                errors.append(f'{kind} 조회 실패: {type(e).__name__}')
        indicators = []
        if callable(getattr(provider, 'collect_indicators', None)):
            try:
                indicators, indicator_sources = budget.tool('financial_indicators',
                    (company['code'], s['request'].model_dump_json()),
                    lambda: provider.collect_indicators(s['request'], company['code']))
                budget.collect(indicator_sources)
                docs += indicator_sources
            except (OSError, ValueError) as error:
                from .indicators import unavailable_metrics
                indicators = unavailable_metrics('fetch_failed', '지표 조회 실패; 미공개 여부 판단 불가')
                errors.append(f'재무 지표 조회 실패: {type(error).__name__}')
        if getattr(model, 'paid', False) and callable(getattr(provider, 'research_news', None)):
            try:
                extra = budget.tool('business_news', (company['code'], s['request'].model_dump_json()),
                                    lambda:provider.research_news(s['request'], company['code'], docs))
                budget.collect(extra)
                docs += extra
            except (OSError, ValueError) as e:
                errors.append(f'사업 뉴스 보완 조회 실패: {type(e).__name__}')
        if not any(d.kind=='news' for d in docs):
            try:
                docs += fetch(context,'news')
            except (OSError, ValueError) as e:
                errors.append(f'news 조회 실패: {type(e).__name__}')
        return {'company': company, 'documents': deduplicate(docs, collapse_events=False), 'indicators':indicators,
                'attempted': [], 'missing': errors, 'fetch_errors':errors,
                'additional_news_queries':[], 'queries':[], 'rounds':0, 'trace': ['collect']}

    def plan_search(s):
        from .business_research import build_dossier
        dossier = build_dossier(s['documents'], s['request'], s['company']['code'])
        plan = search_plan(s['request'],s['company'],getattr(model,'focus',()))
        if getattr(model, 'requires_reasoning', False) and not plan['topics']:
            plan['query'] += ' ' + ' '.join(a['label'] for a in dossier['areas'])
        return {'search_plan':plan, 'business_research':dossier,
                'trace':s['trace']+['plan_search']}

    def retrieve(s):
        plan = s['search_plan']
        docs, excluded = candidates(s['documents'], s['request'], s['company']['code'], plan['topics'],plan['excluded_topics'])
        if getattr(model, 'requires_reasoning', False):
            from .research import business_candidates
            docs, business_excluded = business_candidates(docs)
            excluded += business_excluded
        if not plan['topics'] and plan['focus']==['financials']:
            excluded += [{'source_id':d.source_id,'reason':'nonfinancial_section_not_requested'} for d in docs if not d.financial and not d.earnings_status and d.provider != 'opendart_indicators']
            docs = [d for d in docs if d.financial or d.earnings_status or d.provider == 'opendart_indicators']
        missing_topics = uncovered(plan['topics'], s.get('evidence',[]))
        query = plan['query'] if not s['rounds'] else ' '.join(
            word for topic in missing_topics for word in TOPICS[topic]) or plan['query']
        ranked = budget.tool('search', (query, tuple(d.model_dump_json() for d in docs)),
            lambda: search.search(docs, query, s['request'], s['company']['code'], budget.limits.evidence_chars))
        evidence = select_evidence(docs, ranked, budget.limits.evidence_chars)
        selected_ids = {d.source_id for d in evidence}
        excluded += [{'source_id':d.source_id,'reason':'not_selected_within_search_or_size_limit'}
                     for d in docs if d.source_id not in selected_ids]
        return {'evidence':evidence, 'candidates':docs, 'excluded':excluded,
                'queries':s['queries']+[query], 'rounds':s['rounds']+1,
                'trace':s['trace']+['retrieve:'+str(s['rounds']+1)]}

    def check(s):
        evidence = s['evidence']
        rows = compare(evidence)
        pending, missing = [], list(s['fetch_errors'])
        if not rows:
            missing.append('최신 공개 실적 자료 부족')
        available_pairs={(c.metric,c.year,c.quarter,c.basis,c.period,c.unit)
                         for c in compare(s['candidates']) if c.previous is not None}
        if any(c.previous is None and (c.metric,c.year,c.quarter,c.basis,c.period,c.unit) not in available_pairs for c in rows):
            pending.append(('financial', 'previous_year'))
        for kind in ('news', 'disclosure'):
            if not any(d.kind == kind for d in evidence):
                missing.append(f'{kind}: 지정 기간 자료 부족')
        unanswered = uncovered(s['search_plan']['topics'], evidence)
        # 이미 수집한 관련 자료가 길이/검색 상한으로 빠진 경우 외부 재조회를 하지 않는다.
        absent_from_candidates = uncovered(unanswered, s['candidates'])
        if absent_from_candidates and callable(getattr(provider,'search_news',None)):
            query = next((TOPICS[topic][0] for topic in absent_from_candidates
                          if ('topic_news',TOPICS[topic][0]) not in s['attempted']),None)
            if query:
                pending.append(('topic_news',query))
        # 사업별 질문 보완은 전체 실행 중 한 번만, 기존 검색/도구 예산 안에서 수행한다.
        if (getattr(model, 'requires_reasoning', False) and not s['search_plan']['topics']
                and not any(kind == 'business_news_question' for kind, _ in s['attempted'])
                and callable(getattr(provider, 'search_news', None))):
            from .business_research import build_dossier
            dossier = build_dossier(s['documents'], s['request'], s['company']['code'])
            gap = next((a for a in dossier['areas'] if a['status'] == 'needs_research'
                        and a['query'] not in getattr(provider, 'business_queries', [])), None)
            if gap:
                pending.append(('business_news_question', gap['query']))
        # 같은 도구/주제 요청은 한 번만 시도하며 전체 검색 회차에도 상한을 둔다.
        pending = [p for p in pending if p not in s['attempted']]
        may_repeat = s['rounds'] < budget.limits.retrieval_rounds
        if not may_repeat:
            pending = []
        # 원격 검색 미지원 제공자도 부족 주제를 우선해 로컬 재검색을 최대 한 번 수행한다.
        local_rewrite = bool(unanswered) and s['rounds'] == 1 and may_repeat
        if rows and any(c.previous is None for c in rows) and not pending:
            missing.append('전년 동기 비교 자료 부족')
        if any(x['reason']=='not_selected_within_search_or_size_limit' for x in s['excluded']):
            missing.append('근거 길이 상한으로 일부 자료를 제외함')
        if unanswered:
            missing.append('판단 보류: 요청 주제 '+', '.join(unanswered)+'의 관련 자료를 지정 기간과 검색 상한 안에서 확보하지 못함')
        requested = s['search_plan']['focus']
        has_requested = (bool(rows or any(d.earnings_status and d.coverage != 'title' for d in evidence)) and 'financials' in requested) or (
            any(not d.financial for d in evidence) and bool(set(requested)-{'financials'}))
        status = 'abstained' if not has_requested or (s['search_plan']['topics'] and
                 len(unanswered)==len(s['search_plan']['topics'])) else 'partial' if unanswered or not rows or (
                 'financials' in requested and any(c.previous is None for c in rows)) else 'covered'
        review = RetrievalReview(query=s['search_plan']['query'],topics=s['search_plan']['topics'],
            excluded_topics=s['search_plan']['excluded_topics'],
            queries=s['queries'],rounds=s['rounds'],max_rounds=budget.limits.retrieval_rounds,
            status=status,unanswered_topics=unanswered,excluded=s['excluded'],
            additional_news_queries=s['additional_news_queries'])
        return {'pending': pending or ([('local_rewrite','missing_topics')] if local_rewrite else []),
                'retrieval':review, 'missing': list(dict.fromkeys(missing)),
                'trace': s['trace'] + ['check:' + str(pending)]}

    def additional(s):
        docs, errors = list(s['documents']), list(s['fetch_errors'])
        news_queries = list(s['additional_news_queries'])
        for kind, target in s['pending']:
            try:
                if kind == 'local_rewrite':
                    continue
                if kind in ('topic_news', 'business_news_question'):
                    news_queries.append(target)
                    found = budget.tool('news_search',(s['company']['code'],target,s['request'].model_dump_json()),
                        lambda:provider.search_news(s['request'],s['company']['code'],target))
                    budget.collect(found)
                    docs += found
                else:
                    docs += fetch(s, kind, target)
            except (OSError, ValueError) as e:
                errors.append(f'{kind}/{target} 추가 조회 실패: {type(e).__name__}')
        return {'documents': deduplicate(docs, collapse_events=False), 'attempted': s['attempted'] + s['pending'],
                'fetch_errors': errors, 'additional_news_queries':news_queries,
                'trace': s['trace'] + ['additional:' + str(s['pending'])]}

    def write(s):
        from .business_research import build_dossier
        dossier = build_dossier(s['evidence'], s['request'], s['company']['code'])
        selected_ids={d.source_id for d in s['evidence']}
        dossier['news_searches']=[{k:v for k,v in record.items() if k not in ('source_ids','anchor_source_ids','selected_source_ids')}
            | {'found_count':len(record['source_ids']),
               'selected_source_ids':[sid for sid in record.get('selected_source_ids',[]) if sid in selected_ids]}
            for record in getattr(provider,'business_news_audit',[])]
        comparisons = compare(s['evidence'])
        indicators = []
        for item in s.get('indicators', []):
            if item.status == 'confirmed' and not set(item.source_ids) <= selected_ids:
                item = item.model_copy(update={'value':None, 'status':'not_comparable', 'source_ids':[],
                    'yoy_percent':None, 'comparison_note':'', 'note':'검색·근거 길이 상한으로 필요한 지표 출처 일부 제외'})
            indicators.append(item)
        topic_abstention = bool(s['retrieval'].topics) and s['retrieval'].status == 'abstained'
        generation_abstention = s['retrieval'].status == 'abstained'
        if generation_abstention:
            from .models import Draft, financial_summary
            draft = Draft(summary=financial_summary(comparisons))
        else:
            if callable(getattr(model,'set_research_context',None)):
                model.set_research_context({**s['retrieval'].model_dump(mode='json'),
                                            'user_question': getattr(s['request'], 'prompt', ''),
                                            'verified_indicators':[i.model_dump(mode='json') for i in indicators],
                                            'business_research':dossier})
            draft = budget.model(lambda: model.write(s['evidence'], comparisons))
        # Pydantic은 모델 결과도 검사한다. JSON 변환용 모델 호출은 없다.
        from .models import Draft
        draft = Draft.model_validate(draft)
        analysis_decisions = []
        from .service_records import write_json
        req = s['request']
        review = {'schema_version':1, 'scope':'수치 표현 검사; 전체 사실성 판정 아님',
                  'created_at':datetime.now(timezone.utc).isoformat(),
                  'company_code':s['company']['code'], 'as_of':str(req.as_of),
                  'model_provider':type(model).__name__, 'requested_sections':getattr(model,'focus',None),
                  'evidence':[d.model_dump(mode='json') for d in s['evidence']],
                  'comparisons':[c.model_dump(mode='json') for c in comparisons],
                  'draft_before_numeric_filter':draft.model_dump(mode='json'), 'decisions':[],
                  'retrieval':s['retrieval'].model_dump(mode='json'),
                  'business_research':dossier,
                  'verified_indicators':[i.model_dump(mode='json') for i in indicators],
                  'quote_resolutions':getattr(model,'quote_resolutions',[]),
                  'model_skipped_for_missing_topic':topic_abstention,
                  'model_skipped_for_insufficient_evidence':generation_abstention,
                  'validation_status':'started', 'summary_fallback':False}
        review['analysis_structure_decisions'] = analysis_decisions
        output.mkdir(parents=True, exist_ok=True)
        review_path = output/f'{s["company"]["code"]}_{req.as_of}_claim_review_{uuid4().hex}.json'
        write_json(review_path, review)
        ids = {d.source_id for d in s['evidence']}
        unknown = sorted({sid for c in [*draft.summary, *draft.issues, *draft.positives, *draft.risks]
                          for sid in c.source_ids if sid not in ids})
        if unknown:
            review.update(validation_status='invalid_source', unknown_source_ids=unknown)
            write_json(review_path, review)
            raise ValueError('존재하지 않는 source_id')
        from .evaluation import remove_unsupported_numbers
        before_filter = {section: len(getattr(draft, section)) for section in ('issues', 'positives', 'risks')}
        if getattr(model, 'requires_reasoning', False):
            from .analysis_quality import review_analysis
            analysis_decisions = review_analysis(draft, s['evidence'],
                                                 require_quotes=getattr(model,'requires_reasoning_quote',False))
            review['analysis_structure_decisions'] = analysis_decisions
        draft, removed_numbers = remove_unsupported_numbers(draft, s['evidence'], comparisons, audit=review['decisions'])
        review.update(validation_status='numeric_filter_completed', rejected_count=removed_numbers,
                      accepted_count=len(review['decisions'])-removed_numbers,
                      draft_after_numeric_filter=draft.model_dump(mode='json'))
        write_json(review_path, review)
        topic_decisions=[]
        excluded_topics=set(s['retrieval'].excluded_topics)
        for section in ('summary','issues','positives','risks'):
            accepted=[]
            for index,claim in enumerate(getattr(draft,section)):
                missing_claim_topics = set(topic_hits(claim.text)) & set(s['retrieval'].unanswered_topics)
                excluded_claim_topics = set(topic_hits(claim.text)) & excluded_topics
                if missing_claim_topics or excluded_claim_topics:
                    topic_decisions.append({'section':section,'index':index,**claim.model_dump(),
                        'decision':'rejected','reason':'explicitly_excluded_topic' if excluded_claim_topics else 'requested_topic_evidence_missing',
                        'topics':sorted(missing_claim_topics|excluded_claim_topics)})
                else:
                    accepted.append(claim)
            setattr(draft,section,accepted)
        draft.watch_items=[item for item in draft.watch_items if not set(topic_hits(item)) & excluded_topics]
        if getattr(model,'requires_reasoning_quote',False):
            final_analysis_decisions = review_analysis(draft,s['evidence'],require_quotes=True)
            review['final_analysis_structure_decisions'] = final_analysis_decisions
            analysis_decisions += [d for d in final_analysis_decisions if d['decision']=='rejected']
        review.update(topic_filter_decisions=topic_decisions, draft_after_topic_filter=draft.model_dump(mode='json'))
        write_json(review_path,review)
        editorial = None
        if not generation_abstention and getattr(model, 'editorial_enabled', False):
            from .analysis_quality import review_analysis
            editorial = {'status':'not_reviewed', 'history':[], 'limitation':'모델 편집 평가이며 사실성의 완전한 인증은 아님'}
            # 초기 검토 후 수정 1회와 최종 검토 1회만 허용한다. 실패를 자동 재시도하지 않는다.
            if budget.llm_calls < budget.limits.llm_calls:
                assessment = budget.model(lambda:model.review(draft,s['evidence'],comparisons,stage='initial'))
                decision = assessment.decision(draft,getattr(model,'focus',()))
                editorial['history'].append(decision)
                editorial['status'] = decision['status']
                review['editorial'] = editorial
                write_json(review_path, review)
                if decision['status'] != 'approved' and budget.limits.llm_calls-budget.llm_calls >= 2:
                    decision['automatic_validation'] = {'analysis':review['analysis_structure_decisions'], 'numeric':review['decisions']}
                    review['editorial_revision_input'] = draft.model_dump(mode='json')
                    previous_draft = Draft.model_validate(draft.model_dump(mode='json'))
                    previous_assessment = assessment
                    draft = Draft.model_validate(budget.model(lambda:model.revise(draft,s['evidence'],comparisons,decision)))
                    review['editorial_revision_raw'] = draft.model_dump(mode='json')
                    for section in before_filter:
                        before_filter[section] = max(before_filter[section],len(getattr(draft,section)))
                    write_json(review_path, review)
                    if getattr(model,'focus',None):
                        for section in ('issues','positives','risks'):
                            if section not in model.focus:
                                setattr(draft,section,[])
                    # 보완 초안도 원래 검증과 동일한 출처·구조·수치·주제 검사를 거친다.
                    if any(not set(c.source_ids) <= ids for section in ('summary','issues','positives','risks') for c in getattr(draft,section)):
                        raise ValueError('보완 초안의 출처 오류')
                    revision_analysis = review_analysis(draft,s['evidence'],require_quotes=True)
                    revision_numeric = []
                    draft, revision_removed = remove_unsupported_numbers(draft,s['evidence'],comparisons,audit=revision_numeric)
                    revision_analysis += review_analysis(draft,s['evidence'],require_quotes=True)
                    for section in ('summary','issues','positives','risks'):
                        setattr(draft,section,[c for c in getattr(draft,section) if not set(topic_hits(c.text)) &
                            (excluded_topics|set(s['retrieval'].unanswered_topics))])
                    draft.watch_items = [w for w in draft.watch_items if not set(topic_hits(w)) & excluded_topics]
                    review.update(editorial_revision_analysis=revision_analysis,editorial_revision_numeric=revision_numeric)
                    assessment = budget.model(lambda:model.review(draft,s['evidence'],comparisons,stage='final'))
                    from .editorial import retain_unchanged_reviews
                    assessment = retain_unchanged_reviews(previous_draft,previous_assessment,draft,assessment)
                    decision = assessment.decision(draft,getattr(model,'focus',()))
                    editorial['history'].append(decision)
                    editorial['status'] = decision['status']
                # 편집 검토가 지지하지 않은 주장은 독자 결과에서 제외한다.
                from collections import Counter
                counts = Counter((c.section,c.index) for c in assessment.claims)
                supported = {(c.section,c.index) for c in assessment.claims
                             if c.verdict=='supported' and counts[(c.section,c.index)]==1}
                for section in ('summary','issues','positives','risks'):
                    setattr(draft,section,[c for i,c in enumerate(getattr(draft,section)) if (section,i) in supported])
            review.update(editorial=editorial,editorial_final_draft=draft.model_dump(mode='json'))
            review['editorial_response_repairs'] = getattr(model,'editorial_response_repairs',[])
            review['quote_resolutions'] = getattr(model,'quote_resolutions',[])
            write_json(review_path,review)
        summary_fallback = not draft.summary and bool(comparisons)
        if summary_fallback:
            from .models import financial_summary
            accepted_facts = [c for c in draft.positives if c.kind == 'fact']
            draft.summary = accepted_facts[:2] or financial_summary(comparisons)
            review.update(summary_fallback=True, summary_fallback_origin='accepted_model_facts' if accepted_facts else 'python_financials', fallback_summary=[c.model_dump(mode='json') for c in draft.summary])
            write_json(review_path, review)
        section_status = {}
        requested_sections = getattr(model, 'focus', None) or None
        for section in ('issues', 'positives', 'risks'):
            if requested_sections and section not in requested_sections:
                section_status[section] = 'not_requested'
            elif getattr(draft, section):
                section_status[section] = 'supported'
            elif generation_abstention:
                section_status[section] = 'insufficient_evidence'
            elif not getattr(model, 'interpretation_enabled', True):
                section_status[section] = 'not_run'
            elif before_filter[section]:
                section_status[section] = 'filtered_out'
            else:
                section_status[section] = 'insufficient_evidence'
        req = s['request']
        uncertainties = s['missing'] + [c.note for c in comparisons if c.yoy_percent is None]
        uncertainties += ['구조 및 source_id 검사는 사실성의 완전한 검증이 아님']
        if editorial and editorial['status'] != 'approved':
            uncertainties.append('편집 품질 검토 미통과 또는 검토 예산 부족: 완성된 분석으로 간주하지 않음')
        if analysis_decisions:
            rejected_analysis = sum(d['decision'] == 'rejected' for d in analysis_decisions)
            if rejected_analysis:
                uncertainties.append(f'근거·영향·반대 근거·확인 조건을 갖추지 못한 분석 {rejected_analysis}건 제외; 추가 LLM 호출 없음')
        if generation_abstention:
            uncertainties.append('요청한 분석의 근거를 확보하지 못해 모델 작성을 실행하지 않고 판단을 보류함; 실적 표는 별도 참고 자료')
        if topic_decisions:
            uncertainties.append(f'관련 자료가 부족한 요청 주제를 단정한 주장 {len(topic_decisions)}건 제외; 추가 LLM 호출 없음')
        if summary_fallback:
            uncertainties.append('초안의 핵심 요약이 없거나 검증에서 제외되어 '+('검증을 통과한 모델의 실적 사실 문장' if accepted_facts else '검증된 실적 비교값')+'으로 요약을 구성함; 추가 LLM 호출 없음')
        if mode in ('mock', 'replay'):
            uncertainties.append('데모·합성 데이터: 실제 기업 분석에 사용할 수 없음')
        if getattr(model, 'paid', False) is False and mode != 'mock':
            uncertainties.append('LLM 미사용: Python 템플릿 결과이며 AI 해석 품질은 검증하지 않음')
        uncertainties += getattr(provider, 'warnings', [])
        if any(d.earnings_status for d in s['evidence']):
            uncertainties.append('실적 발표 원문은 정기보고서 재무계정과 구분해 표시함. 잠정실적은 확정 수치가 아니며 아래 비교표의 기간과 다를 수 있음')
        if removed_numbers:
            uncertainties.append(f'모델 초안에서 근거/계산에 없는 수치가 포함된 주장 {removed_numbers}건 제외; 추가 LLM 호출 없음')
        if editorial:
            uncertainties = [u.replace('추가 LLM 호출 없음','자동 검증 자체의 추가 호출 없음; 별도 편집 검토/보완 내역 참조') for u in uncertainties]
        transport = getattr(provider, 'transport', None)
        if transport:
            uncertainties += transport.warnings
        if any(d.coverage != 'body' for d in s['evidence']):
            uncertainties.append('일부 기사는 제목·검색 요약만 확보했으며 본문을 읽지 않음')
        execution = Execution(mode=mode, tools=budget.tools, tool_calls=budget.tool_calls,
            llm_calls=budget.llm_calls, collected_documents=len(budget.document_ids),
            paid_llm_calls=budget.llm_calls if getattr(model, 'paid', False) else 0,
            tokens=getattr(model, 'tokens', None), model_provider=type(model).__name__,
            search_provider=type(search).__name__, http_calls=getattr(transport, 'calls', 0),
            http_cache_hits=getattr(transport, 'cache_hits', 0),
            embedding_calls=getattr(search, 'embedding_calls', 0),
            evidence_characters=sum(len(d.model_dump_json()) for d in s['evidence']),
            cache_hits=budget.cache_hits, elapsed_seconds=round(time.monotonic()-budget.started, 4),
            trace=s['trace'] + ['write', 'validate', 'save'])
        label = ('데모·합성 데이터' if mode == 'mock' else
                 '실제 기업명·합성 API 응답 테스트' if mode == 'replay' else
                 '실제 공개자료·AI 초안' if getattr(model, 'paid', False) and budget.llm_calls else '실제 공개자료·LLM 미사용')
        report = Report(label=label, company_name=s['company']['name'], company_code=s['company']['code'],
            as_of=req.as_of, data_scope=f'뉴스 최근 {req.news_days}일, 주요 공시 최근 {req.disclosure_days}일(기준일 포함); 실적 표는 최신 정기보고서 및 전년 동기, 잠정·실적 발표는 별도 표시',
            financials=comparisons, sources=s['evidence'], uncertainties=list(dict.fromkeys(uncertainties)),
            indicators=indicators,
            supplied_sources=(provider.supplied_report_sources()
                if callable(getattr(provider,'supplied_report_sources',None)) else []),
            financial_history_sources=(provider.financial_history_sources(s['company']['code'], req.as_of)
                if callable(getattr(provider, 'financial_history_sources', None)) else []),
            execution=execution, analysis_status=AnalysisStatus(**section_status),
            requested_sections=requested_sections, retrieval=s['retrieval'],
            business_research=dossier,
            editorial=editorial,
            events=group_events(s['evidence']), claim_support=link_claims(draft,s['evidence'],comparisons),
            **draft.model_dump())
        return {'report': report, 'review_path':str(review_path.resolve())}

    def validate(s):
        budget.check_time()
        report = Report.model_validate_json(s['report'].model_dump_json())
        # 모델이 출처 메타데이터나 계산 결과를 바꾸지 않았는지 확인한다.
        if report.sources != s['evidence'] or report.financials != compare(s['evidence']):
            raise ValueError('출처 또는 계산 결과 변경')
        return {'report': report}

    def store(s):
        budget.check_time()
        s['report'].execution.elapsed_seconds = round(time.monotonic() - budget.started, 4)
        paths = save(s['report'], output)
        budget.check_time()
        return {'paths': paths}

    graph = StateGraph(AgentState)
    for name, node in [('collect', collect), ('plan_search',plan_search), ('retrieve',retrieve),
                       ('check', check), ('additional', additional),
                       ('write', write), ('validate', validate), ('save', store)]:
        graph.add_node(name, node)
    graph.add_edge(START, 'collect')
    graph.add_edge('collect', 'plan_search')
    graph.add_edge('plan_search', 'retrieve')
    graph.add_edge('retrieve', 'check')
    graph.add_conditional_edges('check', lambda s: 'additional' if s['pending'] else 'write',
                                {'additional': 'additional', 'write': 'write'})
    graph.add_edge('additional', 'retrieve')
    graph.add_edge('write', 'validate')
    graph.add_edge('validate', 'save')
    graph.add_edge('save', END)
    return graph.compile()

def run(request: Request, output: Path, limits=None, provider=None, search=None, model=None, mode='mock', observer=None):
    budget = Budget(limits or Limits.from_env(), observer=observer)
    return build_graph(budget, output, provider or SampleProvider(), search or LocalSearch(),
                       model or MockModel(), mode).invoke({'request': request}, {'recursion_limit': 24})
