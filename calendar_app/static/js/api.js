/* Same-origin, no automatic write retries. */
window.CalendarAPI = (() => {
  const client = axios.create({baseURL: '/api/v1', timeout: 10000, headers: {'Content-Type': 'application/json'}});
  let token = document.querySelector('meta[name="csrf-token"]').content;
  client.interceptors.request.use(config => {
    if (!['get', 'head', 'options'].includes((config.method || 'get').toLowerCase())) config.headers['X-CSRFToken'] = token;
    return config;
  });
  client.interceptors.response.use(response => response, error => {
    const body = error.response && error.response.data && error.response.data.error;
    error.codeName = body ? body.code : error.code;
    error.fields = body && body.details || {};
    error.userMessage = body ? body.message : (error.code === 'ECONNABORTED' ? '連線逾時，操作結果未確認；請先重新整理行程再確認，避免重複新增。' : '無法連接服務，請檢查連線後重試。');
    if (error.response && error.response.status === 401 && !(error.config.url === '/sessions' && error.config.method === 'post')) {
      window.location.assign('/login?expired=1');
    }
    return Promise.reject(error);
  });
  return {
    client,
    setToken(value) {token = value;},
    async refreshToken() {const response = await client.get('/csrf-tokens'); token = response.data.data.token;},
    async logout() {await client.delete('/sessions/current'); window.location.assign('/');}
  };
})();
