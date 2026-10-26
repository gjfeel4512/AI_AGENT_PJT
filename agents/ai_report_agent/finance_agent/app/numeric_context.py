"""지원하는 수치 표현의 국소 문맥. 자연어 전체의 사실성 판정은 하지 않는다."""
import re
from datetime import date
from decimal import Decimal

NUMBER = r'(?:[+−-]?\d+(?:,\d{3})*(?:\.\d+)?|\(\d+(?:,\d{3})*(?:\.\d+)?\))'
QUANTITY = re.compile(r'(' + NUMBER + r')\s*(조원|억원|백만원|만원|원|%|퍼센트|배|건|명)')
BOUNDARY = re.compile(r'[;。!?\n]|(?<!\d)\.(?!\d)|,(?!\d)')
DATE = re.compile(r'(?<!\d)(\d{4})(?:\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일|([-./])(\d{1,2})\4(\d{1,2}))(?!\d)')


def date_spans(text):
    result = []
    for match in DATE.finditer(text):
        try:
            value = date(int(match[1]), int(match[2] or match[5]), int(match[3] or match[6]))
        except ValueError:
            value = None
        result.append((match, value))
    return result


def mask_dates(text):
    return DATE.sub(lambda m: ' '*len(m[0]), text)


def month_spans(text):
    """완전한 날짜와 겹치지 않는 월 표기. 연도 생략은 특정 연도로 단정하지 않는다."""
    full = [m.span() for m, _ in date_spans(text)]
    return [(m, (int(m[1]) if m[1] else None, int(m[2])))
            for m in re.finditer(r'(?<!\d)(?:(\d{4})\s*년\s*)?(\d{1,2})\s*월(?!\s*\d{1,2}\s*일)', text)
            if not any(a < m.end() and m.start() < b for a,b in full)]


def mask_months(text):
    for m, _ in reversed(month_spans(text)):
        text = text[:m.start()] + ' '*len(m[0]) + text[m.end():]
    return text


def decimal_value(text):
    value = text.replace(',', '').replace('−', '-')
    return -Decimal(value[1:-1]) if value.startswith('(') else Decimal(value)


def numbers(text):
    return {decimal_value(x) for x in re.findall(NUMBER, str(text))}


def metric_aliases(metrics):
    aliases = {metric: metric for metric in metrics}
    for name, canonical in {'매출':'매출액','매출액':'매출액','영업이익':'영업이익',
                            '순이익':'당기순이익','당기순이익':'당기순이익','매출총이익':'매출총이익',
                            '영업이익률':'영업이익률','순이익률':'순이익률','부채비율':'부채비율'}.items():
        aliases.setdefault(name, canonical)
    return aliases


def quantities(text):
    return [(match, decimal_value(match[1]), '%' if match[2] == '퍼센트' else match[2])
            for match in QUANTITY.finditer(text)]


