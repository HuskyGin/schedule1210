from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash
from calendar_app.errors import AppError
from calendar_app.repositories import UserRepository, EventRepository
from .validation import day, email, event_values, fields, invalid, midnight, now, text

_DUMMY_HASH = generate_password_hash('dummy-password-for-timing-only')


class AuthService:
    def __init__(self, factory):
        self.factory = factory

    def register(self, data):
        fields(data, {'display_name', 'email', 'password', 'password_confirmation'})
        name = text(data.get('display_name'), 'display_name', 50, True, True)
        address = email(data.get('email'))
        password = text(data.get('password'), 'password', 128, True)
        if len(password) < 12:
            invalid('password', '密碼至少 12 字')
        if password != data.get('password_confirmation'):
            invalid('password_confirmation', '確認密碼不一致')
        hashed = generate_password_hash(password)
        timestamp = now()
        try:
            with self.factory.begin() as db:
                user = UserRepository(db).add(dict(display_name=name, email_normalized=address,
                    password_hash=hashed, created_at=timestamp, updated_at=timestamp))
                return user.public()
        except IntegrityError:
            raise AppError('email_conflict', '此 Email 已註冊', 409) from None

    def login(self, data):
        fields(data, {'email', 'password'})
        address = email(data.get('email'))
        password = text(data.get('password'), 'password', 128, True)
        with self.factory() as db:
            user = UserRepository(db).by_email(address)
            valid = check_password_hash(user.password_hash if user else _DUMMY_HASH, password)
            if not user or not valid:
                raise AppError('invalid_credentials', 'Email 或密碼不正確', 401)
            return user.public(), user.auth_version

    def current(self, user_id, version):
        with self.factory() as db:
            user = UserRepository(db).by_id(user_id) if type(user_id) is int else None
            if not user or user.auth_version != version:
                raise AppError('authentication_required', '請先登入', 401)
            return user.public()


class EventService:
    def __init__(self, factory):
        self.factory = factory

    @staticmethod
    def owned(repo, user_id, event_id):
        if not 0 < event_id <= 9223372036854775807:
            raise AppError('not_found', '找不到此行程', 404)
        event = repo.get(user_id, event_id)
        if not event:
            raise AppError('not_found', '找不到此行程', 404)
        return event

    def get(self, user_id, event_id):
        with self.factory() as db:
            return self.owned(EventRepository(db), user_id, event_id).public()

    def create(self, user_id, data):
        values = event_values(data)
        timestamp = now()
        with self.factory.begin() as db:
            return EventRepository(db).add(dict(**values, user_id=user_id, version=1,
                created_at=timestamp, updated_at=timestamp)).public()

    def change(self, user_id, event_id, expected, data=None):
        with self.factory.begin() as db:
            repo = EventRepository(db)
            event = self.owned(repo, user_id, event_id)
            if event.version != expected:
                raise AppError('version_conflict', '此行程已被修改，請重新讀取版本後再編輯', 409)
            if data is None:
                count = repo.delete(user_id, event_id, expected)
                result = None
            else:
                values = event_values(data, event.public())
                values.update(version=expected + 1, updated_at=now())
                count = repo.update(user_id, event_id, expected, values)
                result = event.public() | values
            if count != 1:
                raise AppError('version_conflict', '行程已變更，請重新讀取', 409)
            return result

    def list(self, user_id, args):
        fields(args, {'start', 'end', 'q', 'page', 'per_page'})
        start, end = day(args.get('start'), 'start'), day(args.get('end'), 'end')
        if not 0 < (end - start).days <= 62:
            invalid('end', '查詢範圍必須為 1～62 天')
        q = text(args.get('q', ''), 'q', 100, strip=True)
        numbers = {}
        for field, default, limit in (('page', '1', 2147483647), ('per_page', '100', 200)):
            value = args.get(field, default)
            if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or len(value) > 10 or not 1 <= int(value) <= limit:
                invalid(field, f'請輸入 1～{limit} 的整數')
            numbers[field] = int(value)
        with self.factory() as db:
            events, total = EventRepository(db).list(user_id, start.isoformat(), end.isoformat(),
                midnight(start), midnight(end), q, **numbers)
            return [event.public() for event in events], dict(**numbers, total=total,
                total_pages=(total + numbers['per_page'] - 1) // numbers['per_page'])
