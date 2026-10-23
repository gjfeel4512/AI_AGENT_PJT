from fastapi.testclient import TestClient
from app.service import create_app
from app.graph import run
from app.models import TemplateModel


def payload():
    return dict(request_id='supervisor-request-0001',task_id='r1',company='900001',
                as_of='2026-10-22',prompt='데모전자 리포트 생성')


def test_integration_creates_and_reuses_report_without_network(tmp_path):
    calls=[]
    def runner(request,directory):
        calls.append(request)
        return run(request,directory,model=TemplateModel())
    client=TestClient(create_app(tmp_path,runner=runner))
    first=client.post('/integration/reports',json=payload())
    second=client.post('/integration/reports',json=payload())
    assert first.status_code==second.status_code==201
    assert len(calls)==1 and second.json()['reused'] is True
    assert first.json()['run_id']==second.json()['run_id']
    replanned=payload();replanned['task_id']='r2'
    retry=client.post('/integration/reports',json=replanned)
    assert retry.status_code==201 and retry.json()['reused'] is True
    assert len(calls)==1
    changed=payload();changed['prompt']='데모전자 위험 리포트'
    assert client.post('/integration/reports',json=changed).status_code==409
    assert len(calls)==1


def test_upstream_status_reaches_runner_without_inventing_values(tmp_path):
    seen=[]
    def runner(request,directory):
        seen.append(request.upstream)
        return run(request,directory,model=TemplateModel())
    client=TestClient(create_app(tmp_path,runner=runner))
    data=payload();data['upstream']=[dict(task_id='f1',service='financial',status='not_connected')]
    response=client.post('/integration/reports',json=data)
    assert response.status_code==201 and seen[0][0].status=='not_connected'
    assert seen[0][0].financials==[]


def test_supervisor_to_report_service_end_to_end_offline(tmp_path,monkeypatch):
    from pathlib import Path
    from datetime import date
    from types import SimpleNamespace
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[4]/'sample/invest_agent_new'))
    from workflow import build_graph
    from routing_models import RoutePlan,ServiceTask
    from report_client import make_report_executor
    generated=[]
    def runner(request,directory):
        generated.append(request)
        return run(request,directory,model=TemplateModel())
    receiver=TestClient(create_app(tmp_path,runner=runner))
    class LocalTransport:
        def post(self,url,**kwargs):
            assert url=='http://local-report/integration/reports'
            return receiver.post('/integration/reports',json=kwargs['json'])
    onto=SimpleNamespace(stocks=[{'한글명':'데모전자','단축코드':'900001'}])
    task=ServiceTask(id='r1',service='report',question='데모전자 리포트 생성')
    graph=build_graph(onto,None,'offline',route_fn=lambda *a,**kw:RoutePlan(tasks=[task]),
        report_executor=make_report_executor('http://local-report',onto,date(2026,10,22),session=LocalTransport()))
    state=graph.invoke({'question':task.question,'request_id':'integration-e2e-0001'})
    output=state['results']['r1']
    assert output['status']=='ok' and output['report']['company_code']=='900001'
    assert output['report']['sources'] and len(generated)==1
    again=graph.invoke({'question':task.question,'request_id':'integration-e2e-0001'})
    assert again['results']['r1']['run_id']==output['run_id'] and len(generated)==1
