import AsyncStorage from "@react-native-async-storage/async-storage";
import Constants from "expo-constants";
import * as Device from "expo-device";
import * as Notifications from "expo-notifications";
import { Platform } from "react-native";
import { api } from "../api/client";
import type { JobStatus } from "../types";

export const GENERATION_CHANNEL_ID = "generation-updates";
const NOTIFIED_JOBS_KEY = "unreelprompt_notified_jobs";

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldShowBanner: true,
    shouldShowList: true,
    shouldPlaySound: true,
    shouldSetBadge: false,
  }),
});

async function ensureAndroidChannel(): Promise<void> {
  if (Platform.OS !== "android") return;
  await Notifications.setNotificationChannelAsync(GENERATION_CHANNEL_ID, {
    name: "Video Generation Updates",
    importance: Notifications.AndroidImportance.HIGH,
    sound: "default",
    vibrationPattern: [0, 250, 250, 250],
  });
}

export async function registerForNotificationsAsync(): Promise<string | null> {
  try {
    await ensureAndroidChannel();

    const { status: existingStatus } = await Notifications.getPermissionsAsync();
    let finalStatus = existingStatus;
    if (existingStatus !== "granted") {
      const { status } = await Notifications.requestPermissionsAsync();
      finalStatus = status;
    }
    if (finalStatus !== "granted") {
      return null;
    }

    if (!Device.isDevice) {
      return null;
    }

    // Remote Expo push tokens work in development/standalone builds;
    // in Expo Go on Android (SDK 53+), this throws and we gracefully fall back to local notifications.
    const projectId =
      Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
    const tokenResp = projectId
      ? await Notifications.getExpoPushTokenAsync({ projectId })
      : await Notifications.getExpoPushTokenAsync();
    const token = tokenResp.data;
    if (token) {
      await api.registerPushToken(token).catch(() => {});
    }
    return token || null;
  } catch {
    return null;
  }
}

async function hasAlreadyNotified(jobId: string): Promise<boolean> {
  try {
    const raw = await AsyncStorage.getItem(NOTIFIED_JOBS_KEY);
    if (!raw) return false;
    const ids = JSON.parse(raw) as string[];
    return ids.includes(jobId);
  } catch {
    return false;
  }
}

async function markNotified(jobId: string): Promise<void> {
  try {
    const raw = await AsyncStorage.getItem(NOTIFIED_JOBS_KEY);
    const ids = raw ? (JSON.parse(raw) as string[]) : [];
    if (!ids.includes(jobId)) {
      const next = [...ids.slice(-49), jobId];
      await AsyncStorage.setItem(NOTIFIED_JOBS_KEY, JSON.stringify(next));
    }
  } catch {
    // ignore storage errors
  }
}

export async function notifyJobOutcome(job: JobStatus): Promise<void> {
  if (job.status !== "completed" && job.status !== "failed") return;
  if (await hasAlreadyNotified(job.job_id)) return;
  await markNotified(job.job_id);

  const label = job.title || "Your AI video";
  const isSuccess = job.status === "completed";
  const reason = (job.error || "An unexpected error occurred.").slice(0, 140);

  try {
    await ensureAndroidChannel();
    await Notifications.scheduleNotificationAsync({
      content: {
        title: isSuccess ? "Video Ready!" : "Video Generation Failed",
        body: isSuccess
          ? `"${label}" finished generating and is ready to view.`
          : `"${label}" failed: ${reason}`,
        sound: "default",
        data: {
          jobId: job.job_id,
          videoId: job.video_id,
          status: job.status,
        },
      },
      trigger: null,
    });
  } catch {
    // ignore if notification permissions were revoked
  }
}
