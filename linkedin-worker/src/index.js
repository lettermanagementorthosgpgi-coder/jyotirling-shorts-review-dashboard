const AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization";
const TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken";
const TOKEN_KEY = "linkedin:member-token";

function html(message, status = 200) {
  return new Response(`<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>LinkedIn connection</title><body style="font:16px system-ui;max-width:640px;margin:12vh auto;padding:24px"><h2>LinkedIn connection</h2><p>${message}</p></body></html>`, {
    status,
    headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff" }
  });
}

function json(data, status = 200) {
  return new Response(JSON.stringify(data), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", "x-content-type-options": "nosniff" }
  });
}

function randomState() {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
}

function fromBase64(value) {
  const binary = atob(value);
  return Uint8Array.from(binary, c => c.charCodeAt(0));
}

async function encryptionKey(env) {
  if (!env.LINKEDIN_TOKEN_ENCRYPTION_KEY) throw new Error("Token encryption is not configured");
  const raw = fromBase64(env.LINKEDIN_TOKEN_ENCRYPTION_KEY);
  if (raw.byteLength !== 32) throw new Error("Encryption key must be base64-encoded 32 bytes");
  return crypto.subtle.importKey("raw", raw, "AES-GCM", false, ["encrypt", "decrypt"]);
}

async function encryptToken(env, payload) {
  const key = await encryptionKey(env);
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const clear = new TextEncoder().encode(JSON.stringify(payload));
  const ciphertext = await crypto.subtle.encrypt({ name: "AES-GCM", iv }, key, clear);
  const bytes = new Uint8Array(ciphertext);
  const combined = new Uint8Array(iv.length + bytes.length);
  combined.set(iv);
  combined.set(bytes, iv.length);
  return btoa(String.fromCharCode(...combined));
}

async function decryptToken(env, encoded) {
  const key = await encryptionKey(env);
  const combined = fromBase64(encoded);
  const iv = combined.slice(0, 12);
  const ciphertext = combined.slice(12);
  const clear = await crypto.subtle.decrypt({ name: "AES-GCM", iv }, key, ciphertext);
  return JSON.parse(new TextDecoder().decode(clear));
}

function requireConfig(env) {
  for (const key of ["LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET", "LINKEDIN_REDIRECT_URI", "LINKEDIN_TOKEN_ENCRYPTION_KEY", "LINKEDIN_INTERNAL_TOKEN"]) {
    if (!env[key]) throw new Error(`Missing Worker secret: ${key}`);
  }
  if (!env.LINKEDIN_KV) throw new Error("KV binding LINKEDIN_KV is missing");
}

async function startOAuth(request, env) {
  requireConfig(env);
  const state = randomState();
  await env.LINKEDIN_KV.put(`oauth-state:${state}`, "1", { expirationTtl: 600 });
  const url = new URL(AUTH_URL);
  url.searchParams.set("response_type", "code");
  url.searchParams.set("client_id", env.LINKEDIN_CLIENT_ID);
  url.searchParams.set("redirect_uri", env.LINKEDIN_REDIRECT_URI);
  url.searchParams.set("state", state);
  url.searchParams.set("scope", "w_member_social");
  return Response.redirect(url.toString(), 302);
}

async function finishOAuth(request, env) {
  requireConfig(env);
  const url = new URL(request.url);
  const error = url.searchParams.get("error");
  if (error) return html("LinkedIn authorization was not completed. You can close this page and try again.", 400);

  const code = url.searchParams.get("code");
  const state = url.searchParams.get("state");
  if (!code || !state || !/^[a-f0-9]{64}$/.test(state)) return html("The authorization response is incomplete. Please start again.", 400);

  const stateKey = `oauth-state:${state}`;
  const validState = await env.LINKEDIN_KV.get(stateKey);
  if (!validState) return html("This sign-in link expired or was already used. Please start again.", 400);
  await env.LINKEDIN_KV.delete(stateKey);

  const body = new URLSearchParams({
    grant_type: "authorization_code",
    code,
    redirect_uri: env.LINKEDIN_REDIRECT_URI,
    client_id: env.LINKEDIN_CLIENT_ID,
    client_secret: env.LINKEDIN_CLIENT_SECRET
  });
  const tokenResponse = await fetch(TOKEN_URL, {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body
  });
  if (!tokenResponse.ok) {
    return html("LinkedIn did not issue an access token. Check the app's redirect URL and OAuth permissions, then try again.", 502);
  }

  const tokenData = await tokenResponse.json();
  if (!tokenData.access_token || !Number.isFinite(Number(tokenData.expires_in))) {
    return html("LinkedIn returned an unexpected token response. No connection was saved.", 502);
  }

  const stored = {
    access_token: tokenData.access_token,
    token_type: tokenData.token_type || "Bearer",
    expires_at: Date.now() + Number(tokenData.expires_in) * 1000,
    scope: "w_member_social",
    connected_at: new Date().toISOString()
  };
  const encrypted = await encryptToken(env, stored);
  await env.LINKEDIN_KV.put(TOKEN_KEY, encrypted, { expirationTtl: Math.max(60, Number(tokenData.expires_in)) });
  return html("LinkedIn authorization succeeded. Your access token is stored encrypted. No post has been published.");
}

async function readToken(request, env) {
  requireConfig(env);
  const supplied = request.headers.get("authorization") || "";
  if (supplied !== `Bearer ${env.LINKEDIN_INTERNAL_TOKEN}`) return json({ error: "unauthorized" }, 401);
  const encrypted = await env.LINKEDIN_KV.get(TOKEN_KEY);
  if (!encrypted) return json({ connected: false, error: "no_linkedin_token" }, 404);
  const token = await decryptToken(env, encrypted);
  if (token.expires_at <= Date.now()) return json({ connected: false, error: "token_expired" }, 401);
  return json({ connected: true, access_token: token.access_token, token_type: token.token_type, expires_at: token.expires_at, scope: token.scope });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    try {
      if (request.method === "GET" && url.pathname === "/health") return json({ ok: true, service: "linkedin-oauth-worker" });
      if (request.method === "GET" && url.pathname === "/auth/linkedin/start") return await startOAuth(request, env);
      if (request.method === "GET" && url.pathname === "/auth/linkedin/callback") return await finishOAuth(request, env);
      if (request.method === "GET" && url.pathname === "/internal/linkedin/token") return await readToken(request, env);
      return json({ error: "not_found" }, 404);
    } catch {
      return json({ error: "worker_configuration_or_processing_error" }, 500);
    }
  }
};
