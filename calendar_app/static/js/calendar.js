/* Calendar dates are UTC-neutral date arithmetic; instants display in Asia/Taipei. */
(() => {
  const pad = value => String(value).padStart(2, '0');
  const dateKey = date => date.getUTCFullYear().toString().padStart(4, '0') + '-' + pad(date.getUTCMonth() + 1) + '-' + pad(date.getUTCDate());
  const parseDay = key => new Date(key + 'T00:00:00Z');
  const addDays = (key, count) => {const date = parseDay(key); date.setUTCDate(date.getUTCDate() + count); return dateKey(date);};
  const monthStart = key => key.slice(0, 7) + '-01';
  const addMonths = (key, count) => {const date = parseDay(monthStart(key)); date.setUTCMonth(date.getUTCMonth() + count); return dateKey(date);};
  const weekStart = key => addDays(key, -((parseDay(key).getUTCDay() + 6) % 7));
  const daysBetween = (start, end) => Math.round((parseDay(end) - parseDay(start)) / 86400000);
  const dayList = (start, count) => Array.from({length: count}, (_, index) => addDays(start, index));
  const localInput = instant => {
    const date = new Date(new Date(instant).getTime() + 8 * 3600000);
    return dateKey(date) + 'T' + pad(date.getUTCHours()) + ':' + pad(date.getUTCMinutes());
  };
  const currentDay = () => localInput(new Date().toISOString()).slice(0, 10);
  const validDate = key => /^\d{4}-\d{2}-\d{2}$/.test(key || '') && !Number.isNaN(parseDay(key).getTime()) && dateKey(parseDay(key)) === key && key >= '0002-02-01' && key <= '9998-11-30';
  const params = new URLSearchParams(location.search);
  const views = {month: '月', week: '週', day: '日', agenda: '議程'};
  const initialView = Object.hasOwn(views, params.get('view')) ? params.get('view') : (innerWidth < 768 ? 'agenda' : 'week');
  let controller, searchTimer, clockTimer, modal, modalElement, returnFocus, snapshot = '', allowHide = false;
  let requestId = 0, editorRequestId = 0;

  Vue.createApp({
    data: () => ({
      view: initialView, views, selectedDate: validDate(params.get('date')) ? params.get('date') : currentDay(),
      miniDate: validDate(params.get('date')) ? params.get('date') : currentDay(),
      agendaSpan: ['month', 'week', 'day'].includes(params.get('span')) ? params.get('span') : 'month',
      weekdays: ['一', '二', '三', '四', '五', '六', '日'],
      colors: {blue: '晴空藍', purple: '星夜紫', pink: '櫻花粉', green: '森林綠', orange: '暖陽橙'},
      today: currentDay(), nowMinutes: 0, query: '', events: [], status: 'loading', loadingMessage: '正在整理你的行程…',
      error: '', notice: '', csrfFailed: false, logoutBusy: false,
      form: {}, saving: false, editorLoading: false, editorError: '', fieldErrors: {}, conflict: false, editorCsrfFailed: false
    }),
    computed: {
      periodType() {return this.view === 'agenda' ? this.agendaSpan : this.view;},
      range() {
        if (this.periodType === 'month') {
          if (this.view === 'month') {const start = weekStart(monthStart(this.selectedDate)); return {start, end: addDays(start, 42)};}
          return {start: monthStart(this.selectedDate), end: addMonths(this.selectedDate, 1)};
        }
        const start = this.periodType === 'week' ? weekStart(this.selectedDate) : this.selectedDate;
        return {start, end: addDays(start, this.periodType === 'week' ? 7 : 1)};
      },
      visibleDays() {return dayList(this.range.start, daysBetween(this.range.start, this.range.end));},
      miniDays() {return dayList(weekStart(monthStart(this.miniDate)), 42);},
      gridColumns() {return {gridTemplateColumns: '60px repeat(' + this.visibleDays.length + ', minmax(0, 1fr))'};},
      periodLabel() {
        if (this.periodType === 'month') return this.monthLabel(this.selectedDate);
        if (this.periodType === 'day') return this.selectedDate.replace(/-/g, ' / ');
        return this.range.start.replace(/-/g, ' / ') + ' – ' + addDays(this.range.end, -1).slice(5).replace('-', ' / ');
      },
      agendaGroups() {return this.visibleDays.map(day => ({day, events: this.eventsOn(day)})).filter(group => group.events.length);}
    },
    watch: {
      'form.all_day'(value, old) {
        if (old === undefined || this.editorLoading) return;
        if (value) {
          this.form.start = this.form.start.slice(0, 10);
          this.form.end = this.form.end.slice(0, 10);
        } else {
          this.form.start = this.form.start.slice(0, 10) + 'T09:00';
          this.form.end = this.form.end.slice(0, 10) + 'T09:30';
        }
      }
    },
    methods: {
      monthLabel(key) {return Number(key.slice(0, 4)) + ' 年 ' + Number(key.slice(5, 7)) + ' 月';},
      weekday(key) {return this.weekdays[(parseDay(key).getUTCDay() + 6) % 7];},
      minutesLabel(minutes) {return pad(Math.floor(minutes / 60)) + ':' + pad(minutes % 60);},
      localTimestamp(instant) {return instant ? localInput(instant).replace('T', ' ') : '';},
      eventLabel(event) {
        return event.title + '，' + (event.all_day ? event.start_date + ' 至 ' + addDays(event.end_date, -1) + ' 全天' : this.localTimestamp(event.start_at) + ' 至 ' + this.localTimestamp(event.end_at)) + '，' + this.colors[event.color];
      },
      eventsOn(day) {
        const start = new Date(day + 'T00:00:00+08:00').getTime(), end = start + 86400000;
        return this.events.filter(event => event.all_day ? event.start_date <= day && event.end_date > day : new Date(event.start_at).getTime() < end && new Date(event.end_at).getTime() > start);
      },
      timeForDay(event, day) {
        const start = localInput(event.start_at), end = localInput(event.end_at);
        return (start.slice(0, 10) < day ? '00:00' : start.slice(11)) + '–' + (end.slice(0, 10) > day ? '24:00' : end.slice(11));
      },
      positionedEvents(day) {
        const midnight = new Date(day + 'T00:00:00+08:00').getTime();
        const segments = this.eventsOn(day).filter(event => !event.all_day).map(event => ({event,
          start: Math.max(0, (new Date(event.start_at).getTime() - midnight) / 60000),
          end: Math.min(1440, (new Date(event.end_at).getTime() - midnight) / 60000)
        })).sort((a, b) => a.start - b.start || b.end - a.end || a.event.id - b.event.id);
        const groups = []; let group, groupEnd = -1;
        for (const segment of segments) {
          if (!group || segment.start >= groupEnd) {group = []; groups.push(group); groupEnd = segment.end;}
          group.push(segment); groupEnd = Math.max(groupEnd, segment.end);
        }
        for (const items of groups) {
          const ends = [];
          for (const segment of items) {
            let col = ends.findIndex(end => end <= segment.start);
            if (col < 0) col = ends.length;
            ends[col] = segment.end; segment.column = col;
          }
          for (const segment of items) {
            segment.style = {top: segment.start + 'px', height: Math.max(16, segment.end - segment.start) + 'px',
              left: 'calc(' + segment.column * 100 / ends.length + '% + 3px)', width: 'calc(' + 100 / ends.length + '% - 6px)'};
            segment.label = this.timeForDay(segment.event, day);
          }
        }
        return segments;
      },
      writeURL() {
        const next = new URLSearchParams({view: this.view, date: this.selectedDate});
        if (this.view === 'agenda') next.set('span', this.agendaSpan);
        history.replaceState(null, '', '/calendar?' + next);
      },
      async changed() {
        this.miniDate = this.selectedDate; this.notice = ''; this.writeURL();
        await this.loadEvents(); await this.$nextTick(); this.scrollTime();
      },
      selectDate(day) {if (validDate(day)) {this.selectedDate = day; this.changed(); this.closeSidebar();}},
      selectDayView(day) {this.selectedDate = day; this.setView('day');},
      moveMini(count) {const next = addMonths(this.miniDate, count); if (validDate(next)) this.miniDate = next;},
      navigate(direction) {
        const next = this.periodType === 'month' ? addMonths(this.selectedDate, direction) : addDays(this.selectedDate, direction * (this.periodType === 'week' ? 7 : 1));
        if (validDate(next)) {this.selectedDate = next; this.changed();}
      },
      goToday() {this.selectedDate = currentDay(); this.changed();},
      setView(view) {
        if (view === 'agenda' && this.view !== 'agenda') this.agendaSpan = this.view;
        this.view = view; this.changed();
      },
      showDayAgenda(day) {this.selectedDate = day; this.agendaSpan = 'day'; this.view = 'agenda'; this.changed();},
      scheduleSearch() {clearTimeout(searchTimer); if (controller) controller.abort(); requestId++; this.status = 'loading'; searchTimer = setTimeout(() => this.loadEvents(), 300);},
      clearSearch() {this.query = ''; this.loadEvents();},
      async loadEvents() {
        clearTimeout(searchTimer);
        if (controller) controller.abort(); controller = new AbortController();
        const signal = controller.signal, current = ++requestId;
        this.status = 'loading'; this.error = ''; this.loadingMessage = '正在整理你的行程…';
        const range = {...this.range}, query = this.query, found = new Map();
        try {
          let page = 1, pages = 1;
          do {
            const response = await CalendarAPI.client.get('/events', {params: {...range, q: query, page, per_page: 200}, signal});
            if (current !== requestId) return;
            for (const event of response.data.data) found.set(event.id, event);
            pages = response.data.meta.total_pages;
            this.loadingMessage = '正在載入行程，第 ' + page + ' / ' + Math.max(pages, 1) + ' 頁…';
            page++;
          } while (page <= pages);
          if (current === requestId) {this.events = [...found.values()]; this.status = 'ready';}
        } catch (error) {
          if (axios.isCancel(error) || current !== requestId) return;
          this.events = []; this.status = 'error'; this.error = error.userMessage + ' 行程尚未完整載入。';
        }
      },
      scrollTime() {if (this.$refs.timeScroll) this.$refs.timeScroll.scrollTop = 8 * 60;},
      closeSidebar() {const sidebar = bootstrap.Offcanvas.getInstance(document.querySelector('#sidebar')); if (sidebar) sidebar.hide();},
      beginEditor() {
        returnFocus = document.activeElement; this.closeSidebar(); this.editorError = ''; this.fieldErrors = {}; this.conflict = false; this.editorCsrfFailed = false; this.notice = '';
      },
      async openNew(day, minutes = null, allDay = false) {
        if (this.saving) return;
        editorRequestId++; this.beginEditor(); this.editorLoading = true;
        day = day || this.selectedDate; minutes = minutes === null ? 9 * 60 : minutes;
        const start = day + 'T' + this.minutesLabel(minutes);
        const endDay = minutes + 30 >= 1440 ? addDays(day, 1) : day;
        this.form = {title: '', all_day: allDay, start: allDay ? day : start,
          end: allDay ? day : endDay + 'T' + this.minutesLabel((minutes + 30) % 1440), location: '', description: '', color: 'blue'};
        await this.$nextTick(); this.editorLoading = false; snapshot = JSON.stringify(this.form); modal.show();
      },
      async openEvent(event) {
        if (this.saving) return;
        this.beginEditor(); const current = ++editorRequestId; this.editorLoading = true;
        // Keep the last known version visible if a detail read fails.
        this.assignEvent(event);
        await this.$nextTick(); snapshot = JSON.stringify(this.form); modal.show();
        try {
          const response = await CalendarAPI.client.get('/events/' + event.id);
          if (current !== editorRequestId) return;
          this.assignEvent(response.data.data); await this.$nextTick(); snapshot = JSON.stringify(this.form);
        } catch (error) {if (current === editorRequestId) this.editorError = error.userMessage;}
        finally {if (current === editorRequestId) {this.editorLoading = false; await this.$nextTick(); document.querySelector('#event-title').focus();}}
      },
      assignEvent(event) {
        this.form = {...event, start: event.all_day ? event.start_date : localInput(event.start_at),
          end: event.all_day ? addDays(event.end_date, -1) : localInput(event.end_at)};
      },
      closeEditor() {if (!this.saving) modal.hide();},
      async reloadVersion() {
        if (confirm('重新讀取會捨棄目前未儲存的修改，確定繼續？')) await this.openEvent(this.form);
      },
      async refreshToken() {
        try {
          await CalendarAPI.refreshToken(); this.csrfFailed = this.editorCsrfFailed = false;
          this.editorError = ''; this.error = ''; this.notice = '安全驗證已更新，請再次送出。';
        } catch (error) {this.editorError = this.error = error.userMessage;}
      },
      async handleEditorError(error) {
        this.editorError = error.userMessage; this.fieldErrors = error.fields || {};
        this.conflict = error.codeName === 'version_conflict'; this.editorCsrfFailed = error.codeName === 'csrf_failed';
        await this.$nextTick(); if (this.$refs.editorError) this.$refs.editorError.focus();
      },
      async saveEvent() {
        if (this.saving || this.editorLoading || this.conflict) return;
        this.editorError = ''; this.fieldErrors = {};
        if (!this.form.start || !this.form.end) {await this.handleEditorError({userMessage: '請填寫完整的開始與結束日期時間。'}); return;}
        this.saving = true;
        const values = {title: this.form.title, all_day: this.form.all_day, location: this.form.location, description: this.form.description, color: this.form.color};
        if (values.all_day) {values.start_date = this.form.start.slice(0, 10); values.end_date = addDays(this.form.end.slice(0, 10), 1);}
        else {values.start_at = this.form.start + ':00+08:00'; values.end_at = this.form.end + ':00+08:00';}
        try {
          if (this.form.id) await CalendarAPI.client.patch('/events/' + this.form.id, values, {headers: {'If-Match': '"event-' + this.form.id + '-v' + this.form.version + '"'}});
          else await CalendarAPI.client.post('/events', values);
          this.saving = false; allowHide = true; modal.hide(); this.notice = '行程已儲存。'; await this.loadEvents();
        } catch (error) {await this.handleEditorError(error);} finally {this.saving = false;}
      },
      async deleteEvent() {
        if (this.saving || !confirm('確定刪除「' + this.form.title + '」？此操作無法復原。')) return;
        this.saving = true;
        try {
          await CalendarAPI.client.delete('/events/' + this.form.id, {headers: {'If-Match': '"event-' + this.form.id + '-v' + this.form.version + '"'}});
          this.saving = false; allowHide = true; modal.hide(); this.notice = '行程已刪除。'; await this.loadEvents();
        } catch (error) {await this.handleEditorError(error);} finally {this.saving = false;}
      },
      async logout() {
        this.logoutBusy = true;
        try {await CalendarAPI.logout();} catch (error) {this.error = error.userMessage; this.csrfFailed = error.codeName === 'csrf_failed';} finally {this.logoutBusy = false;}
      }
    },
    async mounted() {
      modalElement = document.querySelector('#event-modal'); modal = new bootstrap.Modal(modalElement);
      modalElement.addEventListener('shown.bs.modal', () => document.querySelector('#event-title').focus());
      modalElement.addEventListener('hide.bs.modal', event => {
        if (this.saving) {event.preventDefault(); return;}
        if (!allowHide && JSON.stringify(this.form) !== snapshot && !confirm('有尚未儲存的修改，確定捨棄？')) {event.preventDefault(); return;}
        editorRequestId++; this.editorLoading = false; allowHide = false;
      });
      modalElement.addEventListener('hidden.bs.modal', () => {
        if (returnFocus && returnFocus.isConnected) {
          if (returnFocus.closest('#sidebar') && innerWidth < 1200) document.querySelector('[data-bs-target="#sidebar"]').focus();
          else returnFocus.focus();
        }
      });
      const updateClock = () => {this.today = currentDay(); const parts = localInput(new Date().toISOString()).slice(11).split(':'); this.nowMinutes = Number(parts[0]) * 60 + Number(parts[1]);};
      updateClock(); clockTimer = setInterval(updateClock, 30000);
      window.addEventListener('beforeunload', event => {if (modalElement.classList.contains('show') && JSON.stringify(this.form) !== snapshot) {event.preventDefault(); event.returnValue = '';}});
      this.writeURL(); await this.loadEvents(); await this.$nextTick(); this.scrollTime();
    },
    beforeUnmount() {clearTimeout(searchTimer); clearInterval(clockTimer); if (controller) controller.abort();}
  }).mount('#calendar-app');
})();
