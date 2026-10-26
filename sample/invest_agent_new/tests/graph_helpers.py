"""하위 조회 테스트에만 사용: 내부 작업을 새 API 의미 분석 결과로 표현한다."""
from api_analyzer import ApiIntent,ApiAnalysis
from routing_models import RoutePlan,ServiceTask
from workflow import build_graph


def intent_from_task(task):
    if task.history:
        h=task.history
        return ApiIntent(question=task.question,entity=task.entity,product=h.product,topic=task.provides,
                         data_kind='history',series=h.series,interval=h.interval,start_date=h.start_date,end_date=h.end_date,
                         start_time=h.start_time,end_time=h.end_time,requested_fields=h.requested_fields,
                         investor_types=h.investor_types,venue=h.venue,adjusted=h.adjusted)
    q=task.quote
    return ApiIntent(question=task.question,entity=task.entity,product='sector' if task.target=='sector' else q.product if q else 'auto',
                     topic=task.provides,requested_fields=q.requested_fields if q else ['price'],venue=q.venue if q else 'AUTO')


def build_api_graph(onto,tasks,llm=None,model='fake',notes=None,**kwargs):
    return build_graph(onto,llm,model,route_fn=lambda *a,**kw:RoutePlan(tasks=[ServiceTask(id='api',question='API 조회',service='api')]),
                       analysis_fn=lambda *a,**kw:ApiAnalysis(requests=[intent_from_task(t) for t in tasks],notes=notes or []),**kwargs)


def api_result(state,index=0):
    return state['results']['api']['items'][index]['result']
