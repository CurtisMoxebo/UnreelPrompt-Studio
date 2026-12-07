import AsyncStorage from "@react-native-async-storage/async-storage";
import * as FileSystem from "expo-file-system/legacy";
import * as SecureStore from "expo-secure-store";
import type {
  AuthResponse,
  CatalogResponse,
  CustomVideoRequest,
  JobStatus,
  PersonalizedVideoRequest,
  User,
  VideoRecord,
} from "../types";

const TOKEN_KEY = "unreelprompt_auth_token";
const API_URL_KEY = "unreelprompt_api_url";
export const DEFAULT_API_URL =
  process.env.EXPO_PUBLIC_API_URL || "http://192.168.0.15:8000";

export async function getApiBaseUrl(): Promise<string> {
  const saved = await AsyncStorage.getItem(API_URL_KEY);
  return (saved || DEFAULT_API_URL).replace(/\/+$/, "");
}

export async function setApiBaseUrl(url: string): Promise<void> {
  await AsyncStorage.setItem(API_URL_KEY, url.trim().replace(/\/+$/, ""));
}

export async function getStoredToken(): Promise<string | null> {
  try {
    return await SecureStore.getItemAsync(TOKEN_KEY);
  } catch {
    return AsyncStorage.getItem(TOKEN_KEY);
  }
}

export async function setStoredToken(token: string | null): Promise<void> {
  try {
    if (token) {
      await SecureStore.setItemAsync(TOKEN_KEY, token);
    } else {
      await SecureStore.deleteItemAsync(TOKEN_KEY);
    }
  } catch {
    if (token) {
      await AsyncStorage.setItem(TOKEN_KEY, token);
    } else {
      await AsyncStorage.removeItem(TOKEN_KEY);
    }
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  auth = true
): Promise<T> {
  const baseUrl = await getApiBaseUrl();
  const headers: Record<string, string> = {
    ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
    ...(options.headers as Record<string, string> | undefined),
  };

  if (auth) {
    const token = await getStoredToken();
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  }

  const isUpload = options.body instanceof FormData;
  const timeoutMs = isUpload ? 120000 : 15000;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  let res: Response;
  try {
    res = await fetch(`${baseUrl}${path}`, {
      ...options,
      headers,
      signal: controller.signal,
    });
  } catch (err) {
    if ((err as Error).name === "AbortError") {
      throw new Error(
        `Timed out connecting to ${baseUrl}. Make sure your phone is on the same Wi-Fi and Windows Firewall allows port 8000.`
      );
    }
    throw new Error(`Cannot reach ${baseUrl}: ${(err as Error).message}`);
  } finally {
    clearTimeout(timer);
  }
  if (res.status === 204) {
    return undefined as unknown as T;
  }
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const detail =
      typeof data?.detail === "string"
        ? data.detail
        : Array.isArray(data?.detail)
          ? data.detail.map((d: { msg?: string }) => d.msg).join(", ")
          : `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return data as T;
}

export const api = {
  register: (email: string, username: string, password: string) =>
    request<AuthResponse>(
      "/auth/register",
      { method: "POST", body: JSON.stringify({ email, username, password }) },
      false
    ),

  login: (email: string, password: string) =>
    request<AuthResponse>(
      "/auth/login",
      { method: "POST", body: JSON.stringify({ email, password }) },
      false
    ),

  me: () => request<User>("/auth/me"),

  registerPushToken: (expoPushToken: string) =>
    request<void>("/auth/push-token", {
      method: "PUT",
      body: JSON.stringify({ expo_push_token: expoPushToken }),
    }),

  clearPushToken: () =>
    request<void>("/auth/push-token", { method: "DELETE" }),

  getCatalog: () => request<CatalogResponse>("/catalog", {}, false),

  uploadResource: async (uri: string, filename: string, mimeType: string) => {
    const baseUrl = await getApiBaseUrl();
    const token = await getStoredToken();
    const headers: Record<string, string> = {};
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }

    const res = await FileSystem.uploadAsync(`${baseUrl}/generate/uploads`, uri, {
      httpMethod: "POST",
      uploadType: FileSystem.FileSystemUploadType.MULTIPART,
      fieldName: "file",
      mimeType: mimeType || "application/octet-stream",
      headers,
    });

    const data = res.body ? JSON.parse(res.body) : null;
    if (res.status < 200 || res.status >= 300) {
      const detail =
        typeof data?.detail === "string"
          ? data.detail
          : `Upload failed (${res.status})`;
      throw new Error(detail);
    }
    return data as { object_key: string; filename: string };
  },

  startCustomVideo: (payload: CustomVideoRequest) =>
    request<JobStatus>("/generate/custom_video", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  startPersonalizedVideo: (payload: PersonalizedVideoRequest) =>
    request<JobStatus>("/generate/personalized_video", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getActiveJob: async () => {
    const res = await request<{ job: JobStatus | null }>("/generate/jobs/active");
    return res.job;
  },

  getJobStatus: (jobId: string) => request<JobStatus>(`/generate/jobs/${jobId}`),

  retryJob: (jobId: string) =>
    request<JobStatus>(`/generate/jobs/${jobId}/retry`, { method: "POST" }),

  listVideos: () => request<VideoRecord[]>("/videos"),

  updateVideoTitle: (videoId: string, title: string) =>
    request<VideoRecord>(`/videos/${videoId}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    }),

  confirmVideoSaved: (videoId: string) =>
    request<VideoRecord>(`/videos/${videoId}/confirm-saved`, { method: "POST" }),

  deleteVideo: (videoId: string) =>
    request<void>(`/videos/${videoId}`, { method: "DELETE" }),
};
