import re
import threading
import time
from collections import OrderedDict, deque
from functools import wraps

from flask import Blueprint, current_app, g, jsonify, redirect, render_template, request, session, url_for
from flask_wtf.csrf import generate_csrf

from calendar_app.errors import AppError
from calendar_app.services import AuthService, EventService

pages = Blueprint('pages', __name__)
accounts = Blueprint('accounts', __name__, url_prefix='/api/v1')
events = Blueprint('events', __name__, url_prefix='/api/v1/events')


def auth_service():
    return AuthService(current_app.extensions['db_factory'])


def event_service():
    return EventService(current_app.extensions['db_factory'])


def current_user():
    if time.time() - session.get('issued_at', 0) >= 8 * 3600:
        raise AppError('authentication_required', '工作階段已逾期，請重新登入', 401)
    return auth_service().current(session.get('user_id'), session.get('auth_version'))


def authenticated(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        g.user = current_user()
        return fn(*args, **kwargs)
    return wrapper


def optional_user():
    try:
        return current_user()
    except AppError:
        return None


def payload():
    if not request.is_json:
        raise AppError('bad_request', '請使用 application/json', 400)
    data = request.get_json()
    if not isinstance(data, dict):
        raise AppError('bad_request', '請提供 JSON 物件', 400)
    return data


class RateLimiter:
    def __init__(self):
        self.entries, self.lock = OrderedDict(), threading.Lock()

    def hit(self, key, limit, window):
        if not current_app.config['RATE_LIMIT_ENABLED']:
            return
        with self.lock:
            now = time.monotonic()
            queue = self.entries.pop(key, deque())
            while queue and queue[0] <= now - window:
                queue.popleft()
            self.entries[key] = queue
            if len(self.entries) > 10000:
                self.entries.popitem(last=False)
            if len(queue) >= limit:
                raise AppError('rate_limited', '操作太頻繁，請稍後再試', 429)
            queue.append(now)

    def clear(self, key):
        with self.lock:
            self.entries.pop(key, None)


def limiter():
    # One process is the documented deployment model.
    return current_app.extensions.setdefault('rate_limiter', RateLimiter())


@pages.get('/')
def home():
    return render_template('home.html', user=optional_user())


@pages.get('/login')
@pages.get('/register')
def auth_page():
    if optional_user():
        return redirect(url_for('pages.calendar'))
    return render_template('auth.html', register=request.path == '/register', user=None)


@pages.get('/calendar')
def calendar():
    user = optional_user()
    if not user:
        return redirect('/login')
    return render_template('calendar.html', user=user)


@accounts.get('/csrf-tokens')
def csrf_tokens():
    return jsonify(data={'token': generate_csrf()})


@accounts.post('/users')
def register():
    data = payload()
    limiter().hit(('register', request.remote_addr), 10, 3600)
    user = auth_service().register(data)
    return jsonify(data=user), 201, {'Location': '/api/v1/users/me'}


@accounts.post('/sessions')
def login():
    data = payload()
    address = str(data.get('email', ''))[:254].strip().lower()
    key = ('login', request.remote_addr, address)
    limiter().hit(key, 5, 900)
    user, version = auth_service().login(data)
    limiter().clear(key)
    session.clear()
    g.pop('csrf_token', None)
    session.update(user_id=user['id'], auth_version=version, issued_at=time.time())
    session.permanent = True
    return jsonify(data={'user': user, 'csrf_token': generate_csrf()}), 201, {'Location': '/api/v1/sessions/current'}


@accounts.get('/users/me')
@authenticated
def me():
    return jsonify(data=g.user)


@accounts.get('/sessions/current')
@authenticated
def current_session():
    return jsonify(data={'user': g.user})


@accounts.delete('/sessions/current')
@authenticated
def logout():
    session.clear()
    return '', 204


def single_event(data, status=200):
    headers = {'ETag': f'"event-{data["id"]}-v{data["version"]}"'}
    if status == 201:
        headers['Location'] = f'/api/v1/events/{data["id"]}'
    return jsonify(data=data), status, headers


def expected_version(event_id):
    match = re.fullmatch(r'"event-([1-9][0-9]{0,18})-v([1-9][0-9]{0,18})"', request.headers.get('If-Match', ''))
    if not match or int(match[1]) != event_id:
        raise AppError('invalid_precondition', '請提供此行程的有效 If-Match 版本', 400)
    return int(match[2])


@events.get('')
@authenticated
def list_events():
    if any(len(request.args.getlist(key)) != 1 for key in request.args):
        raise AppError('validation_error', '查詢參數不可重複')
    data, meta = event_service().list(g.user['id'], request.args.to_dict())
    return jsonify(data=data, meta=meta)


@events.post('')
@authenticated
def create_event():
    return single_event(event_service().create(g.user['id'], payload()), 201)


@events.get('/<int:event_id>')
@authenticated
def get_event(event_id):
    return single_event(event_service().get(g.user['id'], event_id))


@events.patch('/<int:event_id>')
@authenticated
def update_event(event_id):
    return single_event(event_service().change(g.user['id'], event_id, expected_version(event_id), payload()))


@events.delete('/<int:event_id>')
@authenticated
def delete_event(event_id):
    event_service().change(g.user['id'], event_id, expected_version(event_id))
    return '', 204
