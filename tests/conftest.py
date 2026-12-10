import pytest
from calendar_app import create_app


@pytest.fixture
def app(tmp_path):
    app = create_app({'TESTING': True, 'SECRET_KEY': 'test-only-not-for-deployment',
        'DATABASE_PATH': str(tmp_path / 'test.sqlite3'), 'SQLITE_BUSY_TIMEOUT': 30,
        'RATE_LIMIT_ENABLED': False})
    result = app.test_cli_runner().invoke(args=['init-db'])
    assert result.exit_code == 0, result.output
    yield app
    app.extensions['engine'].dispose()


@pytest.fixture
def client(app):
    return app.test_client()


def csrf(client):
    return {'X-CSRFToken': client.get('/api/v1/csrf-tokens').json['data']['token']}


def register(client, email='test@example.com'):
    return client.post('/api/v1/users', json={'email': email, 'display_name': '測試者',
        'password': '測試密碼 twelve 123', 'password_confirmation': '測試密碼 twelve 123'}, headers=csrf(client))


def login(client, email='test@example.com'):
    return client.post('/api/v1/sessions', json={'email': email, 'password': '測試密碼 twelve 123'}, headers=csrf(client))


@pytest.fixture
def signed(client):
    assert register(client).status_code == 201
    assert login(client).status_code == 201
    return client


@pytest.fixture
def event_payload():
    return {'title': '讀書與規劃', 'all_day': False, 'start_at': '2026-12-10T09:00:00+08:00',
        'end_at': '2026-12-10T10:00:00+08:00'}
