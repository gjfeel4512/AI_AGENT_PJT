"""고객 제공 전 심사와 전용 출력. 원본 리포트·검토 기록은 변경하지 않는다."""
from decimal import Decimal


def _number(value):
    return f'{Decimal(value):,.2f}'


def _reviewed_claims(report):
    """graph가 최종 supported 항목만 남긴 목록을 항목별로 확인한다."""
    sections = {s:[] for s in ('summary','issues','positives','risks')}
    if report.execution.mode in ('mock','replay') or not report.editorial:
        return sections
    history = report.editorial.get('history', [])
    if not history:
        return sections
    if report.retrieval and report.retrieval.status == 'abstained':
        return sections
    final = history[-1]
    sources = {s.source_id:s for s in report.sources}
    from .evaluation import claim_diagnostics
    for section in sections:
        claims = getattr(report,section)
        supported = [c for c in final['claims'] if c['section']==section and c['verdict']=='supported']
        # 저장 목록은 graph에서 제외 항목을 제거한 뒤 인덱스가 다시 매겨진다.
        # 최종 supported 개수와 다르면 미검토 fallback/불명확한 목록을 노출하지 않는다.
        if len(supported) != len(claims):
            continue
        for claim in claims:
            if claim.reasoning:
                quote = claim.reasoning.evidence_quote
                if not quote or not any(quote in sources[sid].content for sid in claim.source_ids):
                    continue
            diagnostics = claim_diagnostics(claim,report.sources,report.financials)
            if diagnostics['unsupported_numbers'] or diagnostics['quantity_mismatches']:
                continue
            sections[section].append(claim.model_dump(mode='json'))
    return sections


def financial_history(report):
    """연간 누적 자료만 묶고 연결·별도 기준과 출처를 보존한다."""
    metrics = ('매출액', '영업이익', '당기순이익')
    selected = {}
    factors = {'원': Decimal('0.00000001'), '백만원': Decimal('0.01'), '억원': Decimal(1)}
    explicit = {(s.financial.basis, s.financial.year, s.financial.metric)
                for s in report.financial_history_sources if s.financial}
    narrative = [s for s in report.sources if not s.financial or
                 (s.financial.basis, s.financial.year, s.financial.metric) not in explicit]
    for source in sorted([*narrative, *report.financial_history_sources], key=lambda s: s.published_at):
        f = source.financial
        if (not f or f.metric not in metrics or f.quarter != 4 or f.period != '누적'
                or source.company_code != report.company_code or f.year > report.as_of.year
                or source.published_at.date() > report.as_of or not f.value.is_finite()):
            continue
        selected[(f.basis, f.year, f.metric)] = dict(
            metric=f.metric, value=str(f.value * factors[f.unit]), source_ids=[source.source_id])
    result = []
    for basis in ('연결', '별도'):
        available = [year for b, year, metric in selected if b == basis]
        if not available:
            continue
        latest = report.as_of.year - 1
        for year in range(latest - 4, latest + 1):
            values = [selected[(basis, year, m)] for m in metrics if (basis, year, m) in selected]
            result.append(dict(year=year, basis=basis, unit='억원', values=values))
    return result


