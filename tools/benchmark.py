"""Repeatable API and browser performance evidence against 10,000 isolated events."""
import json
import logging
import platform
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import expect, sync_playwright
from sqlalchemy import insert
from werkzeug.serving import make_server
from werkzeug.security import generate_password_hash
from calendar_app import create_app
from calendar_app.models import Event, User
from calendar_app.services.validation import now

logging.getLogger('werkzeug').setLevel(logging.ERROR)


def main():
    with tempfile.TemporaryDirectory() as directory:
        app = create_app({'TESTING': True, 'SECRET_KEY': 'performance-test-only',
            'DATABASE_PATH': str(Path(directory) / 'performance.sqlite3')})
        assert app.test_cli_runner().invoke(args=['init-db']).exit_code == 0
        stamp = now()
        with app.extensions['db_factory'].begin() as db:
            db.add(User(id=1, email_normalized='benchmark@example.com', display_name='效能驗收',
                password_hash=generate_password_hash('benchmark-password-123'), created_at=stamp, updated_at=stamp))
            db.flush()
            rows = []
            for index in range(10000):
                # 200 in the displayed 42 days, the other 9,800 outside the range.
                date = '2026-12-10' if index < 200 else '2025-12-10'
                rows.append(dict(user_id=1, title=f'行程 {index:05d}', all_day=1, start_date=date,
                    end_date=date[:8] + '11', description='', location='', color='blue', version=1,
                    created_at=stamp, updated_at=stamp))
            db.execute(insert(Event), rows)
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(user_id=1, auth_version=1, issued_at=time.time())
        query = '/api/v1/events?start=2026-11-30&end=2027-01-11&per_page=200'
        for _ in range(100):
            assert client.get(query).status_code == 200
        durations = []
        for _ in range(150):
            start = time.perf_counter()
            response = client.get(query)
            assert response.status_code == 200 and len(response.json['data']) == 200
            durations.append((time.perf_counter() - start) * 1000)
        report = dict(python=platform.python_version(), system=platform.platform(), cpu='Intel Core i7-14700',
            event_count=10000, visible_events=200, range_days=42, warmup_requests=100, measured_requests=150,
            api_p50_ms=round(statistics.median(durations), 2), api_p95_ms=round(sorted(durations)[142], 2),
            api_max_ms=round(max(durations), 2), target_p95_ms=500)
        server = make_server('127.0.0.1', 0, app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={'width': 1440, 'height': 1000})
                page.goto(base + '/login')
                page.locator('#email').fill('benchmark@example.com')
                page.locator('#password').fill('benchmark-password-123')
                page.get_by_role('button', name='登入行事曆').click()
                expect(page.locator('.calendar-context')).to_be_visible()
                cdp = page.context.new_cdp_session(page)
                cdp.send('Network.clearBrowserCache')
                cold_start = time.perf_counter()
                page.goto(base + '/calendar?view=month&date=2026-12-10')
                expect(page.locator('.calendar-context')).to_contain_text('200 筆行程')
                report['month_browser_cold_cache_load_ms'] = round((time.perf_counter() - cold_start) * 1000, 2)
                samples = []
                for _ in range(5):
                    start = time.perf_counter()
                    page.reload()
                    expect(page.locator('.calendar-context')).to_contain_text('200 筆行程')
                    samples.append(round((time.perf_counter() - start) * 1000, 2))
                report['month_browser_load_samples_ms'] = samples
                report['month_browser_load_median_ms'] = statistics.median(samples)
                report['browser'] = 'Chromium 143 / Playwright 1.57.0'
                browser.close()
        finally:
            server.shutdown(); app.extensions['engine'].dispose()
        path = Path(__file__).resolve().parents[1] / 'docs/evidence/performance-results.json'
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps(report, ensure_ascii=True, indent=2))
        assert report['api_p95_ms'] < 500
        assert report['month_browser_load_median_ms'] < 2000


if __name__ == '__main__':
    main()
