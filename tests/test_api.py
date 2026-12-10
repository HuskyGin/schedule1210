import sqlite3
import time
from pathlib import Path

import pytest
from sqlalchemy import select

from calendar_app import check_database, create_app
from calendar_app.models import Event, User
from calendar_app.repositories import EventRepository
from conftest import csrf, login, register


def create(client, payload):
    response = client.post('/api/v1/events', json=payload, headers=csrf(client))
    assert response.status_code == 201, response.json
    return response


def listing(client, **args):
    return client.get('/api/v1/events', query_string={'start': '2026-12-01', 'end': '2027-01-01'} | args)


def test_accounts_contract_and_passwords(client, app):
    assert client.get('/calendar').headers['Location'] == '/login'
    for endpoint in ('/api/v1/users/me', '/api/v1/sessions/current', '/api/v1/events'):
        assert client.get(endpoint).status_code == 401
    assert client.post('/api/v1/users', json={}).status_code == 403
    result = register(client, ' TEST@Example.COM ')
    assert result.status_code == 201
    assert result.headers['Location'] == '/api/v1/users/me'
    assert result.json['data']['email'] == 'test@example.com'
    assert set(result.json['data']) == {'id', 'display_name', 'email', 'created_at'}
    assert register(client).status_code == 409
    for address in ('test@example.com', 'absent@example.com'):
        result = client.post('/api/v1/sessions', json={'email': address, 'password': 'incorrect'}, headers=csrf(client))
        assert result.status_code == 401
        assert result.json['error']['message'] == 'Email 或密碼不正確'
    old_token = csrf(client)
    result = login(client)
    assert result.status_code == 201
    assert result.json['data']['csrf_token'] != old_token['X-CSRFToken']
    assert 'HttpOnly' in result.headers['Set-Cookie'] and 'SameSite=Lax' in result.headers['Set-Cookie']
    assert client.get('/api/v1/users/me').status_code == 200
    assert client.get('/login').status_code == 302
    assert client.get('/register').status_code == 302
    assert client.delete('/api/v1/sessions/current', headers=old_token).status_code == 403
    with app.extensions['db_factory']() as db:
        user = db.scalar(select(User))
        assert user.password_hash.startswith('scrypt:') and 'twelve' not in user.password_hash
    result = client.delete('/api/v1/sessions/current', headers=csrf(client))
    assert result.status_code == 204 and result.data == b''
    assert client.get('/api/v1/users/me').status_code == 401


@pytest.mark.parametrize('change', [
    {'password_confirmation': 'different'}, {'password': 'short'}, {'display_name': ' '},
    {'email': 'invalid'}, {'display_name': 123}, {'unexpected': True}, {'email': ['array']}
])
def test_registration_validation(client, change):
    payload = {'email': 'test@example.com', 'display_name': '測試', 'password': 'long-enough-password', 'password_confirmation': 'long-enough-password'} | change
    response = client.post('/api/v1/users', json=payload, headers=csrf(client))
    assert response.status_code == 422


def test_expiry_auth_version_tampering(signed, app):
    with signed.session_transaction() as session:
        session['issued_at'] = time.time() - 8 * 3600 - 1
    assert signed.get('/api/v1/users/me').status_code == 401
    assert login(signed).status_code == 201
    with app.extensions['db_factory'].begin() as db:
        db.scalar(select(User)).auth_version += 1
    assert signed.get('/api/v1/users/me').status_code == 401
    signed.set_cookie('session', 'tampered-cookie')
    assert signed.get('/api/v1/users/me').status_code == 401


