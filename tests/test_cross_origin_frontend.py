"""Functional checks for the frontend API client deployment configuration.

The Python contract tests protect source markers. This test executes the real
api.js in a Node.js VM with mocked browser globals when Node is available, so
URL configuration, credentialed requests, error mapping, and CSRF retry are
verified behaviorally.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

API_JS = Path(__file__).resolve().parents[1] / "api.js"

NODE_HARNESS = r"""
const assert = require('assert');
const fs = require('fs');
const vm = require('vm');

const apiSource = fs.readFileSync(process.env.API_JS_PATH, 'utf8');
let checks = 0;

function jsonResponse(status, body, headers) {
  const text = body === null || body === undefined
    ? ''
    : (typeof body === 'string' ? body : JSON.stringify(body));
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: {
      get(name) {
        const wanted = String(name).toLowerCase();
        for (const [key, value] of Object.entries(headers || {})) {
          if (key.toLowerCase() === wanted) return String(value);
        }
        return null;
      }
    },
    async text() { return text; }
  };
}

function createApi(options) {
  const calls = [];
  const fetchImpl = options.fetchImpl || (async () => {
    throw new Error('Unexpected fetch call');
  });
  const context = {
    window: { location: options.location },
    document: {
      querySelector(selector) {
        return selector === 'meta[name="foodbridge-api-base"]'
          ? { content: options.meta || '' }
          : null;
      }
    },
    fetch: async (url, requestOptions) => {
      calls.push({ url, options: requestOptions });
      return fetchImpl(url, requestOptions, calls.length);
    },
    FormData: class FormData { append() {} },
    URL,
    console
  };
  if (options.runtime !== undefined) {
    context.window.FOODBRIDGE_CONFIG = options.runtime;
  }
  vm.createContext(context);
  vm.runInContext(apiSource, context);
  return { api: context.window.FoodBridgeAPI, calls };
}

const GITHUB_PAGES = {
  origin: 'https://vamsi023-ui.github.io',
  protocol: 'https:',
  hostname: 'vamsi023-ui.github.io',
  pathname: '/foodbridgeapp/',
  search: '',
  hash: ''
};

const LOCAL_FLASK = {
  origin: 'http://127.0.0.1:5000',
  protocol: 'http:',
  hostname: '127.0.0.1',
  pathname: '/',
  search: '',
  hash: ''
};

async function rejection(promise) {
  let result = null;
  try {
    await promise;
  } catch (error) {
    result = error;
  }
  assert(result, 'Expected the API call to reject');
  return result;
}

async function run(name, fn) {
  await fn();
  checks += 1;
}

