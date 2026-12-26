const TOKEN_KEY = 'sitesight_access_token';
const USER_KEY = 'sitesight_session_user';
const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

const sessionListeners = new Set();
let lastSessionNotice = '';
let pendingUserValidation = null;

export class ApiError extends Error {
  constructor(message, { status = 0, detail = null, isNetworkError = false } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.isNetworkError = isNetworkError;
  }
}

export function getDefaultRouteForRole(role) {
  if (role === 'super_admin') return '/admin';
  return role === 'site_engineer' ? '/app/projects' : '/app';
}

function removeStoredAuthKeys() {
  if (typeof window === 'undefined') return;
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(USER_KEY);
  window.sessionStorage.removeItem(TOKEN_KEY);
  window.sessionStorage.removeItem(USER_KEY);
}

function readRawAccessToken() {
  if (typeof window === 'undefined') return null;
  return (
    window.localStorage.getItem(TOKEN_KEY) ||
    window.sessionStorage.getItem(TOKEN_KEY) ||
    null
  );
}

export function parseJwtPayload(token) {
  if (typeof token !== 'string') return null;
  const parts = token.split('.');
  if (parts.length !== 3 || !parts[1]) return null;
  try {
    const base64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
    const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), '=');
    const json = atob(padded);
    const parsed = JSON.parse(json);
    return parsed && typeof parsed === 'object' ? parsed : null;
  } catch {
    return null;
  }
}

export function isJwtTokenUsable(token) {
  const payload = parseJwtPayload(token);
  if (!payload || !payload.sub || typeof payload.exp !== 'number') {
    return false;
  }
  return payload.exp * 1000 > Date.now();
}

function getStorageArea() {
  if (typeof window === 'undefined') return null;
  return window.localStorage.getItem(TOKEN_KEY)
    ? window.localStorage
    : window.sessionStorage;
}

export function getAccessToken() {
  const token = readRawAccessToken();
  if (!token) return null;
  if (!isJwtTokenUsable(token)) {
    removeStoredAuthKeys();
    lastSessionNotice = 'Your session has expired. Please log in again.';
    return null;
  }
  return token;
}

export function getStoredUser() {
  if (typeof window === 'undefined') return null;
  if (!getAccessToken()) return null;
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

export function getSessionNotice() {
  return lastSessionNotice;
}

export function clearSessionNotice() {
  lastSessionNotice = '';
  notifySessionChange();
}

export function setAuthSession(token, user, { rememberMe = true } = {}) {
  if (typeof window === 'undefined') return;
  removeStoredAuthKeys();
  lastSessionNotice = '';

  const storage = rememberMe ? window.localStorage : window.sessionStorage;
  storage.setItem(TOKEN_KEY, token);
  if (user) {
    storage.setItem(USER_KEY, JSON.stringify(user));
  }
  notifySessionChange();
}

export function updateStoredUser(user) {
  if (typeof window === 'undefined') return;
  if (!readRawAccessToken()) return;
  const storage = getStorageArea() || window.localStorage;
  if (user) {
    storage.setItem(USER_KEY, JSON.stringify(user));
  }
  notifySessionChange();
}

export function clearAuthSession(notice = '') {
  if (typeof window === 'undefined') return;
  pendingUserValidation = null;
  removeStoredAuthKeys();
  lastSessionNotice = typeof notice === 'string' ? notice : '';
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
    sessionNotice: lastSessionNotice,
  };
  sessionListeners.forEach((listener) => listener(snapshot));
}

