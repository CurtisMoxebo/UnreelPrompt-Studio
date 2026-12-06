import React, { useEffect, useRef, useState } from "react";
import { Alert, ScrollView, StyleSheet, Text, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { api } from "../../src/api/client";
import { PipelineTracker } from "../../src/components/PipelineTracker";
import { PrimaryButton } from "../../src/components/PrimaryButton";
import { downloadVideoToDevice } from "../../src/services/localVideos";
import { colors, spacing } from "../../src/theme/tokens";
import type { JobStatus } from "../../src/types";

export default function GenerationProgressScreen() {
  const { jobId } = useLocalSearchParams<{ jobId: string }>();
  const router = useRouter();
  const [job, setJob] = useState<JobStatus | null>(null);
  const [savedLocally, setSavedLocally] = useState(false);
  const [saveMessage, setSaveMessage] = useState("");
  const downloadStartedRef = useRef(false);

  useEffect(() => {
    if (!jobId) return;
    let active = true;

    const poll = async () => {
      try {
        const status = await api.getJobStatus(jobId);
        if (!active) return;
        setJob(status);

        if (
          status.status === "completed" &&
          status.video_id &&
          status.download_url &&
          !downloadStartedRef.current
        ) {
          downloadStartedRef.current = true;
          setSaveMessage("Downloading video to your device...");
          try {
            await downloadVideoToDevice(status.video_id, status.download_url);
            await api.confirmVideoSaved(status.video_id);
            if (active) {
              setSavedLocally(true);
              setSaveMessage("Saved on your device! Temporary cloud copy cleaned up.");
            }
          } catch (err) {
            if (active) {
              setSaveMessage(`Download warning: ${(err as Error).message}`);
            }
          }
        }
      } catch (err) {
        if (active) {
          Alert.alert("Status error", (err as Error).message);
        }
      }
    };

    poll();
    const interval = setInterval(() => {
      if (job?.status === "completed" || job?.status === "failed") return;
      poll();
    }, 1500);

    return () => {
      active = false;
      clearInterval(interval);
    };
  }, [jobId, job?.status]);

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <Text style={styles.title}>{job?.title || "Creating Your AI Video"}</Text>

      {job ? (
        <PipelineTracker
          steps={job.steps}
          progressPercent={job.progress_percent}
          stage={job.stage}
          queuePosition={job.queue_position}
        />
      ) : (
        <Text style={styles.muted}>Connecting to generation pipeline...</Text>
      )}

      {saveMessage ? (
        <View style={styles.banner}>
          <Text style={styles.bannerText}>{saveMessage}</Text>
        </View>
      ) : null}

      {job?.status === "failed" ? (
        <View style={styles.actions}>
          <Text style={styles.error}>{job.error || "Generation failed."}</Text>
          <PrimaryButton label="Back to Home" onPress={() => router.replace("/(tabs)")} />
        </View>
      ) : null}

      {job?.status === "completed" ? (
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
      ) : null}
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  content: { padding: spacing.lg, gap: spacing.lg },
  title: { color: colors.text, fontSize: 22, fontWeight: "800" },
  muted: { color: colors.textMuted, fontSize: 14 },
  banner: {
    backgroundColor: "rgba(34, 197, 94, 0.14)",
    borderColor: colors.success,
    borderWidth: 1,
    borderRadius: 12,
    padding: spacing.md,
  },
  bannerText: { color: colors.success, fontWeight: "600", fontSize: 14 },
  error: { color: colors.danger, fontSize: 14 },
  actions: { gap: spacing.sm },
});
