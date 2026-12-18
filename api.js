/*
 * FoodBridge API client.
 *
 * All domain data is stored in the Flask/MySQL backend. This adapter keeps
 * cookies, CSRF tokens, JSON envelopes, and error shapes in one place so the
 * existing interface can stay focused on rendering and interactions.
 */
(function () {
  'use strict';

  const DEFAULT_API_BASE = '/api/v1';
  const UNSAFE_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);
  const FALLBACK_MESSAGES = {
    400: 'The request was not valid. Please check the details and try again.',
    401: 'Please sign in again.',
    403: 'You do not have permission to do that.',
    404: 'The FoodBridge backend was not found at this address. Check the API address configuration.',
    409: 'That request conflicts with the current data. Refresh and try again.',
    413: 'That file is too large to upload.',
    415: 'The request format was not accepted by the server.',
    422: 'Please check the highlighted fields and try again.',
    429: 'Too many attempts. Please try again shortly.',
    500: 'The FoodBridge server hit an unexpected error. Please try again.',
    502: 'The FoodBridge server is temporarily unavailable. Please try again shortly.',
    503: 'The FoodBridge server is temporarily unavailable. Please try again shortly.',
    504: 'The FoodBridge server took too long to respond. Please try again.'
  };
  let csrfToken = null;

  class ApiError extends Error {
    constructor(status, code, message, fields) {
      super(message || 'The request could not be completed.');
      this.name = 'ApiError';
      this.status = status || 0;
      this.code = code || 'REQUEST_FAILED';
      this.fields = fields || null;
    }
  }

  function isGitHubPagesHost(hostname) {
    const host = String(hostname || '').toLowerCase();
    return host === 'github.io' || host.endsWith('.github.io');
  }

  function configuredApiBase() {
    const runtime = window.FOODBRIDGE_CONFIG;
    if (runtime && typeof runtime.apiBaseUrl === 'string') {
      const runtimeValue = runtime.apiBaseUrl.trim();
      if (runtimeValue) return runtimeValue;
    }
    const meta = document.querySelector('meta[name="foodbridge-api-base"]');
    return meta && typeof meta.content === 'string' ? meta.content.trim() : '';
  }

  function resolveApiBase() {
    const raw = configuredApiBase();
    const staticPagesHost = isGitHubPagesHost(window.location.hostname);
    if (!raw) {
      if (staticPagesHost) {
        throw new ApiError(
          0,
          'API_NOT_CONFIGURED',
          'The FoodBridge backend address is not configured. Set the foodbridge-api-base meta tag in index.html to the deployed Flask API URL.'
        );
      }
      return DEFAULT_API_BASE;
    }

    let url;
    try {
      url = new URL(raw, window.location.origin);
    } catch (error) {
      throw new ApiError(
        0,
        'API_CONFIG_INVALID',
        'The configured FoodBridge API address is not a valid URL.'
      );
    }
    if (url.protocol !== 'http:' && url.protocol !== 'https:') {
      throw new ApiError(
        0,
        'API_CONFIG_INVALID',
        'The configured FoodBridge API address must use http:// or https://.'
      );
    }
    if (url.username || url.password || url.search || url.hash) {
      throw new ApiError(
        0,
        'API_CONFIG_INVALID',
        'The configured FoodBridge API address must not include credentials, a query string, or a fragment.'
      );
    }
    if (
      window.location.protocol === 'https:' &&
      url.protocol !== 'https:' &&
      !/^(localhost|127\.0\.0\.1|\[::1\])$/i.test(url.hostname)
    ) {
      throw new ApiError(
        0,
        'API_CONFIG_INVALID',
        'The configured FoodBridge API address must use https:// when this page is served over HTTPS.'
      );
    }
    if (
      staticPagesHost &&
      (url.origin === window.location.origin || isGitHubPagesHost(url.hostname))
    ) {
      throw new ApiError(
        0,
        'API_CONFIG_INVALID',
        'The configured FoodBridge API address must point to the deployed Flask backend, not the GitHub Pages static site.'
      );
    }
    let pathname = url.pathname.replace(/\/+$/, '');
    if (!pathname) pathname = DEFAULT_API_BASE;
    return `${url.origin}${pathname}`;
  }

  function networkError() {
    return new ApiError(
      0,
      'NETWORK_ERROR',
      'Could not reach the FoodBridge server. Check your connection and try again.'
    );
  }

  async function safeFetch(url, options) {
    try {
      return await fetch(url, options);
    } catch (error) {
      throw networkError();
    }
  }

  async function parseBody(response) {
    const text = await response.text();
    if (!text) return null;
    try {
      return JSON.parse(text);
    } catch (error) {
      return null;
    }
  }

  function errorFromResponse(response, payload) {
    const error = payload && payload.error ? payload.error : null;
    const apiError = new ApiError(
      response.status,
      error && error.code
        ? error.code
        : (response.status === 404 && !payload ? 'API_NOT_FOUND' : `HTTP_${response.status}`),
      error && error.message
        ? error.message
        : (FALLBACK_MESSAGES[response.status] || `Request failed (${response.status}).`),
      error && error.fields ? error.fields : null
    );
    const retryAfter = Number(response.headers.get('Retry-After'));
    if (Number.isFinite(retryAfter) && retryAfter > 0) {
      apiError.retryAfter = retryAfter;
    }
    return apiError;
  }

  async function fetchCsrfToken(force) {
    if (csrfToken && !force) return csrfToken;
    const base = resolveApiBase();
    const response = await safeFetch(`${base}/auth/csrf`, {
      credentials: 'include',
      headers: { Accept: 'application/json' }
    });
    const payload = await parseBody(response);
    if (!response.ok) throw errorFromResponse(response, payload);
    csrfToken = payload && payload.csrf_token ? payload.csrf_token : null;
    if (!csrfToken) {
      throw new ApiError(
        500,
        'CSRF_TOKEN_MISSING',
        'The session token could not be prepared.'
      );
    }
    return csrfToken;
  }

  async function request(path, options) {
    const config = options || {};
    const base = resolveApiBase();
    const method = (config.method || 'GET').toUpperCase();
    const headers = Object.assign(
      { Accept: 'application/json' },
      config.headers || {}
    );
    let body = config.body;

    if (config.json !== undefined) {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(config.json);
    } else if (config.formData !== undefined) {
      // Let the browser set multipart/form-data with its boundary.
      body = config.formData;
    }

    if (UNSAFE_METHODS.has(method)) {
      headers['X-CSRFToken'] = await fetchCsrfToken();
    }

    const response = await safeFetch(`${base}${path}`, {
      method,
      headers,
      body,
      credentials: 'include'
    });

    const payload = await parseBody(response);

    if (
      response.status === 400 &&
      payload &&
      payload.error &&
      payload.error.code === 'CSRF_TOKEN_INVALID' &&
      !config.csrfRetried
    ) {
      csrfToken = null;
      await fetchCsrfToken(true);
      return request(path, Object.assign({}, config, { csrfRetried: true }));
    }

    if (!response.ok) throw errorFromResponse(response, payload);

    if (payload && payload.csrf_token) csrfToken = payload.csrf_token;
    return payload;
  }

  function rememberToken(payload) {
    if (payload && payload.csrf_token) csrfToken = payload.csrf_token;
    return payload;
  }

  const auth = {
    me() {
      return request('/auth/me');
    },
    register(payload) {
      return request('/auth/register', { method: 'POST', json: payload });
    },
    login(payload) {
      return request('/auth/login', { method: 'POST', json: payload })
        .then(rememberToken);
    },
    logout() {
      return request('/auth/logout', { method: 'POST' }).then((payload) => {
        csrfToken = null;
        return payload;
      });
    },
    verifyEmail(token) {
      return request('/auth/verify-email', {
        method: 'POST',
        json: { token }
      });
    },
    resendVerification(email) {
      return request('/auth/resend-verification', {
        method: 'POST',
        json: { email }
      });
    },
    forgotPassword(email) {
      return request('/auth/forgot-password', {
        method: 'POST',
        json: { email }
      });
    },
    resetPassword(token, password) {
      return request('/auth/reset-password', {
        method: 'POST',
        json: { token, password }
      });
    },
    csrf() {
      return fetchCsrfToken(true);
    }
  };

  const donations = {
    list() {
      return request('/donations');
    },
    get(id) {
      return request(`/donations/${encodeURIComponent(id)}`);
    },
    create(payload) {
      return request('/donations', { method: 'POST', json: payload });
    },
    update(id, payload) {
      return request(`/donations/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        json: payload
      });
    },
    remove(id) {
      return request(`/donations/${encodeURIComponent(id)}`, {
        method: 'DELETE'
      });
    },
    collect(id) {
      return request(
        `/donations/${encodeURIComponent(id)}/collect`,
        { method: 'POST' }
      );
    },
    uploadImage(id, file) {
      const form = new FormData();
      form.append('image', file);
      return request(`/donations/${encodeURIComponent(id)}/image`, {
        method: 'POST',
        formData: form
      });
    },
    removeImage(id) {
      return request(`/donations/${encodeURIComponent(id)}/image`, {
        method: 'DELETE'
      });
    }
  };

  const requests = {
    list() {
      return request('/requests');
    },
    create(payload) {
      return request('/requests', { method: 'POST', json: payload });
    },
    approve(id) {
      return request(
        `/requests/${encodeURIComponent(id)}/approve`,
        { method: 'POST' }
      );
    },
    reject(id) {
      return request(
        `/requests/${encodeURIComponent(id)}/reject`,
        { method: 'POST' }
      );
    },
    collect(id) {
      return request(
        `/requests/${encodeURIComponent(id)}/collect`,
        { method: 'POST' }
      );
    }
  };

  const ngos = {
    list() {
      return request('/ngos');
    }
  };

  const connections = {
    list() {
      return request('/connections');
    },
    create(ngoId) {
      return request('/connections', {
        method: 'POST',
        json: { ngo_id: ngoId }
      });
    },
    remove(ngoId) {
      return request(`/connections/${encodeURIComponent(ngoId)}`, {
        method: 'DELETE'
      });
    }
  };

  const volunteers = {
    list() {
      return request('/volunteers');
    },
    create(payload) {
      return request('/volunteers', { method: 'POST', json: payload });
    },
    update(id, payload) {
      return request(`/volunteers/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        json: payload
      });
    }
  };

  window.FoodBridgeAPI = {
    ApiError,
    auth,
    donations,
    requests,
    ngos,
    connections,
    volunteers
  };
})();
