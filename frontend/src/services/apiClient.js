const TOKEN_KEY = 'sitesight_access_token';
const USER_KEY = 'sitesight_session_user';
const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

const sessionListeners = new Set();

export class ApiError extends Error {
  constructor(message, { status = 0, detail = null, isNetworkError = false } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.isNetworkError = isNetworkError;
  }
}

function getStorageArea() {
  if (typeof window === 'undefined') return null;
  return window.localStorage.getItem(TOKEN_KEY)
    ? window.localStorage
    : window.sessionStorage;
}

export function getAccessToken() {
  if (typeof window === 'undefined') return null;
  return (
    window.localStorage.getItem(TOKEN_KEY) ||
    window.sessionStorage.getItem(TOKEN_KEY) ||
    null
  );
}

export function getStoredUser() {
  if (typeof window === 'undefined') return null;
  const raw =
    window.localStorage.getItem(USER_KEY) ||
    window.sessionStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

export function setAuthSession(token, user, { rememberMe = true } = {}) {
  if (typeof window === 'undefined') return;
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(USER_KEY);
  window.sessionStorage.removeItem(TOKEN_KEY);
  window.sessionStorage.removeItem(USER_KEY);

  const storage = rememberMe ? window.localStorage : window.sessionStorage;
  storage.setItem(TOKEN_KEY, token);
  if (user) {
    storage.setItem(USER_KEY, JSON.stringify(user));
  }
  notifySessionChange();
}

export function updateStoredUser(user) {
  if (typeof window === 'undefined') return;
  const storage = getStorageArea() || window.localStorage;
  if (user) {
    storage.setItem(USER_KEY, JSON.stringify(user));
  }
  notifySessionChange();
}

export function clearAuthSession() {
  if (typeof window === 'undefined') return;
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(USER_KEY);
  window.sessionStorage.removeItem(TOKEN_KEY);
  window.sessionStorage.removeItem(USER_KEY);
  notifySessionChange();
}

export function subscribeAuthSession(listener) {
  sessionListeners.add(listener);
  return () => sessionListeners.delete(listener);
}

function notifySessionChange() {
  const snapshot = {
    token: getAccessToken(),
    user: getStoredUser(),
  };
  sessionListeners.forEach((listener) => listener(snapshot));
}

function extractErrorMessage(payload, fallback) {
  if (!payload) return fallback;
  const detail = payload.detail;
  if (typeof detail === 'string' && detail.trim()) {
    return detail;
  }
  if (detail && typeof detail === 'object') {
    if (typeof detail.message === 'string' && detail.message.trim()) {
      return detail.message;
    }
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const first = detail[0];
    if (first && typeof first.msg === 'string') {
      return first.msg;
    }
  }
  return fallback;
}

export async function apiRequest(path, options = {}) {
  const { method = 'GET', body, headers = {}, auth = true } = options;
  const requestHeaders = { ...headers };
  const token = auth ? getAccessToken() : null;
  if (token) {
    requestHeaders.Authorization = `Bearer ${token}`;
  }

  let requestBody = body;
  if (body !== undefined && !(body instanceof FormData)) {
    requestHeaders['Content-Type'] = 'application/json';
    requestBody = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers: requestHeaders,
      body: requestBody,
    });
  } catch {
    throw new ApiError(
      'Unable to reach the SiteSightAI backend service. Check your connection and confirm the API server is running.',
      { status: 0, isNetworkError: true }
    );
  }

  const contentType = response.headers.get('content-type') || '';
  const isJson = contentType.includes('application/json');
  const payload = isJson ? await response.json().catch(() => null) : null;

  if (!response.ok) {
    if (response.status === 401 && auth && token) {
      clearAuthSession();
    }
    const message = extractErrorMessage(
      payload,
      `Request failed with status ${response.status}.`
    );
    throw new ApiError(message, {
      status: response.status,
      detail: payload?.detail ?? null,
    });
  }

  return payload;
}

export async function fetchCurrentUser() {
  const user = await apiRequest('/api/auth/me');
  updateStoredUser(user);
  return user;
}

