import re
from datetime import date, datetime, timedelta, timezone
from calendar_app.errors import AppError

TAIPEI = timezone(timedelta(hours=8))
FIELDS = {'title', 'description', 'location', 'color', 'all_day', 'start_at', 'end_at', 'start_date', 'end_date'}


def invalid(field, message):
    raise AppError('validation_error', '欄位驗證失敗', details={field: message})


def fields(data, allowed):
    if not isinstance(data, dict):
        raise AppError('bad_request', '請提供 JSON 物件', 400)
    if data.keys() - allowed:
        invalid(next(iter(data.keys() - allowed)), '不接受此欄位')


def text(value, field, limit, required=False, strip=False):
    if not isinstance(value, str) or '\x00' in value:
        invalid(field, '請輸入有效文字')
    value = value.strip() if strip else value
    if len(value) > limit or (required and not value):
        invalid(field, f'請輸入 {"1～" if required else "0～"}{limit} 字')
    return value


def email(value):
    value = text(value, 'email', 254, True, True).lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', value):
        invalid('email', '請輸入有效的 Email')
    return value


def day(value, field):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        invalid(field, '請使用 YYYY-MM-DD 日期')
    try:
        result = date.fromisoformat(value)
        if not 2 <= result.year <= 9998:
            raise ValueError()
        return result
    except ValueError:
        invalid(field, '日期不合法（支援西元 0002～9998 年）')


def stamp(value, field):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?(Z|[+-]\d{2}:\d{2})', value):
        invalid(field, '請提供帶時區的 ISO 8601 時間')
    try:
        # datetime accepts some non-canonical offsets; explicitly constrain them.
        if value[-1] != 'Z' and (int(value[-5:-3]) > 23 or int(value[-2:]) > 59):
            raise ValueError()
        result = datetime.fromisoformat(value).astimezone(timezone.utc)
        if not 2 <= result.year <= 9998:
            raise ValueError()
        return result.isoformat(timespec='microseconds').replace('+00:00', 'Z')
    except (ValueError, OverflowError):
        invalid(field, '日期時間不合法')


def now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def midnight(value):
    return datetime.combine(value, datetime.min.time(), TAIPEI).astimezone(timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def event_values(data, current=None):
    fields(data, FIELDS)
    values = {key: current[key] for key in FIELDS} if current else dict(description='', location='', color='blue')
    if current and 'all_day' in data and type(data['all_day']) is bool and data['all_day'] != current['all_day']:
        needed = {'start_date', 'end_date'} if data['all_day'] else {'start_at', 'end_at'}
        if not needed <= data.keys():
            invalid('all_day', '切換型態時請提供完整起訖')
        for key in ({'start_at', 'end_at', 'start_date', 'end_date'} - needed):
            values[key] = None
    values.update(data)
    values['title'] = text(values.get('title'), 'title', 120, True, True)
    values['description'] = text(values['description'], 'description', 4000)
    values['location'] = text(values['location'], 'location', 255)
    if not isinstance(values.get('color'), str) or values['color'] not in ('blue', 'purple', 'pink', 'green', 'orange'):
        invalid('color', '請選擇有效顏色')
    if type(values.get('all_day')) is not bool:
        invalid('all_day', '必須是布林值')
    used = ('start_date', 'end_date') if values['all_day'] else ('start_at', 'end_at')
    unused = ('start_at', 'end_at') if values['all_day'] else ('start_date', 'end_date')
    for key in unused:
        if values.get(key) is not None:
            invalid(key, '此型態不可填入此欄位')
        values[key] = None
    for key in used:
        values[key] = day(values.get(key), key).isoformat() if values['all_day'] else stamp(values.get(key), key)
    if values[used[1]] <= values[used[0]]:
        invalid(used[1], '結束必須晚於開始')
    return values