def test_crud_version_and_mode_switch(signed, event_payload):
    response = create(signed, event_payload)
    data, etag = response.json['data'], response.headers['ETag']
    url = response.headers['Location']
    assert data['start_at'] == '2026-12-10T01:00:00.000000Z'
    assert data['start_date'] is None and data['version'] == 1
    assert data['created_at'] == data['updated_at']
    assert signed.get(url).headers['ETag'] == etag
    assert signed.patch(url, json={'title': 'new'}, headers=csrf(signed)).status_code == 400
    for header in ('*', 'W/' + etag, '"event-999-v1"'):
        assert signed.patch(url, json={}, headers=csrf(signed) | {'If-Match': header}).status_code == 400
    response = signed.patch(url, json={'title': '更新後'}, headers=csrf(signed) | {'If-Match': etag})
    assert response.status_code == 200 and response.json['data']['version'] == 2
    for method in ('patch', 'delete'):
        assert getattr(signed, method)(url, json={}, headers=csrf(signed) | {'If-Match': etag}).status_code == 409
    etag = response.headers['ETag']
    response = signed.patch(url, json={'all_day': True, 'start_date': '2026-12-10', 'end_date': '2026-12-13'}, headers=csrf(signed) | {'If-Match': etag})
    assert response.status_code == 200 and response.json['data']['start_at'] is None
    response = signed.patch(url, json={'all_day': False, 'start_at': event_payload['start_at'], 'end_at': event_payload['end_at']}, headers=csrf(signed) | {'If-Match': response.headers['ETag']})
    assert response.status_code == 200 and response.json['data']['start_date'] is None
    assert signed.delete(url, headers=csrf(signed) | {'If-Match': response.headers['ETag']}).status_code == 204
    assert signed.get(url).status_code == 404


@pytest.mark.parametrize('change', [
    {'title': ' '}, {'title': 'x' * 121}, {'description': 'x' * 4001}, {'description': None},
    {'location': 'x' * 256}, {'color': 'red'}, {'color': []}, {'all_day': 'false'}, {'all_day': 0},
    {'end_at': '2026-12-10T09:00:00+08:00'}, {'start_at': '2026-12-10T09:00:00'},
    {'start_at': '2026-12-10T09:00:00+24:00'}, {'start_at': '2026-12-10T09:00:00+08:99'},
    {'start_at': '2027-02-29T09:00:00+08:00'}, {'user_id': 1}, {'version': 5}, {'title': '\x00'},
    {'start_date': '2026-12-10'}, {'all_day': True}, {'all_day': True, 'start_date': '2027-02-29', 'end_date': '2027-03-01', 'start_at': None, 'end_at': None}
])
def test_invalid_events_never_modify(signed, event_payload, change):
    response = create(signed, event_payload)
    url = response.headers['Location']
    result = signed.patch(url, json=change, headers=csrf(signed) | {'If-Match': response.headers['ETag']})
    assert result.status_code == 422, result.json
    assert signed.get(url).json['data'] == response.json['data']


def test_cross_account_isolation(signed, app, event_payload):
    response = create(signed, event_payload)
    other = app.test_client()
    assert register(other, 'other@example.com').status_code == 201
    assert login(other, 'other@example.com').status_code == 201
    assert listing(other).json['data'] == []
    url = response.headers['Location']
    assert other.get(url).status_code == 404
    for method in ('patch', 'delete'):
        assert getattr(other, method)(url, json={'title': 'hacked'}, headers=csrf(other) | {'If-Match': response.headers['ETag']}).status_code == 404
    assert signed.get(url).json == response.json


def test_half_open_midnight_cross_month_leap_day(signed):
    create(signed, {'title': '跨月', 'all_day': True, 'start_date': '2026-11-30', 'end_date': '2026-12-02'})
    create(signed, {'title': '午夜', 'all_day': False, 'start_at': '2026-12-10T23:00:00+08:00', 'end_at': '2026-12-11T00:00:00+08:00'})
    create(signed, {'title': '閏日', 'all_day': True, 'start_date': '2028-02-29', 'end_date': '2028-03-01'})
    assert len(listing(signed).json['data']) == 2
    assert len(listing(signed, start='2026-11-01', end='2026-12-01').json['data']) == 1
    assert listing(signed, start='2026-12-11', end='2026-12-12').json['data'] == []
    assert len(listing(signed, start='2028-02-29', end='2028-03-01').json['data']) == 1