export async function loginUser({ email, password, rememberMe = true }) {
  const tokenData = await apiRequest('/api/auth/login', {
    method: 'POST',
    auth: false,
    body: { email, password },
  });
  setAuthSession(tokenData.access_token, null, { rememberMe });
  const user = await fetchCurrentUser();
  return { token: tokenData.access_token, user };
}

export async function registerUser({ username, email, password, role }) {
  return apiRequest('/api/auth/register', {
    method: 'POST',
    auth: false,
    body: { username, email, password, role },
  });
}

export async function fetchProjectsForUser(role) {
  if (role === 'site_engineer') {
    return apiRequest('/api/projects/assigned');
  }
  return apiRequest('/api/projects');
}

export async function createProject(payload) {
  return apiRequest('/api/projects', {
    method: 'POST',
    body: payload,
  });
}

export async function updateProject(projectId, payload) {
  return apiRequest(`/api/projects/${projectId}`, {
    method: 'PATCH',
    body: payload,
  });
}

export async function updateProjectLocation(projectId, payload) {
  return apiRequest(`/api/projects/${projectId}/location`, {
    method: 'PATCH',
    body: payload,
  });
}

export async function fetchProjectDetail(projectId) {
  return apiRequest(`/api/projects/${projectId}`);
}

export async function fetchProjectAssignments(projectId) {
  return apiRequest(`/api/projects/${projectId}/assignments`);
}

export async function fetchAvailableSiteEngineers(search = '') {
  const params = new URLSearchParams();
  if (search && search.trim()) params.set('search', search.trim());
  const query = params.toString();
  return apiRequest(`/api/projects/engineers${query ? `?${query}` : ''}`);
}

export async function assignEngineerToProject(projectId, engineerId) {
  return apiRequest(`/api/projects/${projectId}/assignments`, {
    method: 'POST',
    body: { engineer_id: Number(engineerId) },
  });
}

export async function removeEngineerFromProject(projectId, engineerId) {
  return apiRequest(`/api/projects/${projectId}/assignments/${engineerId}`, {
    method: 'DELETE',
  });
}

export async function fetchProjectActivities(projectId) {
  return apiRequest(`/api/projects/${projectId}/activities`);
}

export async function createProjectActivity(projectId, payload) {
  return apiRequest(`/api/projects/${projectId}/activities`, {
    method: 'POST',
    body: payload,
  });
}

export async function updateProjectActivity(projectId, activityId, payload) {
  return apiRequest(`/api/projects/${projectId}/activities/${activityId}`, {
    method: 'PATCH',
    body: payload,
  });
}

export async function fetchProjectMilestones(projectId) {
  return apiRequest(`/api/projects/${projectId}/milestones`);
}

export async function createProjectMilestone(projectId, payload) {
  return apiRequest(`/api/projects/${projectId}/milestones`, {
    method: 'POST',
    body: payload,
  });
}

export async function updateProjectMilestone(projectId, milestoneId, payload) {
  return apiRequest(`/api/projects/${projectId}/milestones/${milestoneId}`, {
    method: 'PATCH',
    body: payload,
  });
}

export async function fetchProjectEvidence(projectId, filters = {}) {
  const params = new URLSearchParams();
  if (filters.activityId) params.set('activity_id', String(filters.activityId));
  if (filters.locationVerificationStatus) {
    params.set('location_verification_status', filters.locationVerificationStatus);
  }
  const query = params.toString();
  return apiRequest(`/api/projects/${projectId}/evidence${query ? `?${query}` : ''}`);
}

export async function uploadGeofencedEvidence(projectId, formData) {
  return apiRequest(`/api/projects/${projectId}/evidence`, {
    method: 'POST',
    body: formData,
  });
}

export async function fetchEvidenceDetail(projectId, evidenceId) {
  return apiRequest(`/api/projects/${projectId}/evidence/${evidenceId}`);
}

