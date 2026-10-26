import json
from pathlib import Path

def markdown(report):
    lines = [f'# {report.company_name} 기업 분석 리포트', '', f'**{report.label}**',
             f'분석 기준일: {report.as_of} (한국 시간)', f'자료 범위: {report.data_scope}', '']
    if report.retrieval:
        review=report.retrieval
        status={'covered':'요청 범위의 참고 자료 확보', 'partial':'일부 자료 부족 · 판단에 제한 있음', 'abstained':'요청 주제 판단 보류'}[review.status]
        lines += [f'자료 점검: **{status}**',
                  '요청 사건 주제: '+(', '.join(review.topics) or '선택한 분석 항목 중심'),
                  '판단 보류 주제: '+(', '.join(review.unanswered_topics) or '없음'),
                  review.limitation, '']
    if report.editorial:
        status = {'approved':'편집 검토 기준 충족', 'needs_revision':'편집 품질 미통과', 'not_reviewed':'편집 검토 미실행'}[report.editorial['status']]
        lines += ['편집 검토: **'+status+'**', report.editorial['limitation'], '']
        for index, decision in enumerate(report.editorial['history']):
            lines += [f'검토 {index+1}: '+decision['overall'], '']
    earnings = sorted((source for source in report.sources if source.earnings_status),
                      key=lambda source: source.published_at, reverse=True)
    if report.business_research:
        dossier = report.business_research
        lines += ['## 사업별 분석 질문과 확보 범위', '', dossier['limitation'], '']
        for area in dossier['areas']:
            status = '관련 구절 확보·답변 검증 필요' if area['status'] == 'reference_found' else '질문에 대한 근거 부족'
            lines += [f'- **{area["label"]}**: {area["question"]} — {status}; 사업 후보 출처: '+', '.join(area['anchor_source_ids'])]
        lines += ['- '+item for item in dossier['missing']]
        for search in dossier.get('news_searches',[]):
            lines += [f'- 사업별 뉴스 **{search["label"]}** · 검색어: {search["query"]} · 상태: {search["status"]} · 관련 후보 {search["found_count"]}건 / 최종 근거 {len(search["selected_source_ids"])}건']
        lines += ['']
    if earnings:
        lines += ['## 최근 실적 발표 · 잠정실적 포함', '',
                  '발표 원문 발췌. 잠정 수치는 결산 전 추정치이며 정기보고서 비교표와 기간이 다를 수 있습니다.', '']
        for source in earnings:
            label = '잠정실적 · 확정 전' if source.earnings_status == 'preliminary' else '기업 실적 발표'
            lines += [f'### {source.title}', '', f'{label} · 발표 {source.published_at.date()} · [{source.source_id}]({source.url})', '',
                      '> '+source.content.replace('\n', '\n> ') if source.coverage != 'title' else '제목만 확보. 수치는 원문 확인 필요.', '']
    for title, section, items in [('핵심 요약', 'summary', report.summary), ('주요 뉴스·공시 이슈', 'issues', report.issues),
                         ('긍정 요인', 'positives', report.positives), ('위험 요인', 'risks', report.risks)]:
        lines += [f'## {title}', '']
        empty_message = '자료 부족'
        if section in ('issues', 'positives', 'risks'):
            status = getattr(report.analysis_status, section) if report.analysis_status else (
                'not_run' if report.execution.model_provider == 'TemplateModel' else 'insufficient_evidence')
            empty_message = {'not_requested':'이번 요청에서 선택하지 않은 항목입니다.',
                             'not_run':'LLM 해석 미실행: 템플릿 모드는 이 항목을 분석하지 않습니다.',
                             'filtered_out':'검증에서 제외: 근거 또는 수치가 부적합하여 추가 확인이 필요합니다.',
                             'insufficient_evidence':'자료 부족: 확보한 근거에서 이 요인을 뒷받침하지 못했습니다.'}.get(status, '자료 부족')
        if report.requested_sections and section != 'summary' and section not in report.requested_sections:
            empty_message = '이번 요청에서 선택하지 않은 항목입니다.'
        for c in items:
            text = c.text.replace('\n', '\n\n  ')
            if c.heading:
                lines += [f'### {c.heading}', '']
            lines.append(f'- [{"출처의 사실 주장" if c.kind == "fact" else "모델의 해석"}] {text} [{", ".join(c.source_ids)}]')
        if not items:
            lines.append(f'- {empty_message}')
        lines += ['']
    lines += ['## 정기보고서 기준 실적과 전년 동기 비교', '', '| 항목/기간 | 당기 | 전년 | 증감률 | 출처/비고 |', '|---|---:|---:|---:|---|']
    for c in report.financials:
        lines.append(f'| {c.metric} ({c.year} Q{c.quarter}, {c.basis}, {c.period}, {c.unit}) | {c.current} | {c.previous if c.previous is not None else "자료 부족"} | {str(c.yoy_percent) + "%" if c.yoy_percent is not None else "계산 불가"} | {", ".join(c.source_ids)}; {c.note} |')
    if not report.financials:
        lines += ['| 자료 부족 | - | - | - | - |']
    if report.indicators:
        from .indicators import LIMITATION
        names = {'confirmed':'확인됨','unavailable':'미확보','fetch_failed':'조회 실패',
                 'not_comparable':'비교 불가','not_disclosed':'미공개 확인'}
        lines += ['', '## 작성 시 확인한 재무 지표', '', LIMITATION, '',
                  '| 지표 | 기간·기준 | 값 | 확보 상태 | 전년 비교·한계 | 출처 |', '|---|---|---:|---|---|---|']
        for i in report.indicators:
            period = f'{i.year} Q{i.quarter} {i.basis} {i.period}' if i.year else '기간 미확인'
            value = f'{i.value}{i.unit}' if i.value is not None else '-'
            note = (f'전년 동기 {i.yoy_percent:+}%; ' if i.yoy_percent is not None else '')+i.comparison_note+'; '+i.note
            lines.append(f'| {i.metric} | {period} | {value} | {names[i.status]} | {note} | {", ".join(i.source_ids) or "-"} |')
    if report.financial_history_sources:
        from .publication import financial_history
        lines += ['', '## 최근 5개년 연간 실적', '', '팀 DB 우선 조회, 누락값만 DART 보완. 보완 실적은 DB에 저장하지 않음. 연결 기준, 단위: 억원.', '', '| 연도 | 매출액 | 영업이익 | 당기순이익 |', '|---|---:|---:|---:|']
        for row in financial_history(report):
            values = {v['metric']: v for v in row['values']}
            cells = [values[m]['value'] + ' (' + ', '.join(values[m]['source_ids']) + ')' if m in values else '자료 없음' for m in ('매출액', '영업이익', '당기순이익')]
            lines.append('| ' + str(row['year']) + ' | ' + ' | '.join(cells) + ' |')
        for source in report.financial_history_sources:
            lines.append('- [' + source.source_id + '](' + str(source.url) + ') · ' + source.provider)
    if report.events:
        lines += ['', '## 잠정 사건 묶음', '', '같은 사건 후보를 모은 목록이며 독립 출처의 교차 검증이나 사건의 동일성 확정을 뜻하지 않습니다.', '']
        for group in report.events:
            lines.append(f'- {group.title} — 출처 {", ".join(group.source_ids)}')
    if report.claim_support:
        lines += ['', '## 주장별 연결 근거 구절', '', '인용한 자료 안에서 어휘가 겹치는 구절의 위치입니다. 주장 전체를 의미적으로 검증한 결과가 아닙니다.', '']
        names={'summary':'핵심 요약','issues':'주요 이슈','positives':'긍정 요인','risks':'위험 요인'}
        for support in report.claim_support:
            lines += [f'### {names[support.section]} {support.index+1}', '', getattr(report,support.section)[support.index].text, '']
            if not support.excerpts:
                lines += ['- 대응 구절을 찾지 못함: 인용 자료를 직접 확인해야 합니다.', '']
            for span in support.excerpts:
                field='제목' if span.field=='title' else {'body':'본문 발췌','summary':'검색 요약','title':'제목 범위'}[span.coverage]
                lines += [f'- {span.source_id} · {field}', '', '> '+span.text.replace('\n','\n> '), '']
            if support.calculation_source_ids:
                lines += ['- Python 계산 참조: '+', '.join(support.calculation_source_ids), '']
    for title, items in [('앞으로 확인할 사항', report.watch_items), ('자료 부족과 불확실성', report.uncertainties)]:
        lines += ['', f'## {title}', ''] + [f'- {x}' for x in items]
    lines += ['', '## 전달받은 시장 자료', '']
    for source in report.supplied_sources:
        if source.market:
            lines.append('- '+source.content+' ['+source.source_id+']')
    lines += ['', '## 출처 목록', '']
    for d in {d.source_id:d for d in [*report.sources,*report.supplied_sources]}.values():
        published = str(d.published_at.date()) + ' (날짜만 제공)' if d.published_precision == 'date' else d.published_at.isoformat()
        lines += [f'- {d.source_id}: [{d.title}]({d.url}) — 발표 {published}, 사건 {d.event_date or "미상"}, 수집 {d.collected_at.isoformat()}, 확보 범위 {d.coverage}, 제공자 {d.provider}']
    lines += ['', '## 실행 요약', '', '```json', json.dumps(report.execution.model_dump(), ensure_ascii=False, indent=2), '```', '',
              '구조 검증과 출처 연결 확인은 사실성의 완전한 검증이 아닙니다. 실제 연동 범위는 실행 모드와 실행 요약을 확인하세요.']
    return '\n'.join(lines) + '\n'

def save(report, directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    stem = f'{report.company_code}_{report.as_of}'
    json_path, md_path = directory / (stem + '.json'), directory / (stem + '.md')
    json_path.write_text(report.model_dump_json(indent=2), encoding='utf-8')
    md_path.write_text(markdown(report), encoding='utf-8')
    return [str(json_path.resolve()), str(md_path.resolve())]