async function main() {
  await run('unconfigured GitHub Pages fails clearly before any request', async () => {
    const ctx = createApi({ location: GITHUB_PAGES, meta: '' });
    const error = await rejection(ctx.api.auth.csrf());
    assert.strictEqual(error.name, 'ApiError');
    assert.strictEqual(error.code, 'API_NOT_CONFIGURED');
    assert(/not configured/i.test(error.message));
    assert.strictEqual(ctx.calls.length, 0);
  });

  for (const bad of [
    ['relative base', '/api/v1', GITHUB_PAGES],
    ['same GitHub Pages origin', 'https://vamsi023-ui.github.io/foodbridgeapp', GITHUB_PAGES],
    ['another GitHub Pages host', 'https://someone.github.io/api/v1', GITHUB_PAGES],
    ['insecure backend from HTTPS page', 'http://api.example.net/api/v1', GITHUB_PAGES],
    ['embedded credentials', 'https://user:pass@api.example.net', GITHUB_PAGES],
    ['query string', 'https://api.example.net/api/v1?x=1', GITHUB_PAGES],
    ['unsupported scheme', 'ftp://api.example.net', GITHUB_PAGES]
  ]) {
    await run(`rejects invalid API base: ${bad[0]}`, async () => {
      const ctx = createApi({ location: bad[2], meta: bad[1] });
      const error = await rejection(ctx.api.donations.list());
      assert.strictEqual(error.code, 'API_CONFIG_INVALID');
      assert.strictEqual(ctx.calls.length, 0);
    });
  }

  await run('rejects a GitHub Pages API base from runtime config too', async () => {
    const ctx = createApi({
      location: GITHUB_PAGES,
      meta: 'https://api.example.net',
      runtime: { apiBaseUrl: 'https://vamsi023-ui.github.io/api/v1' }
    });
    const error = await rejection(ctx.api.donations.list());
    assert.strictEqual(error.code, 'API_CONFIG_INVALID');
    assert.strictEqual(ctx.calls.length, 0);
  });

  await run('GitHub Pages uses configured backend with credentialed requests and rotated CSRF', async () => {
    const ctx = createApi({
      location: GITHUB_PAGES,
      meta: 'https://api.example.net',
      fetchImpl: async (url, options) => {
        if (url === 'https://api.example.net/api/v1/auth/csrf') {
          return jsonResponse(200, { ok: true, csrf_token: 'token-1' });
        }
        if (url === 'https://api.example.net/api/v1/auth/login' && options.method === 'POST') {
          return jsonResponse(200, {
            ok: true,
            user: { full_name: 'Asha Rao', email: 'asha@example.com' },
            csrf_token: 'token-2'
          });
        }
        if (url === 'https://api.example.net/api/v1/donations' && options.method === 'POST') {
          return jsonResponse(201, { ok: true, donation: { id: 1 } });
        }
        throw new Error(`Unexpected request: ${options.method} ${url}`);
      }
    });

    const payload = { email: 'asha@example.com', password: 'longpassword1' };
    const login = await ctx.api.auth.login(payload);
    assert.strictEqual(login.user.full_name, 'Asha Rao');
    assert.strictEqual(ctx.calls.length, 2);

    const [csrfCall, loginCall] = ctx.calls;
    assert.strictEqual(csrfCall.url, 'https://api.example.net/api/v1/auth/csrf');
    assert.strictEqual(csrfCall.options.credentials, 'include');
    assert.strictEqual(loginCall.url, 'https://api.example.net/api/v1/auth/login');
    assert.strictEqual(loginCall.options.method, 'POST');
    assert.strictEqual(loginCall.options.credentials, 'include');
    assert.strictEqual(loginCall.options.headers.Accept, 'application/json');
    assert.strictEqual(loginCall.options.headers['Content-Type'], 'application/json');
    assert.strictEqual(loginCall.options.headers['X-CSRFToken'], 'token-1');
    assert.deepStrictEqual(JSON.parse(loginCall.options.body), payload);

    await ctx.api.donations.create({ title: 'Rice' });
    assert.strictEqual(ctx.calls.length, 3);
    assert.strictEqual(ctx.calls[2].url, 'https://api.example.net/api/v1/donations');
    assert.strictEqual(ctx.calls[2].options.headers['X-CSRFToken'], 'token-2');
    assert.strictEqual(ctx.calls[2].options.credentials, 'include');
  });

  await run('runtime apiBaseUrl overrides the meta tag and normalizes slashes', async () => {
    const ctx = createApi({
      location: GITHUB_PAGES,
      meta: 'https://meta.example.net/api/v1',
      runtime: { apiBaseUrl: 'https://runtime.example.net/api/v1/' },
      fetchImpl: async (url) => {
        assert.strictEqual(url, 'https://runtime.example.net/api/v1/donations');
        return jsonResponse(200, { ok: true, donations: [] });
      }
    });
    const result = await ctx.api.donations.list();
    assert.strictEqual(result.donations.length, 0);
    assert.strictEqual(ctx.calls[0].url, 'https://runtime.example.net/api/v1/donations');
    assert.strictEqual(ctx.calls[0].options.credentials, 'include');
  });

  await run('Flask-served local frontend still defaults to /api/v1', async () => {
    const ctx = createApi({
      location: LOCAL_FLASK,
      meta: '',
      fetchImpl: async (url) => {
        assert.strictEqual(url, '/api/v1/donations');
        return jsonResponse(200, { ok: true, donations: [] });
      }
    });
    await ctx.api.donations.list();
    assert.strictEqual(ctx.calls[0].url, '/api/v1/donations');
    assert.strictEqual(ctx.calls[0].options.credentials, 'include');
  });

  await run('network failures map to a meaningful NETWORK_ERROR', async () => {
    const ctx = createApi({
      location: GITHUB_PAGES,
      meta: 'https://api.example.net',
      fetchImpl: async () => { throw new TypeError('Failed to fetch'); }
    });
    const error = await rejection(ctx.api.donations.list());
    assert.strictEqual(error.status, 0);
    assert.strictEqual(error.code, 'NETWORK_ERROR');
    assert(/Could not reach the FoodBridge server/i.test(error.message));
  });

  await run('GitHub Pages HTML 404 maps to API_NOT_FOUND', async () => {
    const ctx = createApi({
      location: GITHUB_PAGES,
      meta: 'https://api.example.net',
      fetchImpl: async () => jsonResponse(404, '<!doctype html><title>Not Found</title>')
    });
    const error = await rejection(ctx.api.donations.list());
    assert.strictEqual(error.status, 404);
    assert.strictEqual(error.code, 'API_NOT_FOUND');
    assert(/not found/i.test(error.message));
  });

  await run('JSON error envelopes keep fields and Retry-After', async () => {
    const ctx = createApi({
      location: GITHUB_PAGES,
      meta: 'https://api.example.net/api/v1',
      fetchImpl: async () => jsonResponse(
        429,
        {
          ok: false,
          error: {
            code: 'RATE_LIMITED',
            message: 'Too many attempts. Please try again later.',
            status: 429,
            fields: { email: 'Wait before trying again.' }
          }
        },
        { 'Retry-After': '90' }
      )
    });
    const error = await rejection(ctx.api.auth.login({ email: 'a@b.co', password: 'x' }));
    assert.strictEqual(error.status, 429);
    assert.strictEqual(error.code, 'RATE_LIMITED');
    assert.strictEqual(error.message, 'Too many attempts. Please try again later.');
    assert.strictEqual(error.fields.email, 'Wait before trying again.');
    assert.strictEqual(error.retryAfter, 90);
  });

  await run('expired CSRF token refreshes and retries once', async () => {
    let csrfRequests = 0;
    let registerAttempts = 0;
    const ctx = createApi({
      location: GITHUB_PAGES,
      meta: 'https://api.example.net',
      fetchImpl: async (url, options) => {
        if (url.endsWith('/auth/csrf')) {
          csrfRequests += 1;
          return jsonResponse(200, {
            ok: true,
            csrf_token: csrfRequests === 1 ? 'stale' : 'fresh'
          });
        }
        if (url.endsWith('/auth/register') && options.method === 'POST') {
          registerAttempts += 1;
          if (registerAttempts === 1) {
            assert.strictEqual(options.headers['X-CSRFToken'], 'stale');
            return jsonResponse(400, {
              ok: false,
              error: {
                code: 'CSRF_TOKEN_INVALID',
                message: 'Your session token is missing or expired.',
                status: 400
              }
            });
          }
          assert.strictEqual(options.headers['X-CSRFToken'], 'fresh');
          return jsonResponse(201, { ok: true, user: { id: 7 } });
        }
        throw new Error(`Unexpected request: ${url}`);
      }
    });
    const result = await ctx.api.auth.register({ email: 'new@example.com' });
    assert.strictEqual(result.user.id, 7);
    assert.strictEqual(csrfRequests, 2);
    assert.strictEqual(registerAttempts, 2);
    assert.strictEqual(ctx.calls.length, 4);
  });

  console.log(`api.js functional checks passed: ${checks}`);
}

main().catch((error) => {
  console.error(error && error.stack ? error.stack : error);
  process.exit(1);
});
"""


class ApiClientFunctionalTest(unittest.TestCase):
    @unittest.skipUnless(
        shutil.which("node"),
        "Node.js is not available for the JavaScript API client checks.",
    )
    def test_api_client_configuration_and_cross_origin_behavior(self):
        env = dict(os.environ)
        env["API_JS_PATH"] = str(API_JS)
        result = subprocess.run(
            ["node", "-e", NODE_HARNESS],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=60,
        )
        self.assertEqual(
            result.returncode,
            0,
            f"Node API checks failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}",
        )
        self.assertIn("api.js functional checks passed:", result.stdout)


if __name__ == "__main__":
    unittest.main()
