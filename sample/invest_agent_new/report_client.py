"""Report HTTP boundary: explicit context, one attempt, no write-capable finance API."""
import re
from datetime import date
from uuid import uuid4
import requests
from report_input import build_report_input, prepare_report_dependencies


def resolve_report_context(task, onto, today, context=None):
    context = context or {}
    codes = set(re.findall(r'(?<!\d)\d{6}(?!\d)', task.question))
    question=re.sub(r'\s+','',task.question).casefold()
    matches=[]
    for stock in onto.stocks:
        code=stock.get('stock_code') or stock.get('단축코드')
        if not re.fullmatch(r'\d{6}',str(code or '')):
            continue
        names=[stock.get('name') or stock.get('한글명') or '']
        aliases=stock.get('aliases') or ''
        names.extend(aliases.split('|') if isinstance(aliases,str) else aliases)
        for name in names:
            name=re.sub(r'\s+','',name).casefold()
            if not name:continue
            for match in re.finditer(re.escape(name),question):
                matches.append((match.start(),match.end(),code))
    # A short company's name inside a longer company name is not a second company.
    for start,end,code in matches:
        if not any(a<=start and end<=b and b-a>end-start for a,b,_ in matches):
            codes.add(code)
    if context.get('company'):
        codes.add(context['company'])
    if len(codes) != 1:
        raise ValueError('리포트를 작성할 기업 하나를 기업명 또는 6자리 종목코드로 지정해 주세요.')
    dates = set(re.findall(r'\d{4}-\d{2}-\d{2}', task.question))
    if context.get('as_of'):
        dates.add(str(context['as_of']))
    if len(dates) > 1:
        raise ValueError('리포트 기준일을 하나로 지정해 주세요.')
    if not dates and re.search(r'어제|그제|작년|지난|이번|올해|내일', task.question):
        raise ValueError('리포트 기준일을 YYYY-MM-DD로 지정해 주세요.')
    as_of = date.fromisoformat(next(iter(dates))) if dates else today
    return next(iter(codes)), as_of


def make_report_executor(url, onto, today, *, writer='template', session=None):
    transport = session or requests
    def execute(task, state):
        if not url:
            return {'status':'not_connected','answer':'리포트 서비스 주소가 설정되지 않았습니다.'}
        if writer not in ('template', 'bedrock'):
            return {'status':'failed','answer':'리포트 작성 방식 설정이 올바르지 않습니다.'}
        request_id = state.get('request_id')
        if writer == 'bedrock' and not request_id:
            return {'status':'needs_input','answer':'AI 리포트에는 중복 실행 방지 요청 ID가 필요합니다.'}
        request_id = request_id or uuid4().hex
        try:
            company, as_of = resolve_report_context(task, onto, today, state.get('report_context'))
            body = build_report_input(task,request_id=request_id,company_code=company,
                as_of=as_of,dependency_results=prepare_report_dependencies(task,state,onto,company),writer=writer,
                prompt=state.get('question') or task.question)
        except (ValueError, TypeError):
            return {'status':'needs_input','answer':'리포트의 기업·기준일 또는 선행 작업의 구조화된 자료를 확인해 주세요.'}
        try:
            response=transport.post(url.rstrip('/')+'/integration/reports',json=body,
                                    timeout=(5,330),allow_redirects=False)
            if response.status_code in (307,308,301,302,303):
                return {'status':'failed','answer':'리포트 서비스가 다른 주소로 이동했습니다. 서버 설정을 확인해 주세요.'}
            payload=response.json()
            if response.status_code == 202:
                return {'status':'running','answer':'리포트 생성 중입니다. 같은 요청 ID로 결과를 확인해 주세요.',
                        'request_id':request_id,'run_id':payload.get('run_id')}
            if response.status_code >= 400:
                return {'status':'failed','answer':'리포트 서비스가 요청을 처리하지 못했습니다.',
                        'request_id':request_id,'error_code':payload.get('detail',{}).get('error_code')
                        if isinstance(payload.get('detail'),dict) else None}
            if not isinstance(payload,dict) or not isinstance(payload.get('publication'),dict):
                raise ValueError('invalid report response')
            report=payload.get('report')
            if report is not None and not isinstance(report,dict):
                raise ValueError('invalid report body')
            return {'status':'ok' if report else 'partial',
                    'answer':payload['publication'].get('message','리포트 결과를 확인해 주세요.'),
                    'request_id':request_id,'run_id':payload.get('run_id'),
                    'report':report,'publication':payload['publication']}
        except requests.Timeout:
            return {'status':'unknown','answer':'리포트 응답을 기다리는 시간이 초과되었습니다. 실행 여부가 불명확하므로 같은 요청 ID로 확인하세요. 자동 재시도하지 않습니다.',
                    'request_id':request_id}
        except (requests.RequestException,ValueError,TypeError,AttributeError):
            return {'status':'failed','answer':'리포트 서비스 연결 또는 응답 형식을 확인해 주세요.',
                    'request_id':request_id}
    return execute
