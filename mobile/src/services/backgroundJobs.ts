import AsyncStorage from "@react-native-async-storage/async-storage";
import * as BackgroundTask from "expo-background-task";
import * as TaskManager from "expo-task-manager";
import { api, getStoredToken } from "../api/client";
import type { JobStatus } from "../types";
import { clearDraftByType } from "./drafts";
import { downloadVideoToDevice } from "./localVideos";
import { notifyJobOutcome } from "./notifications";

export const BACKGROUND_JOB_TASK = "UNREEL_BACKGROUND_JOB_CHECK";
const ACTIVE_JOB_KEY = "unreelprompt_active_job_id";

export async function setTrackedActiveJob(jobId: string | null): Promise<void> {
  if (jobId) {
    await AsyncStorage.setItem(ACTIVE_JOB_KEY, jobId);
  } else {
    await AsyncStorage.removeItem(ACTIVE_JOB_KEY);
  }
}

export async function getTrackedActiveJob(): Promise<string | null> {
  return AsyncStorage.getItem(ACTIVE_JOB_KEY);
}

export async function checkTrackedJobNow(): Promise<JobStatus | null> {
  const token = await getStoredToken();
  if (!token) return null;

  const trackedId = await getTrackedActiveJob();
  if (!trackedId) return null;

  try {
    const status = await api.getJobStatus(trackedId);
    if (status.status === "completed") {
      await notifyJobOutcome(status);
      if (status.video_id && status.download_url) {
        try {
          await downloadVideoToDevice(status.video_id, status.download_url);
          await api.confirmVideoSaved(status.video_id);
          await clearDraftByType(status.video_type);
        } catch {
          // Will retry download when user opens the pipeline or History screen
        }
      }
      await setTrackedActiveJob(null);
    } else if (status.status === "failed") {
      await notifyJobOutcome(status);
      await setTrackedActiveJob(null);
    }
    return status;
  } catch {
    return null;
  }
}

if (!TaskManager.isTaskDefined(BACKGROUND_JOB_TASK)) {
  TaskManager.defineTask(BACKGROUND_JOB_TASK, async () => {
    try {
      await checkTrackedJobNow();
      return BackgroundTask.BackgroundTaskResult.Success;
    } catch {
      return BackgroundTask.BackgroundTaskResult.Failed;
    }
  });
}

export async function registerBackgroundJobTask(): Promise<void> {
  try {
    const status = await BackgroundTask.getStatusAsync();
    if (status !== BackgroundTask.BackgroundTaskStatus.Available) {
      return;
    }
    const alreadyRegistered = await TaskManager.isTaskRegisteredAsync(BACKGROUND_JOB_TASK);
    if (!alreadyRegistered) {
      await BackgroundTask.registerTaskAsync(BACKGROUND_JOB_TASK, {
        minimumInterval: 15,
      });
    }
  } catch {
    // Background tasks may be unavailable on web or certain simulators
  }
}