if (typeof window !== 'undefined') {
  window.addEventListener('storage', (event) => {
    if (event.key === null || event.key === TOKEN_KEY || event.key === USER_KEY) {
      notifySessionChange();
    }
  });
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
      clearAuthSession('Your session has expired or is invalid. Please log in again.');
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
  if (pendingUserValidation) {
    return pendingUserValidation;
  }
  pendingUserValidation = apiRequest('/api/auth/me')
    .then((user) => {
      updateStoredUser(user);
      return user;
    })
    .finally(() => {
      pendingUserValidation = null;
    });
  return pendingUserValidation;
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

export async function deleteProjectActivity(projectId, activityId) {
  return apiRequest(`/api/projects/${projectId}/activities/${activityId}`, {
    method: 'DELETE',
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

export async function deleteProjectMilestone(projectId, milestoneId) {
  return apiRequest(`/api/projects/${projectId}/milestones/${milestoneId}`, {
    method: 'DELETE',
  });
}

export async function fetchProjectScheduleComparison(projectId, evaluationDate = null) {
  const params = new URLSearchParams();
  if (evaluationDate) params.set('evaluation_date', evaluationDate);
  const query = params.toString();
  return apiRequest(
    `/api/projects/${projectId}/schedule/comparison${query ? `?${query}` : ''}`
  );
}

export async function uploadProjectScheduleFile(projectId, file) {
  const formData = new FormData();
  formData.append('file', file);
  return apiRequest(`/api/projects/${projectId}/schedule/upload`, {
    method: 'POST',
    body: formData,
  });
}

export async function fetchProjectScheduleUploads(projectId) {
  return apiRequest(`/api/projects/${projectId}/schedule/uploads`);
}

export async function updateScheduleUploadDraft(projectId, uploadId, payload) {
  return apiRequest(`/api/projects/${projectId}/schedule/uploads/${uploadId}`, {
    method: 'PATCH',
    body: payload,
  });
}

export async function approveScheduleUpload(projectId, uploadId, payload) {
  return apiRequest(`/api/projects/${projectId}/schedule/uploads/${uploadId}/approve`, {
    method: 'POST',
    body: payload,
  });
}

export async function rejectScheduleUpload(projectId, uploadId) {
  return apiRequest(`/api/projects/${projectId}/schedule/uploads/${uploadId}/reject`, {
    method: 'POST',
  });
}

export async function compareScheduleVersions(projectId, baseVersionId, targetVersionId) {
  const params = new URLSearchParams();
  params.set('base_version_id', String(baseVersionId));
  params.set('target_version_id', String(targetVersionId));
  return apiRequest(
    `/api/projects/${projectId}/schedule/versions/compare?${params.toString()}`
  );
}

export async function fetchProjectEvidence(projectId, filters = {}) {
  const params = new URLSearchParams();
  if (filters.activityId) params.set('activity_id', String(filters.activityId));
  if (filters.locationVerificationStatus) {
    params.set('location_verification_status', filters.locationVerificationStatus);
  }
  if (filters.reviewStatus) {
    params.set('review_status', filters.reviewStatus);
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

export async function fetchEvidenceReviews(projectId, evidenceId) {
  return apiRequest(`/api/projects/${projectId}/evidence/${evidenceId}/reviews`);
}

export async function reviewEvidence(
  projectId,
  evidenceId,
  { reviewStatus, reviewNotes = '' }
) {
  return apiRequest(`/api/projects/${projectId}/evidence/${evidenceId}/review`, {
    method: 'POST',
    body: {
      review_status: reviewStatus,
      review_notes: reviewNotes || null,
    },
  });
}

export async function reassignEvidenceActivity(
  projectId,
  evidenceId,
  { activityId, notes = '' }
) {
  return apiRequest(
    `/api/projects/${projectId}/evidence/${evidenceId}/reassign-activity`,
    {
      method: 'POST',
      body: {
        activity_id: Number(activityId),
        notes: notes || null,
      },
    }
  );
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
      clearAuthSession('Your session has expired or is invalid. Please log in again.');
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

export async function reviewAiProgressRecord(projectId, activityId, recordId, payload) {
  return apiRequest(
    `/api/projects/${projectId}/activities/${activityId}/progress/${recordId}/review`,
    {
      method: 'POST',
      body: payload,
    }
  );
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

export async function fetchProjectChatConversations(projectId) {
  return apiRequest(`/api/projects/${projectId}/chat/conversations`);
}

export async function createProjectChatConversation(projectId, title = null) {
  return apiRequest(`/api/projects/${projectId}/chat/conversations`, {
    method: 'POST',
    body: title ? { title } : {},
  });
}

export async function fetchProjectChatConversation(projectId, conversationId) {
  return apiRequest(`/api/projects/${projectId}/chat/conversations/${conversationId}`);
}

export async function sendProjectChatMessage(
  projectId,
  conversationId,
  { message, activityId = null, topK = 8 }
) {
  const body = { message, top_k: topK };
  if (activityId) {
    body.activity_id = Number(activityId);
  }
  return apiRequest(
    `/api/projects/${projectId}/chat/conversations/${conversationId}/messages`,
    {
      method: 'POST',
      body,
    }
  );
}

function buildAdminQuery(params = {}) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== null && value !== undefined && value !== '') {
      qs.set(key, String(value));
    }
  });
  const encoded = qs.toString();
  return encoded ? `?${encoded}` : '';
}

export async function fetchAdminOverview() {
  return apiRequest('/api/admin/overview');
}

export async function fetchAdminUsers(params = {}) {
  return apiRequest(`/api/admin/users${buildAdminQuery(params)}`);
}

export async function fetchAdminProjects(params = {}) {
  return apiRequest(`/api/admin/projects${buildAdminQuery(params)}`);
}

export async function fetchAdminProjectDetail(projectId) {
  return apiRequest(`/api/admin/projects/${projectId}`);
}

export async function fetchAdminSchedules(params = {}) {
  return apiRequest(`/api/admin/schedules${buildAdminQuery(params)}`);
}

export async function fetchAdminEvidence(params = {}) {
  return apiRequest(`/api/admin/evidence${buildAdminQuery(params)}`);
}

export async function fetchAdminEvidenceBlob(evidenceId, signal) {
  const token = getAccessToken();
  const headers = token ? { Authorization: `Bearer ${token}` } : {};
  let response;
  try {
    response = await fetch(`${API_BASE}/api/admin/evidence/${evidenceId}/download`, {
      headers,
      signal,
    });
  } catch (err) {
    if (err?.name === 'AbortError') throw err;
    throw new ApiError('Unable to reach backend to load media preview.', {
      status: 0,
      isNetworkError: true,
    });
  }
  if (!response.ok) {
    throw new ApiError(`Failed to load admin media preview (${response.status}).`, {
      status: response.status,
    });
  }
  return response.blob();
}

export async function fetchAdminAnalyses(params = {}) {
  return apiRequest(`/api/admin/analyses${buildAdminQuery(params)}`);
}

export async function fetchAdminProgress(params = {}) {
  return apiRequest(`/api/admin/progress${buildAdminQuery(params)}`);
}

export async function fetchAdminDelays(params = {}) {
  return apiRequest(`/api/admin/delays${buildAdminQuery(params)}`);
}

export async function fetchAdminActivityLogs(params = {}) {
  return apiRequest(`/api/admin/activity-logs${buildAdminQuery(params)}`);
}

export async function fetchNotifications({ unreadOnly = false, limit = 30, offset = 0 } = {}) {
  const params = new URLSearchParams();
  if (unreadOnly) params.set('unread_only', 'true');
  params.set('limit', String(limit));
  params.set('offset', String(offset));
  return apiRequest(`/api/notifications?${params.toString()}`);
}

export async function fetchUnreadNotificationCount() {
  return apiRequest('/api/notifications/unread-count');
}

export async function markNotificationRead(notificationId) {
  return apiRequest(`/api/notifications/${notificationId}/read`, {
    method: 'PATCH',
  });
}

export async function markAllNotificationsRead() {
  return apiRequest('/api/notifications/mark-all-read', {
    method: 'POST',
  });
}