def contexts(text, aliases):
    """지표를 앞/뒤 수치에 연결하고 같은 절에서 명시된 기간을 읽는다."""
    result = []
    pattern = re.compile('|'.join(map(re.escape, sorted(aliases, key=len, reverse=True))))
    # 명시적인 '각각' 뒤의 단순 수치 목록만 지표 순서에 대응한다.
    # 개수/연결 표현이 불명확하면 기존의 보수적 국소 검사를 유지한다.
    paired, shared_directions, list_ranges = {}, {}, []
    for sentence in re.finditer(r'[^;。!?\n]+', text):
        clause = sentence[0]
        if clause.count('각각') != 1:
            continue
        split = clause.index('각각')
        labels = list(pattern.finditer(clause[:split]))
        values = quantities(clause)
        if (len(labels) < 2 or len(labels) != len(values)
                or len({aliases[m[0]] for m in labels}) != len(labels)
                or any(m.start() < split for m, _, _ in values)
                or pattern.search(clause[split:])):
            continue
        if any(not re.fullmatch(r'\s*(?:,|및|와|과)\s*', clause[left.end():right.start()])
               for (left, _, _), (right, _, _) in zip(values, values[1:])):
            continue
        direction = re.match(r'\s*(?:가|의|씩|만큼)?\s*(증가|상승|감소|하락)', clause[values[-1][0].end():])
        for label, (match, _, _) in zip(labels, values):
            offset = sentence.start()+match.start()
            paired[offset] = aliases[label[0]]
            if direction:
                shared_directions[offset] = -1 if direction[1] in ('감소','하락') else 1
        list_ranges.append((sentence.start()+values[0][0].start(), sentence.start()+values[-1][0].end()))
    boundaries = [(-1, 0), *((m.start(), m.end()) for m in BOUNDARY.finditer(text)
                  if not (m[0] == ',' and any(a <= m.start() < b for a,b in list_ranges))), (len(text), len(text))]
    for index in range(len(boundaries)-1):
        start, end = boundaries[index][1], boundaries[index+1][0]
        clause = text[start:end]
        values = quantities(clause)
        assigned = {i: [] for i in range(len(values))}
        for metric in pattern.finditer(clause):
            left = [i for i, (m, _, _) in enumerate(values) if m.end() <= metric.start()]
            right = [i for i, (m, _, _) in enumerate(values) if m.start() >= metric.end()]
            owner = None
            if left:
                gap = clause[values[left[-1]][0].end():metric.start()]
                if re.fullmatch(r'\s*(?:의|인|이|가|은|는|규모의)\s*', gap):
                    owner = left[-1]
            if owner is None and right:
                gap = clause[metric.end():values[right[0]][0].start()]
                # '매출은 증가했으나 영업이익은 적자 ...'에서 금액은 마지막 지표의 값이다.
                if pattern.search(gap) and re.search(r'으나|지만|반면', gap):
                    continue
                owner = right[0]
            if owner is None and left and not clause[values[left[-1]][0].end():metric.start()].strip():
                owner = left[-1]
            if owner is not None:
                assigned[owner].append(aliases[metric[0]])
        for i, (match, value, unit) in enumerate(values):
            if start+match.start() in paired:
                assigned[i] = [paired[start+match.start()]]
            prefix = clause[:match.start()]
            suffix = clause[match.end():values[i+1][0].start() if i+1<len(values) else len(clause)]
            # '영업이익은 ... 22.9조원 증가한 60.5조원'에서 증분 뒤의
            # 실적 수준에도 같은 지표를 연결한다. 다른 지표가 끼면 승계하지 않는다.
            if not assigned[i] and i and re.search(r'(?:증가|감소)한\s*(?:적자\s*)?$', prefix):
                labels = list(pattern.finditer(prefix))
                if labels:
                    assigned[i] = [aliases[labels[-1][0]]]
            if (not assigned[i] and i and unit in ('억원','조원','원','백만원')
                    and values[i-1][2] == '%' and '매출액 비중' in assigned[i-1]
                    and '차지하며' in clause[values[i-1][0].end():match.start()]
                    and not pattern.search(clause[values[i-1][0].end():match.start()])):
                assigned[i] = ['매출액']
            # 구성비를 증감률과 구분한다. 표의 '매출액 비중'도 같은 역할로 검사한다.
            share_prefix = bool(re.search(r'(?:매출(?:액)?의|전체의)\s*$',prefix))
            if unit == '%' and '매출액' in assigned[i] and (share_prefix or re.search(r'비중|집중|차지|구성', clause)):
                if (re.match(r'\s*(?:를|을)?\s*차지', suffix)
                        or (share_prefix and not re.match(r'\s*(?:가|의|씩|만큼)?\s*(?:증가|감소|상승|하락)',suffix))
                        or not re.search(r'증감|증가|감소|전년|대비', clause)):
                    assigned[i] = ['매출액 비중' if m == '매출액' else m for m in assigned[i]]
            years = list(re.finditer(r'(\d{4})\s*년', prefix))
            quarters = re.findall(r'(?:제\s*)?([1-4])\s*분기|Q([1-4])', prefix, flags=re.I)
            year = int(years[-1][1]) if years else None
            # '2026년 실적은 전년동기(2025년 ...) 대비 ...%'의
            # 증감률 기준은 비교 대상 2025년이 아니라 당기 2026년이다.
            if unit == '%' and len(years) >= 2:
                current, previous = years[-2:]
                between = prefix[current.end():previous.start()]
                if (int(current[1]) == int(previous[1])+1 and '전년' in between
                        and '대비' in prefix[previous.end():]):
                    year = int(current[1])
            previous_at = prefix.rfind('전년')
            if (unit != '%' and previous_at >= 0 and year is not None and previous_at > years[-1].start()
                    and '대비' not in prefix[previous_at:]):
                year -= 1
            # '적자 173억원'은 명시적 음수이며 단순 숫자 173과 구분한다.
            if unit in ('조원', '억원', '백만원', '만원', '원') and (re.search(r'적자\s*$', prefix) or re.match(r'\s*적자',suffix)):
                value = -abs(value)
            bases = re.findall(r'연결|별도', prefix)
            period = '누적' if '누적' in prefix else ('분기' if '분기' in prefix else None)
            direction = None
            if unit == '%':
                following = re.match(r'\s*(?:가|의|씩|만큼)?\s*(증가|상승|감소|하락)', suffix)
                preceding = re.search(r'(증가|상승|감소|하락)(?:율|률)?\s*(?:은|는|이|가)?\s*$', prefix)
                word = following[1] if following else preceding[1] if preceding else None
                if word:
                    direction = -1 if word in ('감소', '하락') else 1
                direction = shared_directions.get(start+match.start(), direction)
            result.append({'quantity':match[0], 'value':value, 'unit':unit,
                           'metrics':list(dict.fromkeys(assigned[i])), 'year':year,
                           'quarter':int(next(x for x in quarters[-1] if x)) if quarters else None,
                           'basis':bases[-1] if bases else None, 'period':period,
                           'direction':direction})
    return result


def table_share_quantities(text):
    """DART 세로 표의 매출 비중 열. 인접한 금액 다음의 비율만 허용한다."""
    pattern = re.compile(r'(?m)^(?:매출액|매출)\s*비중\s*\n'
                         r'(?:(?!.*(?:증감|전년|영업이익))[^\n]*\n){0,5}?'
                         r'\s*' + NUMBER + r'\s*\n\s*(' + NUMBER + r')\s*%\s*$', re.M)
    return [decimal_value(m[1]) for m in pattern.finditer(text)]
