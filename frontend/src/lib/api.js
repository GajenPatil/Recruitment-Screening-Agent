const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8000/api/v1';
const API_TIMEOUT_MS = Number(import.meta.env.VITE_API_TIMEOUT_MS ?? 60_000);
let refreshRequest;
export class ApiError extends Error {
    status;
    constructor(status, message) {
        super(message);
        this.status = status;
    }
}
async function errorMessage(response) {
    try {
        const payload = await response.json();
        if (typeof payload.detail === 'string')
            return payload.detail;
        if (payload.detail && typeof payload.detail.message === 'string')
            return payload.detail.message;
        if (payload.error && typeof payload.error.message === 'string')
            return payload.error.message;
    }
    catch {
        // Some upstream failures do not return JSON.
    }
    return `Request failed (${response.status})`;
}
async function request(path, init) {
    const token = localStorage.getItem('access_token');
    const isForm = init?.body instanceof FormData;
    return fetch(`${API_URL}${path}`, {
        ...init,
        signal: init?.signal ?? AbortSignal.timeout(API_TIMEOUT_MS),
        headers: { ...(!isForm ? { 'Content-Type': 'application/json' } : {}), ...(token ? { Authorization: `Bearer ${token}` } : {}), ...init?.headers },
    });
}

function clearSession() {
    localStorage.removeItem('access_token');
    localStorage.removeItem('refresh_token');
    localStorage.removeItem('user_role');
}

async function refreshSession(refreshToken) {
    if (!refreshRequest) {
        refreshRequest = fetch(`${API_URL}/auth/refresh`, {
            method: 'POST',
            signal: AbortSignal.timeout(API_TIMEOUT_MS),
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ refresh_token: refreshToken }),
        }).then(async response => response.ok ? response.json() : null)
            .finally(() => { refreshRequest = undefined; });
    }
    return refreshRequest;
}
export async function api(path, init) {
    let response;
    try {
        response = await request(path, init);
    }
    catch (error) {
        const timedOut = error?.name === 'TimeoutError';
        throw new ApiError(0, timedOut ? 'The request timed out. Try again.' : 'The server could not be reached. Check your connection.');
    }
    if (response.status === 401 && !path.startsWith('/auth/')) {
        // Renew the access token once, then retry the original request.
        const refreshToken = localStorage.getItem('refresh_token');
        if (refreshToken) {
            const refreshed = await refreshSession(refreshToken);
            if (refreshed) {
                saveTokens(refreshed);
                response = await request(path, init);
            }
            else {
                clearSession();
                window.location.assign('/login');
            }
        }
    }
    if (!response.ok)
        throw new ApiError(response.status, await errorMessage(response));
    return response.json();
}
export function saveTokens(tokens) {
    localStorage.setItem('access_token', tokens.access_token);
    localStorage.setItem('refresh_token', tokens.refresh_token);
    localStorage.setItem('user_role', tokens.role);
}
