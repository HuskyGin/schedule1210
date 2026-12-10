Vue.createApp({
  data: () => ({paused: window.matchMedia('(prefers-reduced-motion: reduce)').matches, busy: false, error: ''}),
  methods: {
    async logout() {
      this.busy = true;
      try {await CalendarAPI.logout();} catch (error) {this.error = error.userMessage;} finally {this.busy = false;}
    }
  }
}).mount('#home-app');
