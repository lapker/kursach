/**
 * API клиент для TileCRM
 * Все запросы к Flask backend (http://localhost:5000)
 */

const API_BASE = '/api';

const api = {
  async request(method, path, body = null) {
    const opts = {
      method,
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
    };
    if (body) opts.body = JSON.stringify(body);
    const res = await fetch(API_BASE + path, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      const err = new Error(data.error || `HTTP ${res.status}`);
      if (data.blocked) err.blocked = true;
      throw err;
    }
    return data;
  },

  get:    (path)        => api.request('GET',    path),
  post:   (path, body)  => api.request('POST',   path, body),
  put:    (path, body)  => api.request('PUT',    path, body),
  delete: (path)        => api.request('DELETE', path),

  // Auth
  login:  (login, password) => api.post('/auth/login', { login, password }),
  logout: ()                => api.post('/auth/logout'),
  me:     ()                => api.get('/auth/me'),

  // Stats
  managerStats: ()  => api.get('/stats/manager'),
  companyStats: ()  => api.get('/stats/company'),

  // Clients
  getClients:    (params = {}) => {
    const q = new URLSearchParams(Object.fromEntries(
      Object.entries(params).filter(([,v]) => v != null && v !== '')
    )).toString();
    return api.get('/clients' + (q ? '?' + q : ''));
  },
  getClient:     (id)          => api.get(`/clients/${id}`),
  createClient:  (data)        => api.post('/clients', data),
  updateClient:  (id, data)    => api.put(`/clients/${id}`, data),
  reassignClient:(id, manager_id) => api.post(`/clients/${id}/reassign`, { manager_id }),

  // Notes
  addNote:    (clientId, note_text) => api.post(`/clients/${clientId}/notes`, { note_text }),
  deleteNote: (noteId)              => api.delete(`/notes/${noteId}`),

  // Sales
  createSale: (data)  => api.post('/sales', data),
  getSale:    (id)    => api.get(`/sales/${id}`),

  // Products
  getProducts: () => api.get('/products'),

  // Managers
  getManagers:    ()           => api.get('/managers'),
  createManager:  (data)       => api.post('/managers', data),
  updateManager:  (id, data)   => api.put(`/managers/${id}`, data),
  toggleManager:  (id, active) => api.post(`/managers/${id}/toggle`, { is_active: active }),

  // References
  getReferences: () => api.get('/references'),
};

window.api = api;
