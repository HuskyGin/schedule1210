Vue.createApp({
  data: () => ({
    register: document.querySelector('#main').dataset.register === 'true',
    form: {display_name: '', email: '', password: '', password_confirmation: ''},
    showPassword: false, busy: false, errors: {}, error: '', csrfFailed: false,
    notice: new URLSearchParams(location.search).has('registered') ? '註冊成功，請使用新帳號登入。' : (new URLSearchParams(location.search).has('expired') ? '工作階段已逾期，請重新登入。' : '')
  }),
  methods: {
    async refreshToken() {
      try {await CalendarAPI.refreshToken(); this.csrfFailed = false; this.error = ''; this.notice = '安全驗證已更新，請再次送出。';}
      catch (error) {this.error = error.userMessage;}
    },
    async submit() {
      if (this.busy) return;
      this.busy = true; this.error = ''; this.errors = {}; this.csrfFailed = false;
      try {
        if (this.register) {
          await CalendarAPI.client.post('/users', {...this.form});
          this.form.password = this.form.password_confirmation = '';
          location.assign('/login?registered=1');
        } else {
          const response = await CalendarAPI.client.post('/sessions', {email: this.form.email, password: this.form.password});
          CalendarAPI.setToken(response.data.data.csrf_token);
          this.form.password = '';
          location.assign('/calendar');
        }
      } catch (error) {
        this.error = error.userMessage; this.errors = error.fields; this.csrfFailed = error.codeName === 'csrf_failed';
        this.form.password = this.form.password_confirmation = '';
        await this.$nextTick(); this.$refs.errorBox.focus();
      } finally {this.busy = false;}
    }
  }
}).mount('#auth-app');
