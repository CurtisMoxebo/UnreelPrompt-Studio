import React, { useEffect, useRef, useState } from "react";
import { Alert, AppState, ScrollView, StyleSheet, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { api } from "../../src/api/client";
import { PipelineTracker } from "../../src/components/PipelineTracker";
import { PrimaryButton } from "../../src/components/PrimaryButton";
import { setTrackedActiveJob } from "../../src/services/backgroundJobs";
import { clearDraftByType } from "../../src/services/drafts";
import { downloadVideoToDevice } from "../../src/services/localVideos";
import { notifyJobOutcome } from "../../src/services/notifications";
import { colors, radii, spacing } from "../../src/theme/tokens";
import type { JobStatus } from "../../src/types";
import { formatDuration } from "../../src/utils/validation";

export default function GenerationProgressScreen() {
  const { jobId } = useLocalSearchParams<{ jobId: string }>();
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const [job, setJob] = useState<JobStatus | null>(null);
  const [savedLocally, setSavedLocally] = useState(false);
  const [saveMessage, setSaveMessage] = useState("");
  const [retrying, setRetrying] = useState(false);
  const downloadStartedRef = useRef(false);

  const handleRetry = async () => {
    if (!jobId) return;
    setRetrying(true);
    try {
      const next = await api.retryJob(jobId);
      downloadStartedRef.current = false;
      setSavedLocally(false);
      setSaveMessage("");
      setJob(next);
      await setTrackedActiveJob(next.job_id);
      router.replace({ pathname: "/generate/progress", params: { jobId: next.job_id } });
    } catch (err) {
      Alert.alert("Retry failed", (err as Error).message);
    } finally {
      setRetrying(false);
    }
  };

  useEffect(() => {
    if (!jobId) return;
    let active = true;
    setTrackedActiveJob(jobId).catch(() => {});

    const poll = async () => {
      try {
        const status = await api.getJobStatus(jobId);
        if (!active) return;
        setJob(status);

        if (status.status === "completed") {
          notifyJobOutcome(status).catch(() => {});
          if (status.video_id && status.download_url && !downloadStartedRef.current) {
            downloadStartedRef.current = true;
            setSaveMessage("Downloading video to your device...");
            try {
              await downloadVideoToDevice(status.video_id, status.download_url);
              await api.confirmVideoSaved(status.video_id);
              await clearDraftByType(status.video_type);
              await setTrackedActiveJob(null);
              if (active) {
                setSavedLocally(true);
                setSaveMessage("Saved on your device! Temporary cloud copy cleaned up.");
              }
            } catch (err) {
              if (active) {
                setSaveMessage(`Download warning: ${(err as Error).message}`);
              }
            }
          } else {
            await setTrackedActiveJob(null);
          }
        } else if (status.status === "failed") {
          notifyJobOutcome(status).catch(() => {});
          await setTrackedActiveJob(null);
        }
      } catch (err) {
        if (active && AppState.currentState === "active") {
          Alert.alert("Status error", (err as Error).message);
        }
      }
    };

    poll();
    const interval = setInterval(() => {
      if (job?.status === "completed" || job?.status === "failed") return;
      poll();
    }, 1500);

    const appStateSub = AppState.addEventListener("change", (nextState) => {
      if (nextState === "active" && job?.status !== "completed" && job?.status !== "failed") {
        poll();
      }
    });

    return () => {
      active = false;
      clearInterval(interval);
      appStateSub.remove();
    };
  }, [jobId, job?.status]);

  return (
    <View style={styles.root}>
      <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
        <Text style={styles.title}>{job?.title || "Creating Your AI Video"}</Text>

        {job ? (
          <PipelineTracker
            steps={job.steps}
            progressPercent={job.progress_percent}
            stage={job.stage}
            queuePosition={job.queue_position}
            status={job.status}
            createdAt={job.created_at}
            startedAt={job.started_at}
            completedAt={job.completed_at}
          />
        ) : (
          <Text style={styles.muted}>Connecting to generation pipeline...</Text>
        )}

        {job && (job.status === "queued" || job.status === "running") ? (
          <View style={styles.bgHint}>
            <Ionicons name="notifications-outline" size={18} color={colors.accent} />
            <Text style={styles.bgHintText}>
              You can leave or close the app — generation keeps running on the server and we'll notify you when it finishes.
            </Text>
          </View>
        ) : null}

        {saveMessage ? (
          <View style={styles.banner}>
            <Text style={styles.bannerText}>{saveMessage}</Text>
          </View>
        ) : null}

        {job?.status === "completed" ? (
          <View style={styles.costCard}>
            <View style={styles.costRow}>
              <Text style={styles.costLabel}>GPU Execution Time</Text>
              <Text style={styles.costValue}>
                {formatDuration(job.gpu_execution_seconds ?? 0)}
              </Text>
            </View>
            <View style={styles.costRow}>
              <Text style={styles.costLabel}>Estimated Cost</Text>
              <Text style={styles.costAccent}>
                ${(job.estimated_cost_usd ?? 0).toFixed(4)} USD
              </Text>
            </View>
          </View>
        ) : null}

        {job?.status === "failed" ? (
          <Text style={styles.error}>{job.error || "Generation failed."}</Text>
        ) : null}
      </ScrollView>

      {job ? (
        <View
          style={[
            styles.footer,
            { paddingBottom: Math.max(insets.bottom + 14, 28) },
          ]}
        >
          {job.status === "failed" ? (
            <View style={styles.actions}>
              <PrimaryButton
                label="Retry"
                onPress={handleRetry}
                loading={retrying}
              />
              <PrimaryButton
                label="Back to Home"
                variant="secondary"
                disabled={retrying}
                onPress={() => router.replace("/(tabs)")}
              />
            </View>
          ) : job.status === "completed" ? (
            <View style={styles.actions}>
              <PrimaryButton
                label={savedLocally ? "Open in History" : "Go to History"}
                onPress={() => router.replace("/(tabs)/history")}
              />
              <PrimaryButton
                label="Create Another"
                variant="secondary"
                onPress={() => router.replace("/(tabs)")}
              />
            </View>
          ) : (
            <View style={styles.actions}>
              <PrimaryButton
                label="Run in Background"
                variant="secondary"
                onPress={() => router.replace("/(tabs)")}
              />
            </View>
          )}
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  screen: { flex: 1 },
  content: { padding: spacing.lg, gap: spacing.lg, paddingBottom: 24 },
  title: { color: colors.text, fontSize: 22, fontWeight: "800" },
  muted: { color: colors.textMuted, fontSize: 14 },
  bgHint: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: spacing.sm,
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    padding: spacing.md,
  },
  bgHintText: {
    color: colors.textMuted,
    fontSize: 13,
    lineHeight: 18,
    flex: 1,
  },
  banner: {
    backgroundColor: "rgba(34, 197, 94, 0.14)",
    borderColor: colors.success,
    borderWidth: 1,
    borderRadius: 12,
    padding: spacing.md,
  },
  bannerText: { color: colors.success, fontWeight: "600", fontSize: 14 },
  costCard: {
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    padding: spacing.md,
    gap: spacing.xs,
  },
  costRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
  },
  costLabel: { color: colors.textMuted, fontSize: 13, fontWeight: "600" },
  costValue: { color: colors.text, fontSize: 14, fontWeight: "700" },
  costAccent: { color: colors.accent, fontSize: 15, fontWeight: "800" },
  error: { color: colors.danger, fontSize: 14 },
  footer: {
    paddingHorizontal: spacing.lg,
    paddingTop: spacing.sm,
    backgroundColor: colors.bg,
  },
  actions: { gap: spacing.sm },
});
