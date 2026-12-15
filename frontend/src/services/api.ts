export const API_URL =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

export function getWsUrl(): string {
  const normalized = API_URL.replace(/\/+$/, "");
  if (normalized.startsWith("https://")) {
    return normalized.replace(/^https:\/\//, "wss://");
  }
  if (normalized.startsWith("http://")) {
    return normalized.replace(/^http:\/\//, "ws://");
  }
  return normalized;
}

let accessToken: string | null = null;
let refreshToken: string | null =
  typeof window !== "undefined"
    ? localStorage.getItem("refresh_token")
    : null;
let refreshPromise: Promise<boolean> | null = null;

export const setRefreshToken = (
    token: string | null
) => {

    refreshToken = token;

    if (typeof window === "undefined")
        return;

    if (token)
        localStorage.setItem(
            "refresh_token",
            token
        );
    else
        localStorage.removeItem(
            "refresh_token"
        );
};

export const getRefreshToken = () => refreshToken;  
export const setAccessToken = (token: string | null) => {
  accessToken = token;
};

export const getAccessToken = () => accessToken;

interface RequestOptions extends RequestInit {
  skipAuth?: boolean;
}

export async function apiRequest(
  path: string,
  options: RequestOptions = {}
): Promise<Response> {
  const headers = new Headers(options.headers || {});

  if (!headers.has("Content-Type") && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  // Attach access token
  if (accessToken && !options.skipAuth) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  let response = await fetch(`${API_URL}${path}`, {
    ...options,
    headers,
    credentials: "include",
  });

  // Access token expired
  if (response.status === 401 && !options.skipAuth) {
    const refreshed = await attemptTokenRefresh();

    if (refreshed && accessToken) {
      headers.set("Authorization", `Bearer ${accessToken}`);

      response = await fetch(`${API_URL}${path}`, {
        ...options,
        headers,
        credentials: "include",
      });
    }
  }

  return response;
}

async function attemptTokenRefresh(): Promise<boolean> {
  if (refreshPromise) {
    return refreshPromise;
  }

  refreshPromise = (async () => {
    const currentRefreshToken =
      refreshToken ||
      (typeof window !== "undefined"
        ? localStorage.getItem("refresh_token")
        : null);

    if (!currentRefreshToken) {
      return false;
    }

    try {
      const res = await fetch(`${API_URL}/auth/refresh`, {
        method: "POST",
        credentials: "include",
        headers: {
          Authorization: `Bearer ${currentRefreshToken}`,
          "Content-Type": "application/json",
        },
      });

      if (!res.ok) {
        setAccessToken(null);
        setRefreshToken(null);
        return false;
      }

      const data = await res.json();
      setAccessToken(data.access_token);
      setRefreshToken(data.refresh_token);
      return true;
    } catch {
      return false;
    } finally {
      refreshPromise = null;
    }
  })();

  return refreshPromise;
}