def customer_report(report):
    # Revalidate stored reports too; removing a warning never grants publication approval.
    from .schemas import Report
    report = Report.model_validate_json(report.model_dump_json())
    reviewed = _reviewed_claims(report)
    analytical = any(reviewed.values())
    has_financials = bool(report.supplied_sources or report.financial_history_sources or report.financials or any(i.status == 'confirmed' for i in report.indicators))
    demo = report.execution.mode in ('mock','replay')
    kind = 'analysis' if analytical and not demo else 'financial_summary' if has_financials else 'withheld'
    publication = dict(status='ready' if kind=='analysis' and report.editorial.get('status')=='approved' else 'limited' if kind=='analysis' or has_financials else 'withheld',
                       kind=kind, title='기업 분석 리포트' if kind=='analysis' else '공시 기반 실적 요약',
                       message='공시·뉴스를 바탕으로 확인된 내용과 사업 영향을 정리했습니다.' if kind=='analysis' else
                       '공시로 확인한 실적과 현금흐름을 정리했습니다.' if has_financials else
                       '리포트 작성에 필요한 자료가 부족합니다. 기업명과 자료 기간을 확인해 주세요.')
    if demo:
        publication.update(title='가상 기업 실적 예제', message='가상 자료로 구성한 예제입니다. 실제 기업 분석 결과가 아닙니다.')
    if kind == 'withheld':
        return dict(publication=publication, report=None)
    summary = []
    if kind == 'analysis':
        summary = reviewed['summary']
    if not summary:
        for c in report.financials:
            period = f'{c.year}년 '+(f'{c.quarter}분기' if c.period=='분기' else f'{c.quarter}분기까지 누적')
            if c.period=='누적' and c.quarter==4:
                period = f'{c.year}년 연간'
            text = f'{period} {c.basis} {c.metric}은 {_number(c.current)}{c.unit}입니다.'
            if c.previous is not None:
                text += f' 전년 동기 {_number(c.previous)}{c.unit}과 비교됩니다.'
                if c.metric=='영업이익' and c.previous<0<c.current:
                    text += ' 전년 동기 적자에서 흑자로 전환됐습니다.'
                elif c.metric=='영업이익' and c.current<0<c.previous:
                    text += ' 전년 동기 흑자에서 적자로 전환됐습니다.'
                elif c.yoy_percent is not None and c.previous>0:
                    text += f' 전년 동기 대비 {abs(c.yoy_percent):,.2f}% '+('증가했습니다.' if c.yoy_percent>0 else '감소했습니다.' if c.yoy_percent<0 else '변동이 없습니다.')
            summary.append(dict(text=text,kind='fact',source_ids=c.source_ids))
    indicators = [dict(metric=i.metric,value=str(i.value),unit=i.unit,year=i.year,quarter=i.quarter,
                       period=i.period,basis=i.basis,source_ids=i.source_ids,
                       yoy_percent=str(i.yoy_percent) if i.yoy_percent is not None else None,
                       comparison_note=i.comparison_note.replace('Python 계산','계산'))
                  for i in report.indicators if i.status=='confirmed']
    if not summary and indicators:
        latest = max((i['year'],i['quarter']) for i in indicators)
        summary = [dict(text=f"{i['year']}년 {i['quarter']}분기 {i['basis']} {i['period']} {i['metric']}: {_number(i['value'])}{i['unit']}.",
                        kind='fact',source_ids=i['source_ids']) for i in indicators
                   if (i['year'],i['quarter'])==latest][:3]
    limitations=[]
    if kind == 'analysis' and report.editorial.get('status') != 'approved':
        limitations.append('전체 편집 승인은 미완료이며, 검토를 통과한 문장만 제공합니다. 수정이 필요한 문장은 제외했습니다.')
    if kind!='analysis':
        limitations.append('전사 재무자료만으로 개별 사업·제품의 수익성과 실적 변동 원인을 확정할 수 없습니다.')
        limitations.append('가동률·제품별 수익성·고객 발주 변화에 대한 해석은 추가 자료 확인이 필요합니다.')
    dated = [i for i in report.indicators if i.year is not None]
    if dated:
        latest = max((i.year,i.quarter) for i in dated)
        missing = list(dict.fromkeys(i.metric for i in dated if (i.year,i.quarter)==latest and i.status!='confirmed'))
        if missing:
            limitations.append('이번 자료에서 수치를 확인하지 못한 항목: '+', '.join(missing)+'. 누락된 값을 0으로 처리하지 않았습니다.')
    if report.retrieval and report.retrieval.unanswered_topics:
        limitations.append('자료를 충분히 확보하지 못한 요청 주제: '+', '.join(report.retrieval.unanswered_topics)+'.')
    if any(c.previous is None for c in report.financials):
        limitations.append('일부 실적의 전년 동기 비교값이 확보되지 않아 해당 증감률을 제공하지 않습니다.')
    # No unreviewed watch_items, draft claims, scores, execution trace, or generic warnings.
    sections = {s:(reviewed[s] if kind=='analysis' else [])
                for s in ('issues','positives','risks')}
    follow_up = []
    if kind=='analysis':
        follow_up = list(dict.fromkeys(c['reasoning']['condition'] for section in ('positives','risks')
                          for c in sections[section] if c.get('reasoning')))[:4]
    else:
        follow_up = ['같은 기간·회계 기준의 다음 실적에서 매출과 영업이익 변화를 비교합니다.',
                     '사업별 가동률·제품별 수익성 자료가 확보되면 실적 변동 원인을 추가 분석합니다.']
    result = dict(company_name=report.company_name,company_code=report.company_code,as_of=str(report.as_of),
                  summary=summary,**sections,financials=[c.model_dump(mode='json') for c in report.financials],
                  indicators=indicators,financial_history=financial_history(report),limitations=limitations,watch_items=follow_up)
    result['market_data']=[dict(**s.market.model_dump(mode='json'),source_ids=[s.source_id])
                           for s in report.supplied_sources if s.market]
    used = {sid for c in [*summary,*sections['issues'],*sections['positives'],*sections['risks'],
                         *result['financials'],*indicators] for sid in c['source_ids']}
    used.update(sid for row in result['financial_history'] for value in row['values'] for sid in value['source_ids'])
    used.update(s.source_id for s in report.supplied_sources)
    all_sources = {s.source_id:s for s in [*report.financial_history_sources, *report.sources, *report.supplied_sources]}
    if any(s.provider == 'team-finance-agent' and s.source_id in used for s in all_sources.values()):
        limitations.append('팀 재무 Agent의 연간 자료는 원 공시 공개일이 응답에 없어 기준일 당시 이용 가능 여부를 확인하지 못했습니다.')
    result['sources']=[dict(source_id=s.source_id,title=s.title,url=str(s.url),
                            published_at=s.published_at.isoformat(),coverage=s.coverage,
                            publication_date_known=s.provider != 'team-finance-agent')
                       for s in all_sources.values() if s.source_id in used]
    return dict(publication=publication,report=result)


