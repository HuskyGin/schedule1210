"""Real Chromium acceptance checks. Uses isolated data and a temporary local server."""
import json
import logging
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server
from calendar_app import create_app
from calendar_app.models import Event
from calendar_app.services.validation import now

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / 'docs/evidence'
EVIDENCE.mkdir(exist_ok=True)
logging.getLogger('werkzeug').setLevel(logging.ERROR)


def tab_to(page, selector, limit=220):
    for _ in range(limit):
        if page.locator(selector).evaluate('element => element === document.activeElement'):
            return
        page.keyboard.press('Tab')
    raise AssertionError('Keyboard could not reach ' + selector)


def main():
    results = []
    external, errors = [], []
    with tempfile.TemporaryDirectory() as directory:
        app = create_app({'TESTING': True, 'SECRET_KEY': 'browser-test-only', 'RATE_LIMIT_ENABLED': False,
            'DATABASE_PATH': str(Path(directory) / 'browser.sqlite3')})
        assert app.test_cli_runner().invoke(args=['init-db']).exit_code == 0
        server = make_server('127.0.0.1', 0, app, threaded=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch()
                context = browser.new_context(viewport={'width': 1440, 'height': 1000}, timezone_id='America/New_York')
                # Block every external URL while retaining this Flask server.
                def route(request):
                    if request.request.url.startswith(base + '/'):
                        request.continue_()
                    else:
                        external.append(request.request.url)
                        request.abort()
                context.route('**/*', route)
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(base)
                expect(page.get_by_role('heading', level=1)).to_contain_text('把重要的每一天')
                page.get_by_role('button', name='暫停動畫').click()
                expect(page.locator('.hero-art')).to_have_class('hero-art paused')
                page.screenshot(path=str(EVIDENCE / 'home-desktop.png'), full_page=True)
                page.get_by_role('link', name='開始安排我的一天').click()
                page.get_by_label('顯示名稱').fill('晴日測試')
                page.get_by_label('Email', exact=True).fill('browser@example.com')
                page.get_by_label('密碼（12～128 字）', exact=True).fill('A lovely offline day 123')
                page.get_by_label('確認密碼').fill('A lovely offline day 123')
                page.get_by_role('button', name='建立帳號').click()
                expect(page).to_have_url(base + '/login?registered=1')
                page.get_by_label('Email', exact=True).fill('browser@example.com')
                page.get_by_label('密碼', exact=True).fill('A lovely offline day 123')
                page.get_by_role('button', name='登入行事曆').click()
                expect(page.locator('.calendar-context')).to_be_visible()
                page.goto(base + '/calendar?view=week&date=2026-12-10')
                expect(page.locator('.empty-notice')).to_contain_text('這段時間還沒有行程')
                results.append('外網封鎖下首頁動畫、註冊、登入、空行事曆成功')

                page.get_by_role('button', name='新增行程', exact=True).click()
                expect(page.locator('#event-title')).to_be_focused()
                page.get_by_label('行程標題').fill('一起去看星星')
                page.get_by_label('開始', exact=False).fill('2026-12-10T09:00')
                page.get_by_label('結束', exact=False).fill('2026-12-10T10:30')
                page.get_by_label('地點', exact=True).fill('星空書店')
                page.get_by_label('備註').fill('<script>window.xss = true</script>')
                page.get_by_label('星夜紫', exact=True).check()
                page.get_by_role('button', name='儲存行程').click()
                expect(page.locator('#event-modal')).not_to_be_visible()
                expect(page.locator('.timed-event')).to_have_count(1)
                expect(page.locator('.timed-event')).to_contain_text('09:00–10:30')
                page.reload()
                expect(page.locator('.timed-event')).to_have_count(1)
                page.locator('.timed-event').click()
                expect(page.locator('#event-description')).to_have_value('<script>window.xss = true</script>')
                assert page.evaluate('window.xss') is None
                page.get_by_label('行程標題').fill('更新後的星空約定')
                page.get_by_role('button', name='儲存行程').click()
                expect(page.locator('#event-modal')).not_to_be_visible()
                expect(page.locator('.timed-event')).to_contain_text('更新後的星空約定')
                results.append('定時行程建立、重整持久化、修改、文字安全及非台北瀏覽器時區正確')

                # Create overlap, midnight, multi-day, all-day, and >200 entries directly in isolated DB.
                with app.extensions['db_factory'].begin() as db:
                    stamp = now()
                    common = dict(user_id=1, description='', location='', color='blue', version=1, created_at=stamp, updated_at=stamp)
                    for start, end, title in [('09:30', '11:00', '重疊 B'), ('10:00', '12:00', '重疊 C'), ('12:00', '13:00', '相接 D')]:
                        db.add(Event(**common, title=title, all_day=0, start_at=f'2026-12-10T{int(start[:2])-8:02d}:{start[3:]}:00.000000Z', end_at=f'2026-12-10T{int(end[:2])-8:02d}:{end[3:]}:00.000000Z'))
                    db.add(Event(**common, title='跨日午夜結束', all_day=0, start_at='2026-12-10T15:00:00.000000Z', end_at='2026-12-11T16:00:00.000000Z'))
                    db.add(Event(**common, title='三日休假', all_day=1, start_date='2026-12-10', end_date='2026-12-13'))
                    for index in range(250):
                        db.add(Event(**common, title=f'分頁驗收 {index:03d}', all_day=1, start_date='2026-12-11', end_date='2026-12-12'))
                started = time.perf_counter()
                page.reload()
                expect(page.locator('.calendar-context')).to_contain_text('256 筆行程')
                dense_load_ms = (time.perf_counter() - started) * 1000
                # Three overlapping events use separate columns; adjacent D starts a fresh group.
                items = page.locator('.day-column').nth(3).locator('.timed-event')
                assert items.count() == 5
                boxes = items.evaluate_all('(items) => items.map(x => ({title:x.innerText, left:x.style.left, width:x.style.width}))')
                overlapping = [item for item in boxes if '約定' in item['title'] or '重疊' in item['title']]
                assert len({item['left'] for item in overlapping}) == 3
                assert all('33.3333%' in item['width'] for item in overlapping)
                assert '100%' in next(item['width'] for item in boxes if '相接' in item['title'])
                results.append('256 筆完整分頁載入，三筆重疊並排，相接事件獨立群組')
                page.screenshot(path=str(EVIDENCE / 'calendar-desktop.png'), full_page=True)

                # Search, agenda period preservation, six-week month grid, refresh state.
                page.get_by_role('searchbox').fill('分頁驗收')
                expect(page.locator('.calendar-context')).to_contain_text('250 筆行程')
                page.get_by_role('searchbox').fill('不存在的行程')
                expect(page.locator('.empty-notice')).to_contain_text('查無符合')
                page.get_by_role('button', name='清除搜尋').click()
                expect(page.locator('.calendar-context')).to_contain_text('256 筆行程')
                page.get_by_role('button', name='議程', exact=True).click()
                assert 'span=week' in page.url
                expect(page.locator('.agenda-group')).to_have_count(3)
                page.get_by_role('button', name='月', exact=True).click()
                expect(page.locator('.month-cell')).to_have_count(42)
                page.reload()
                expect(page.locator('.month-cell')).to_have_count(42)
                page.get_by_role('button', name='日', exact=True).click()
                expect(page.locator('.day-column')).to_have_count(1)
                results.append('月週日議程切換、月42格、URL重整保留、當期搜尋與清除成功')

                # All-day inclusive UI dates and mode switch.
                page.locator('.all-day-row .month-event').filter(has_text='三日休假').click()
                expect(page.locator('#event-end')).to_have_value('2026-12-12')
                page.get_by_label('全天行程', exact=True).uncheck()
                expect(page.locator('#event-start')).to_have_value('2026-12-10T09:00')
                expect(page.locator('#event-end')).to_have_value('2026-12-12T09:30')
                page.get_by_role('button', name='儲存行程').click()
                expect(page.locator('#event-modal')).not_to_be_visible()
                results.append('全天排他端點轉換與全天切定時成功')

                # Unsaved cancel, Escape and focus restoration.
                page.get_by_role('button', name='新增行程', exact=True).focus()
                page.keyboard.press('Enter')
                expect(page.locator('#event-title')).to_be_focused()
                page.keyboard.type('unsaved')
                page.once('dialog', lambda dialog: dialog.dismiss())
                page.keyboard.press('Escape')
                expect(page.locator('#event-modal')).to_be_visible()
                page.once('dialog', lambda dialog: dialog.accept())
                page.keyboard.press('Escape')
                expect(page.locator('#event-modal')).not_to_be_visible()
                expect(page.get_by_role('button', name='新增行程', exact=True)).to_be_focused()
                results.append('鍵盤新增、標題焦點、Escape、捨棄確認與焦點還原成功')

                # Two tabs hold the same event version. Failed edit preserves entered title.
                page.locator('.timed-event').filter(has_text='更新後的星空約定').click()
                expect(page.locator('#event-title')).to_have_value('更新後的星空約定')
                second = context.new_page()
                second.goto(base + '/calendar?view=day&date=2026-12-10')
                second.locator('.timed-event').filter(has_text='更新後的星空約定').click()
                expect(second.locator('#event-title')).to_have_value('更新後的星空約定')
                page.get_by_label('行程標題').fill('第一頁已更新')
                page.get_by_role('button', name='儲存行程').click()
                expect(page.locator('#event-modal')).not_to_be_visible()
                second.get_by_label('行程標題').fill('第二頁保留的輸入')
                second.get_by_role('button', name='儲存行程').click()
                expect(second.locator('.modal-body .alert-danger')).to_contain_text('重新讀取')
                expect(second.locator('#event-title')).to_have_value('第二頁保留的輸入')
                second.once('dialog', lambda dialog: dialog.accept())
                second.get_by_role('button', name='重新讀取最新版本').click()
                expect(second.locator('#event-title')).to_have_value('第一頁已更新')
                second.once('dialog', lambda dialog: dialog.dismiss())
                second.get_by_role('button', name='刪除行程', exact=True).click()
                expect(second.locator('#event-modal')).to_be_visible()
                second.once('dialog', lambda dialog: dialog.accept())
                second.get_by_role('button', name='刪除行程', exact=True).click()
                expect(second.locator('#event-modal')).not_to_be_visible()
                expect(second.locator('.timed-event').filter(has_text='第一頁已更新')).to_have_count(0)
                second.close()
                results.append('雙分頁版本衝突保留輸入、重新讀取、刪除取消及確認成功')

                # Network failure retains edit; read failure and retry are visible.
                page.locator('.timed-event').filter(has_text='重疊 B').click()
                expect(page.locator('#event-title')).to_have_value('重疊 B')
                page.get_by_label('行程標題').fill('斷線保留')
                context.set_offline(True)
                page.get_by_role('button', name='儲存行程').click()
                expect(page.locator('.modal-body .alert-danger')).to_contain_text('無法連接')
                expect(page.locator('#event-title')).to_have_value('斷線保留')
                context.set_offline(False)
                page.once('dialog', lambda dialog: dialog.accept())
                page.get_by_role('button', name='取消', exact=True).click()
                # Explicit 500 read failure and manual retry.
                page.route('**/api/v1/events?*', lambda route: route.fulfill(status=500, json={'error': {'code': 'internal_error', 'message': '測試失敗狀態'}}))
                page.get_by_role('button', name='下一期間').click()
                expect(page.locator('.status-banner.alert-danger')).to_contain_text('尚未完整載入')
                page.unroute('**/api/v1/events?*')
                page.get_by_role('button', name='重新載入', exact=True).click()
                expect(page.locator('.status-banner.alert-danger')).to_have_count(0)
                results.append('斷線儲存保留輸入、500讀取狀態與手動重試成功')

                # A late response from a previous period must never replace current data.
                page.goto(base + '/calendar?view=day&date=2026-12-20')
                expect(page.locator('.empty-notice')).to_be_visible()
                held_reads = []
                def hold_old_read(route):
                    if 'start=2026-12-21' in route.request.url:
                        held_reads.append(route)
                    else:
                        route.continue_()
                page.route('**/api/v1/events?*', hold_old_read)
                page.get_by_role('button', name='下一期間').click()
                expect(page.locator('.loading-banner')).to_be_visible()
                page.get_by_role('button', name='下一期間').click()
                expect(page.locator('.empty-notice')).to_be_visible()
                assert 'date=2026-12-22' in page.url
                assert len(held_reads) == 1
                held_reads[0].fulfill(json={'data': [{'id': 99999, 'title': '過期資料', 'all_day': True, 'start_date': '2026-12-22', 'end_date': '2026-12-23', 'color': 'blue'}], 'meta': {'total_pages': 1}})
                expect(page.locator('.calendar-context')).to_contain_text('0 筆行程')
                expect(page.locator('.timed-event')).to_have_count(0)
                page.unroute('**/api/v1/events?*', hold_old_read)
                results.append('取消過時讀取且延遲回應不覆蓋新期間')

                # Simulate a write timeout without re-sending the write.
                page.get_by_role('button', name='新增行程', exact=True).click()
                expect(page.locator('#event-title')).to_be_focused()
                page.get_by_label('行程標題').fill('逾時保留輸入')
                held_writes = []
                page.route('**/api/v1/events', lambda route: held_writes.append(route))
                page.evaluate('CalendarAPI.client.defaults.timeout = 50')
                page.get_by_role('button', name='儲存行程').click()
                expect(page.locator('.modal-body .alert-danger')).to_contain_text('結果未確認')
                expect(page.locator('#event-title')).to_have_value('逾時保留輸入')
                assert len(held_writes) == 1
                held_writes[0].abort()
                page.unroute('**/api/v1/events')
                page.evaluate('CalendarAPI.client.defaults.timeout = 10000')
                page.once('dialog', lambda dialog: dialog.accept())
                page.get_by_role('button', name='取消', exact=True).click()
                results.append('寫入逾時保留輸入、提示結果未確認且未自動重送')

                # Responsive checks at all prescribed widths, every view and entry page.
                responsive = []
                for width in (360, 390, 768, 1024, 1440):
                    page.set_viewport_size({'width': width, 'height': 900})
                    for path in ('/', '/calendar?view=month&date=2026-12-10', '/calendar?view=week&date=2026-12-10', '/calendar?view=day&date=2026-12-10', '/calendar?view=agenda&date=2026-12-10'):
                        page.goto(base + path)
                        if path != '/': expect(page.locator('.calendar-context')).to_contain_text('255 筆行程' if 'month' in path or 'week' in path or 'agenda' in path else '5 筆行程')
                        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'Overflow {width} {path}'
                    if width == 390:
                        page.screenshot(path=str(EVIDENCE / 'calendar-mobile.png'))
                        page.get_by_role('button', name='開啟日期導覽').click()
                        page.get_by_role('button', name='新增行程', exact=True).click()
                        expect(page.locator('#event-title')).to_be_focused()
                        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                        page.get_by_role('button', name='取消', exact=True).click()
                    responsive.append(width)
                results.append('五種指定寬度、所有行事曆檢視及首頁無頁面水平溢出；手機側欄與Modal可操作')

                # Reduced motion, anonymous auth pages and keyboard-only account CRUD path.
                anonymous = browser.new_context(viewport={'width': 360, 'height': 800}, reduced_motion='reduce')
                anonymous.route('**/*', route)
                ap = anonymous.new_page()
                ap.goto(base)
                assert ap.locator('.calendar-illustration').evaluate('element => getComputedStyle(element).animationName') == 'none'
                for path in ('/login', '/register'):
                    for width in responsive:
                        ap.set_viewport_size({'width': width, 'height': 900})
                        ap.goto(base + path)
                        assert ap.evaluate('document.documentElement.scrollWidth <= innerWidth')
                results.append('減少動態無持續動畫；登入與註冊五種寬度無水平溢出')

                # Complete the core calendar path using only Tab/Enter and text input.
                page.set_viewport_size({'width': 1440, 'height': 1000})
                page.goto(base + '/calendar?view=day&date=2026-12-20')
                expect(page.locator('.empty-notice')).to_be_visible()
                tab_to(page, '.new-event')
                page.keyboard.press('Enter')
                expect(page.locator('#event-title')).to_be_focused()
                page.keyboard.type('Keyboard event')
                tab_to(page, '#event-modal button[type=submit]')
                page.keyboard.press('Enter')
                expect(page.locator('#event-modal')).not_to_be_visible()
                expect(page.locator('.timed-event')).to_have_count(1)
                tab_to(page, '.view-switch button:nth-child(4)')
                page.keyboard.press('Enter')
                expect(page.locator('.agenda-event')).to_have_count(1)
                tab_to(page, '.agenda-event')
                page.keyboard.press('Enter')
                expect(page.locator('#event-title')).to_be_focused()
                page.keyboard.press('Control+a')
                page.keyboard.type('Keyboard edited')
                tab_to(page, '#event-modal button[type=submit]')
                page.keyboard.press('Enter')
                expect(page.locator('#event-modal')).not_to_be_visible()
                expect(page.locator('.agenda-event')).to_contain_text('Keyboard edited')
                tab_to(page, '.agenda-event')
                page.keyboard.press('Enter')
                expect(page.locator('#event-title')).to_be_focused()
                tab_to(page, '.modal-footer .btn-outline-danger')
                page.once('dialog', lambda dialog: dialog.accept())
                page.keyboard.press('Enter')
                expect(page.locator('#event-modal')).not_to_be_visible()
                expect(page.locator('.agenda-event')).to_have_count(0)
                tab_to(page, '.account button')
                page.keyboard.press('Enter')
                expect(page).to_have_url(base + '/')
                results.append('純鍵盤Tab/Enter完成新增、切換議程、編輯、刪除及登出')
                assert not external, external
                assert not errors, errors
                context.close(); anonymous.close(); browser.close()
                report = {'browser': 'Chromium 143 (Playwright 1.57.0)', 'timezone_test': 'America/New_York',
                    'checks': results, 'responsive_widths': responsive, 'external_requests': external, 'javascript_errors': errors,
                    'dense_256_events_load_ms': round(dense_load_ms, 1)}
                (EVIDENCE / 'browser-results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
                print(json.dumps(report, ensure_ascii=True, indent=2))
        finally:
            server.shutdown(); app.extensions['engine'].dispose()


if __name__ == '__main__':
    main()
