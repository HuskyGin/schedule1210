import os
import secrets
import sqlite3
from datetime import timedelta
from pathlib import Path

import click
from flask import Flask, jsonify, render_template, request
from flask_wtf import CSRFProtect
from flask_wtf.csrf import CSRFError
from sqlalchemy import create_engine, event
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker
from werkzeug.exceptions import HTTPException

from .errors import AppError


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    app.config.from_mapping(
        DATABASE_PATH=os.environ.get('CALENDAR_DATABASE', str(Path(app.instance_path) / 'calendar.sqlite3')),
        SECRET_KEY=os.environ.get('SECRET_KEY'),
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=os.environ.get('COOKIE_SECURE') == '1',
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8), SESSION_REFRESH_EACH_REQUEST=False,
        MAX_CONTENT_LENGTH=64 * 1024, WTF_CSRF_TIME_LIMIT=8 * 3600,
        TRUSTED_HOSTS=os.environ.get('TRUSTED_HOSTS', 'localhost,127.0.0.1,[::1]').split(','),
        SQLITE_BUSY_TIMEOUT=5000, RATE_LIMIT_ENABLED=True, DEBUG=False,
    )
    if config:
        app.config.update(config)
    if not app.config['SECRET_KEY']:
        key_file = Path(app.instance_path) / 'secret.key'
        try:
            with key_file.open('x', encoding='ascii') as file:
                file.write(secrets.token_hex(32))
        except FileExistsError:
            pass
        app.config['SECRET_KEY'] = key_file.read_text(encoding='ascii').strip()
    engine = create_engine('sqlite:///' + str(Path(app.config['DATABASE_PATH']).resolve()))

    @event.listens_for(engine, 'connect')
    def configure_sqlite(connection, record):
        connection.execute('PRAGMA foreign_keys=ON')
        connection.execute(f"PRAGMA busy_timeout={int(app.config['SQLITE_BUSY_TIMEOUT'])}")

    app.extensions['engine'] = engine
    app.extensions['db_factory'] = sessionmaker(engine, expire_on_commit=False)
    CSRFProtect(app)

    from .controllers import accounts, events, pages
    app.register_blueprint(pages)
    app.register_blueprint(accounts)
    app.register_blueprint(events)

    @app.errorhandler(Exception)
    def handle_error(error):
        status, code, message, details = 500, 'internal_error', '系統暫時無法處理，請稍後再試', None
        if isinstance(error, AppError):
            status, code, message, details = error.status, error.code, error.message, error.details
        elif isinstance(error, CSRFError):
            status, code, message = 403, 'csrf_failed', '安全驗證已失效，請更新驗證後再送出'
        elif isinstance(error, OperationalError) and ('locked' in str(error).lower() or 'busy' in str(error).lower()):
            status, code, message = 503, 'database_busy', '資料庫忙碌中，請稍後再試'
        elif isinstance(error, HTTPException):
            status = error.code
            code = {400: 'bad_request', 404: 'not_found', 405: 'method_not_allowed', 413: 'payload_too_large'}.get(status, 'bad_request')
            message = {400: '請求格式錯誤', 404: '找不到此頁面或資源', 405: '不支援此操作方式', 413: '請求內容過大'}.get(status, '無法處理請求')
        else:
            app.logger.exception('Unhandled application error')
        if request.path.startswith('/api/'):
            body = dict(code=code, message=message)
            if details:
                body['details'] = details
            response = jsonify(error=body)
            response.status_code = status
        else:
            response = app.make_response((render_template('error.html', message=message, status=status), status))
        if status in (429, 503):
            response.headers['Retry-After'] = '60' if status == 429 else '5'
        return response

    @app.after_request
    def security_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'same-origin'
        if request.endpoint != 'static':
            response.headers['Cache-Control'] = 'no-store'
        return response

    register_commands(app)
    return app


def migration_config(app):
    from alembic.config import Config
    root = Path(__file__).resolve().parent.parent
    config = Config(str(root / 'alembic.ini'))
    config.set_main_option('script_location', str(root / 'migrations'))
    config.set_main_option('sqlalchemy.url', 'sqlite:///' + str(Path(app.config['DATABASE_PATH']).resolve()).replace('%', '%%'))
    return config


def check_database(path):
    with sqlite3.connect(f'{path.as_uri()}?mode=ro', uri=True) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok' or db.execute('PRAGMA foreign_key_check').fetchall():
            raise click.ClickException('資料庫完整性檢查失敗')
        try:
            version = db.execute('SELECT version_num FROM alembic_version').fetchone()
        except sqlite3.DatabaseError:
            version = None
        if version != ('0001',):
            raise click.ClickException('備份的遷移版本不相容，預期 0001')


def register_commands(app):
    @app.cli.command('init-db')
    def init_db():
        """Create or upgrade the schema using Alembic (backs up before upgrading)."""
        from alembic import command
        path = Path(app.config['DATABASE_PATH']).resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size:
            target = path.with_name(f'{path.stem}.pre-upgrade-{secrets.token_hex(4)}.sqlite3')
            with sqlite3.connect(path) as src, sqlite3.connect(target) as dest:
                src.backup(dest)
            click.echo(f'升級前備份：{target}')
        command.upgrade(migration_config(app), 'head')
        with sqlite3.connect(path) as db:
            db.execute('PRAGMA journal_mode=WAL')
        click.echo('資料庫已更新至 0001')

    @app.cli.command('backup-db')
    @click.argument('destination', type=click.Path(path_type=Path))
    def backup_db(destination):
        """Create a consistent backup without overwriting an existing file."""
        source = Path(app.config['DATABASE_PATH']).resolve()
        destination = destination.resolve()
        if destination.exists():
            raise click.ClickException('目的檔已存在，請使用新的備份檔名')
        check_database(source)
        destination.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(source) as src, sqlite3.connect(destination) as dest:
            src.backup(dest)
        check_database(destination)
        click.echo(f'備份完成：{destination}')

    @app.cli.command('restore-db')
    @click.argument('backup', type=click.Path(exists=True, path_type=Path))
    @click.option('--service-stopped', is_flag=True, help='Confirm all application processes are stopped.')
    def restore_db(backup, service_stopped):
        """Restore offline; preserve the existing database first."""
        if not service_stopped:
            raise click.ClickException('先停止所有服務程序，再加上 --service-stopped 執行')
        backup = backup.resolve()
        target = Path(app.config['DATABASE_PATH']).resolve()
        if backup == target:
            raise click.ClickException('備份與目標不可相同')
        check_database(backup)
        app.extensions['engine'].dispose()
        if target.exists():
            saved = target.with_name(f'{target.stem}.pre-restore-{secrets.token_hex(4)}.sqlite3')
            with sqlite3.connect(target) as src, sqlite3.connect(saved) as dest:
                src.backup(dest)
            click.echo(f'原資料保存在：{saved}')
        with sqlite3.connect(backup) as src, sqlite3.connect(target) as dest:
            src.backup(dest)
        check_database(target)
        click.echo('還原及完整性檢查完成')