def customer_markdown(delivery):
    report=delivery['report']
    if report is None:
        raise ValueError('제공 보류 결과는 다운로드할 수 없습니다.')
    pub=delivery['publication']
    lines=[f"# {report['company_name']} {pub['title']}",'',f"기준일: {report['as_of']}",'',pub['message'],'']
    for key,title in [('summary','핵심 요약'),('issues','주요 이슈'),('positives','긍정 요인'),('risks','위험 요인')]:
        if report[key]:
            lines += ['## '+title,'']
            for c in report[key]:
                lines += ['- '+c['text'], '  출처: '+', '.join(c['source_ids']),'']
    lines += ['## 확인된 실적','', '| 항목·기간·기준 | 당기 | 전년 동기 |','|---|---:|---:|']
    for c in report['financials']:
        lines.append(f"| {c['metric']} · {c['year']} Q{c['quarter']} · {c['basis']} · {c['period']} | {_number(c['current'])}{c['unit']} | {str(c['previous'])+c['unit'] if c['previous'] is not None else '미확보'} |")
    if report['indicators']:
        lines += ['','## 확인된 재무 지표','','누적 금액과 기말 잔액을 구분합니다. 서로 다른 누적 기간의 금액을 전분기 성장률로 비교하지 않습니다.',
                  '','| 지표·기간·기준 | 값 | 출처 |','|---|---:|---|']
        for i in report['indicators']:
            lines.append(f"| {i['metric']} · {i['year']} Q{i['quarter']} · {i['basis']} · {i['period']} | {_number(i['value'])}{i['unit']} | {', '.join(i['source_ids'])} |")
    if report['financial_history']:
        lines += ['', '## 최근 5개년 연간 실적', '', '팀 DB 우선 · 누락값 DART 보완 · DB 저장 없음 · 단위: 억원', '', '| 연도·기준 | 매출액 | 영업이익 | 당기순이익 |', '|---|---:|---:|---:|']
        for row in report['financial_history']:
            values = {v['metric']:v for v in row['values']}
            cells = [_number(values[m]['value']) + ' (' + ', '.join(values[m]['source_ids']) + ')' if m in values else '미확보' for m in ('매출액','영업이익','당기순이익')]
            lines.append('| ' + str(row['year']) + ' · ' + row['basis'] + ' | ' + ' | '.join(cells) + ' |')
    if report.get('market_data'):
        lines += ['', '## 전달받은 시장 자료', '']
        for item in report['market_data']:
            lines.append('- '+item['metric']+': '+str(item['value'])+item['unit']+' · 관측 '+item['observed_at']+' · 출처 '+', '.join(item['source_ids']))
    for key,title in [('limitations','분석 범위와 자료 한계'),('watch_items','다음에 확인할 변화')]:
        if report[key]: lines += ['','## '+title,'']+['- '+x for x in report[key]]
    lines += ['','## 출처','']
    lines += [f"- [{s['title']}]({s['url']}) · 공개 {s['published_at'][:10]} · {s['source_id']}" for s in report['sources']]
    return '\n'.join(lines)+'\n'