export async function fetchEvidenceMediaBlob(projectId, evidenceId, signal) {
  const token = getAccessToken();
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  let response;
  try {
    response = await fetch(
      `${API_BASE}/api/projects/${projectId}/evidence/${evidenceId}/download`,
      { headers, signal }
    );
  } catch (err) {
    if (err?.name === 'AbortError') throw err;
    throw new ApiError('Unable to reach backend to load media preview.', {
      status: 0,
      isNetworkError: true,
    });
  }
  if (!response.ok) {
    if (response.status === 401 && token) {
      clearAuthSession();
    }
    throw new ApiError(`Failed to load media (${response.status}).`, {
      status: response.status,
    });
  }
  return response.blob();
}

export async function fetchProjectAnalysisJobs(projectId, evidenceId = null) {
  const params = new URLSearchParams();
  if (evidenceId) params.set('evidence_id', String(evidenceId));
  const query = params.toString();
  return apiRequest(`/api/projects/${projectId}/analysis-jobs${query ? `?${query}` : ''}`);
}

export async function requestEvidenceAnalysis(projectId, evidenceId, execute = true) {
  const params = new URLSearchParams();
  params.set('execute', execute ? 'true' : 'false');
  return apiRequest(
    `/api/projects/${projectId}/evidence/${evidenceId}/analysis?${params.toString()}`,
    { method: 'POST' }
  );
}

export async function fetchProjectAnalysisResults(projectId, filters = {}) {
  const params = new URLSearchParams();
  if (filters.activityId) params.set('activity_id', String(filters.activityId));
  if (filters.evidenceId) params.set('evidence_id', String(filters.evidenceId));
  if (filters.analysisJobId) params.set('analysis_job_id', String(filters.analysisJobId));
  const query = params.toString();
  return apiRequest(`/api/projects/${projectId}/analysis-results${query ? `?${query}` : ''}`);
}

export async function fetchActivityProgressHistory(projectId, activityId, source = null) {
  const params = new URLSearchParams();
  if (source) params.set('source', source);
  const query = params.toString();
  return apiRequest(
    `/api/projects/${projectId}/activities/${activityId}/progress${query ? `?${query}` : ''}`
  );
}

export async function fetchLatestActivityProgress(projectId, activityId) {
  return apiRequest(`/api/projects/${projectId}/activities/${activityId}/progress/latest`);
}

export async function confirmActivityProgress(projectId, activityId, payload) {
  return apiRequest(`/api/projects/${projectId}/activities/${activityId}/progress/confirm`, {
    method: 'POST',
    body: payload,
  });
}

export async function fetchProjectDelayAssessments(projectId, filters = {}) {
  const params = new URLSearchParams();
  if (filters.activityId) params.set('activity_id', String(filters.activityId));
  if (filters.status) params.set('status', filters.status);
  const query = params.toString();
  return apiRequest(
    `/api/projects/${projectId}/delay-assessments${query ? `?${query}` : ''}`
  );
}

export async function evaluateProjectDelays(projectId, evaluationDate = null) {
  return apiRequest(`/api/projects/${projectId}/delay-assessments/evaluate`, {
    method: 'POST',
    body: evaluationDate ? { evaluation_date: evaluationDate } : {},
  });
}

export async function evaluateActivityDelay(projectId, activityId, evaluationDate = null) {
  return apiRequest(
    `/api/projects/${projectId}/activities/${activityId}/delay-assessment`,
    {
      method: 'POST',
      body: evaluationDate ? { evaluation_date: evaluationDate } : {},
    }
  );
}

export async function fetchDelayExplanation(projectId, assessmentId) {
  return apiRequest(
    `/api/projects/${projectId}/delay-assessments/${assessmentId}/explanation`
  );
}

export async function generateDelayExplanation(
  projectId,
  assessmentId,
  { topK = 5, regenerate = false } = {}
) {
  return apiRequest(
    `/api/projects/${projectId}/delay-assessments/${assessmentId}/explanation`,
    {
      method: 'POST',
      body: { top_k: topK, regenerate },
    }
  );
}