def test_pagination_literal_search_and_sort(signed, app):
    from calendar_app.services.validation import now
    user_id = signed.get('/api/v1/users/me').json['data']['id']
    with app.extensions['db_factory'].begin() as db:
        for index in range(250):
            EventRepository(db).add(dict(user_id=user_id, title=f'規劃 {index}', description='', location='書房_%' if index == 0 else '', color='blue',
                all_day=1, start_date='2026-12-10', end_date='2026-12-11', version=1, created_at=now(), updated_at=now()))
    first, second = listing(signed, per_page='200'), listing(signed, per_page='200', page='2')
    assert first.json['meta']['total'] == 250 and len(first.json['data']) == 200 and len(second.json['data']) == 50
    assert len({e['id'] for e in first.json['data'] + second.json['data']}) == 250
    assert len(listing(signed, q='_%').json['data']) == 1
    assert listing(signed, q='missing').json['data'] == []
    assert listing(signed, page='4').json['data'] == []
    # All-day at midnight and timed at midnight sort by id when start times tie.
    midnight = create(signed, {'title': 'midnight', 'all_day': False, 'start_at': '2026-12-09T16:00:00Z', 'end_at': '2026-12-09T17:00:00Z'}).json['data']
    create(signed, {'title': 'later-id', 'all_day': True, 'start_date': '2026-12-10', 'end_date': '2026-12-11'})
    assert listing(signed, page='2', per_page='200').json['data'][-2]['id'] == midnight['id']


@pytest.mark.parametrize('args', [
    {'page': '0'}, {'page': '-1'}, {'page': 'abc'}, {'page': '9' * 100}, {'per_page': '201'},
    {'per_page': '0'}, {'start': '2026-02-29'}, {'end': '2027-04-01'}, {'q': 'x' * 101},
    {'end': '2026-12-01'}, {'start': '20261201'}, {'unknown': 'field'}
])
def test_list_validation(signed, args):
    assert listing(signed, **args).status_code == 422


def test_json_errors_headers_and_csrf(signed, event_payload):
    assert signed.post('/api/v1/events', json=event_payload).status_code == 403
    for data in ('{broken', '[]', 'null'):
        result = signed.post('/api/v1/events', data=data, content_type='application/json', headers=csrf(signed))
        assert result.status_code == 400 and 'error' in result.json
    assert signed.post('/api/v1/events', data='plain', headers=csrf(signed)).status_code == 400
    assert signed.get('/api/v1/absent').status_code == 404
    assert signed.get('/api/v1/events/999999999999999999999999').status_code == 404
    assert signed.patch('/api/v1/events/1', json={}, headers=csrf(signed) | {'If-Match': '"event-' + '9' * 5000 + '-v1"'}).status_code == 400
    result = signed.get('/api/v1/users/me')
    assert result.headers['Cache-Control'] == 'no-store'
    assert result.headers['X-Frame-Options'] == 'DENY'
    assert signed.get('/api/v1/events?start=2026-12-01&start=2026-12-02&end=2027-01-01').status_code == 422
    assert signed.post('/api/v1/events', data='x' * 70000, content_type='application/json', headers=csrf(signed)).status_code == 413


def test_rate_limits(app, client):
    app.config['RATE_LIMIT_ENABLED'] = True
    for _ in range(5):
        assert client.post('/api/v1/sessions', json={'email': 'none@example.com', 'password': 'incorrect'}, headers=csrf(client)).status_code == 401
    result = client.post('/api/v1/sessions', json={'email': 'none@example.com', 'password': 'incorrect'}, headers=csrf(client))
    assert result.status_code == 429 and result.headers['Retry-After']
    for index in range(10):
        assert register(client, f'user{index}@example.com').status_code == 201
    assert register(client, 'eleventh@example.com').status_code == 429


