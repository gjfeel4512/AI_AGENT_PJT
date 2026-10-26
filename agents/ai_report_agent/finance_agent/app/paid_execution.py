"""유료 시도 직전 기록과 한 실행 내 재호출 차단. SDK 자동 재시도는 모델에서 차단."""
import os
from datetime import datetime, timezone
from .service_records import write_json


class RecordedPaidModel:
    paid = True

    def __init__(self, model, directory):
        self.model, self.directory = model, directory
        self.used = False

    def __getattr__(self, name):
        return getattr(self.model, name)

    def write(self, evidence, comparisons):
        if self.used or (self.directory / 'paid.json').exists():
            raise RuntimeError('유료 시도는 이미 시작되었습니다. 재시도하지 않습니다.')
        self.used = True
        record = {'status': 'started', 'paid_llm_calls': 1, 'tokens': None,
                  'started_at': datetime.now(timezone.utc).isoformat(),
                  'model_id': os.environ.get('FINANCE_BEDROCK_MODEL_ID')}
        write_json(self.directory / 'paid.json', record)
        try:
            draft = self.model.write(evidence, comparisons)
        except Exception:
            diagnostic = getattr(self.model, 'draft_diagnostic', None)
            if diagnostic:
                write_json(self.directory / 'diagnostic_write.json', diagnostic)
            record.update(status='failed', tokens=getattr(self.model, 'tokens', None))
            write_json(self.directory / 'paid.json', record)
            raise
        diagnostic = getattr(self.model, 'draft_diagnostic', None)
        if diagnostic:
            write_json(self.directory / 'diagnostic_write.json', diagnostic)
        record.update(status='completed', tokens=getattr(self.model, 'tokens', None))
        write_json(self.directory / 'paid.json', record)
        return draft

    def _editorial_phase(self, stage, function):
        path = self.directory / ('paid_' + stage + '.json')
        if path.exists():
            raise RuntimeError('같은 편집 단계의 유료 호출은 재실행하지 않습니다.')
        record = {'status':'started', 'stage':stage, 'paid_llm_calls':1,
                  'started_at':datetime.now(timezone.utc).isoformat()}
        write_json(path,record)
        import json
        total_path = self.directory/'paid.json'
        total = json.loads(total_path.read_text(encoding='utf-8'))
        total.update(status='started',last_stage=stage,paid_llm_calls=total['paid_llm_calls']+1)
        write_json(total_path,total)
        try:
            result = function()
        except Exception:
            record.update(status='failed',tokens=getattr(self.model,'tokens',None))
            diagnostic = getattr(self.model, 'draft_diagnostic' if stage == 'revision' else 'editorial_diagnostic', None)
            if diagnostic:
                write_json(self.directory/('diagnostic_'+stage+'.json'),diagnostic)
            write_json(path,record)
            total.update(status='failed',tokens=getattr(self.model,'tokens',None))
            write_json(total_path,total)
            raise
        diagnostic = getattr(self.model, 'draft_diagnostic' if stage == 'revision' else 'editorial_diagnostic', None)
        if diagnostic:
            write_json(self.directory/('diagnostic_'+stage+'.json'), diagnostic)
        record.update(status='completed',tokens=getattr(self.model,'tokens',None))
        write_json(path,record)
        total.update(status='completed',tokens=getattr(self.model,'tokens',None))
        write_json(total_path,total)
        return result

    def review(self, draft, evidence, comparisons, stage='initial'):
        if stage not in ('initial','final'):
            raise ValueError('알 수 없는 편집 단계')
        return self._editorial_phase('review_'+stage,
            lambda:self.model.review(draft,evidence,comparisons,stage=stage))

    def revise(self, draft, evidence, comparisons, feedback):
        return self._editorial_phase('revision',lambda:self.model.revise(draft,evidence,comparisons,feedback))