def test_lock_timeout_rollback_persistence_backup_restore(signed, app, event_payload, tmp_path, monkeypatch):
    original = create(signed, event_payload)
    path = app.config['DATABASE_PATH']
    with sqlite3.connect(path, isolation_level=None) as lock:
        lock.execute('BEGIN IMMEDIATE')
        result = signed.post('/api/v1/events', json=event_payload, headers=csrf(signed))
        assert result.status_code == 503 and result.json['error']['code'] == 'database_busy'
        assert result.headers['Retry-After'] == '5'
        lock.execute('ROLLBACK')
    real_add = EventRepository.add
    def fail_after_write(self, values):
        real_add(self, values)
        raise RuntimeError('synthetic write failure')
    monkeypatch.setattr(EventRepository, 'add', fail_after_write)
    result = signed.post('/api/v1/events', json=event_payload, headers=csrf(signed))
    assert result.status_code == 500 and result.json['error']['code'] == 'internal_error'
    assert len(listing(signed).json['data']) == 1
    monkeypatch.setattr(EventRepository, 'add', real_add)
    backup = tmp_path / 'backup.sqlite3'
    runner = app.test_cli_runner()
    assert runner.invoke(args=['backup-db', str(backup)]).exit_code == 0
    check_database(backup)
    assert runner.invoke(args=['backup-db', str(backup)]).exit_code != 0
    assert signed.delete(original.headers['Location'], headers=csrf(signed) | {'If-Match': original.headers['ETag']}).status_code == 204
    assert runner.invoke(args=['restore-db', str(backup)]).exit_code != 0
    assert runner.invoke(args=['restore-db', str(backup), '--service-stopped']).exit_code == 0
    restarted = create_app({'TESTING': True, 'SECRET_KEY': 'restart-test', 'DATABASE_PATH': path})
    client = restarted.test_client()
    assert login(client).status_code == 201
    assert len(listing(client).json['data']) == 1
    restarted.extensions['engine'].dispose()


def test_migration_schema_constraints_and_id_reuse(signed, app, event_payload):
    with sqlite3.connect(app.config['DATABASE_PATH']) as db:
        db.execute('PRAGMA foreign_keys=ON')
        assert len(db.execute('PRAGMA table_info(users)').fetchall()) == 7
        assert len(db.execute('PRAGMA table_info(events)').fetchall()) == 14
        indexes = {row[1] for row in db.execute('PRAGMA index_list(events)')}
        assert len(indexes) == 4
        with pytest.raises(sqlite3.IntegrityError):
            db.execute('DELETE FROM users WHERE id=1') if db.execute('SELECT COUNT(*) FROM events').fetchone()[0] else db.execute("UPDATE users SET auth_version=0")
    event = create(signed, event_payload)
    with sqlite3.connect(app.config['DATABASE_PATH']) as db:
        db.execute('PRAGMA foreign_keys=ON')
        for sql in ("UPDATE events SET user_id=99999", "UPDATE events SET all_day=2", "UPDATE events SET start_at=NULL", "UPDATE events SET version=0", "UPDATE events SET start_date='2026-12-10'", "DELETE FROM users"):
            with pytest.raises(sqlite3.IntegrityError):
                db.execute(sql)
    signed.delete(event.headers['Location'], headers=csrf(signed) | {'If-Match': event.headers['ETag']})
    assert create(signed, event_payload).json['data']['id'] > event.json['data']['id']
    assert app.test_cli_runner().invoke(args=['init-db']).exit_code == 0


def test_migration_model_consistency_and_roundtrip(app):
    from alembic import command
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from calendar_app import migration_config
    from calendar_app.models import Base
    with app.extensions['engine'].connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []
    config = migration_config(app)
    command.downgrade(config, 'base')
    command.upgrade(config, 'head')
    with app.extensions['engine'].connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_subsecond_ordering(signed):
    later = create(signed, {'title': 'later', 'all_day': False, 'start_at': '2026-12-10T15:59:59.999999Z', 'end_at': '2026-12-10T16:30:00Z'})
    earlier = create(signed, {'title': 'earlier', 'all_day': False, 'start_at': '2026-12-10T15:59:59.999998Z', 'end_at': '2026-12-10T16:30:00Z'})
    assert [event['id'] for event in listing(signed).json['data']] == [earlier.json['data']['id'], later.json['data']['id']]
