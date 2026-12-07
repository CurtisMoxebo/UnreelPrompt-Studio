import React, { useCallback, useEffect, useState } from "react";
import { Alert, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { useFocusEffect, useRouter } from "expo-router";
import { api } from "../../src/api/client";
import { OptionCard } from "../../src/components/OptionCard";
import { useAuth } from "../../src/context/AuthContext";
import { checkTrackedJobNow, setTrackedActiveJob } from "../../src/services/backgroundJobs";
import { colors, radii, spacing } from "../../src/theme/tokens";
import type { JobStatus } from "../../src/types";
import { computeElapsedSeconds, formatElapsedTimer } from "../../src/utils/validation";

export default function HomeScreen() {
  const router = useRouter();
  const { user } = useAuth();
  const [activeJob, setActiveJob] = useState<JobStatus | null>(null);
  const [nowMs, setNowMs] = useState(() => Date.now());

  const refreshActiveJob = useCallback(async () => {
    try {
      const job = await api.getActiveJob();
      if (job) {
        setActiveJob(job);
        await setTrackedActiveJob(job.job_id);
        return;
      }
      const checked = await checkTrackedJobNow();
      if (checked && (checked.status === "queued" || checked.status === "running")) {
        setActiveJob(checked);
      } else {
        setActiveJob(null);
      }
    } catch {
      // ignore offline errors on Home
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      refreshActiveJob();
      const pollId = setInterval(refreshActiveJob, 4000);
      return () => clearInterval(pollId);
    }, [refreshActiveJob])
  );

  useEffect(() => {
    if (!activeJob) return;
    setNowMs(Date.now());
    const id = setInterval(() => setNowMs(Date.now()), 1000);
    return () => clearInterval(id);
  }, [activeJob?.job_id]);

  const elapsedLabel = activeJob
    ? formatElapsedTimer(
        computeElapsedSeconds({
          createdAt: activeJob.created_at,
          startedAt: activeJob.started_at,
          nowMs,
        })
      )
    : "00:00";

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <View style={styles.header}>
        <Text style={styles.greeting}>Hey, {user?.username || "Creator"}</Text>
        <Text style={styles.subtitle}>Choose how you want to create your next AI video</Text>
      </View>

      {activeJob ? (
        <Pressable
          style={styles.activeCard}
          onPress={() =>
            router.push({ pathname: "/generate/progress", params: { jobId: activeJob.job_id } })
          }
        >
          <View style={styles.activeTop}>
            <View style={styles.activeTitleRow}>
              <Ionicons name="sync-circle" size={20} color={colors.accent} />
              <Text style={styles.activeHeading} numberOfLines={1}>
                {activeJob.title || "Video Generation Running"}
              </Text>
            </View>
            <View style={styles.activeTimer}>
              <Ionicons name="time-outline" size={13} color={colors.textMuted} />
              <Text style={styles.activeTimerText}>{elapsedLabel}</Text>
            </View>
          </View>
          <Text style={styles.activeStage} numberOfLines={1}>
            {activeJob.stage} ({activeJob.progress_percent}%)
          </Text>
          <View style={styles.activeBarTrack}>
            <View
              style={[
                styles.activeBarFill,
                { width: `${Math.max(0, Math.min(100, activeJob.progress_percent))}%` },
              ]}
            />
          </View>
          <Text style={styles.activeTap}>Tap to view live pipeline →</Text>
        </Pressable>
      ) : null}

      <View style={styles.list}>
        <OptionCard
          title="Custom Video"
          description="Pick character style, genre, length (15–30s), and aspect ratio. AI writes the script, generates images, and renders every scene."
          icon="sparkles-outline"
          onPress={() => router.push("/generate/custom")}
        />

        <OptionCard
          title="Personalized Video"
          description="Write each scene script (up to 10s), attach your own images, videos, or AI image prompts, and direct the video yourself."
          icon="videocam-outline"
          onPress={() => router.push("/generate/personalized")}
        />

        <OptionCard
          title="Custom Prompt"
          description="Free-form AI prompting studio for advanced workflows."
          icon="terminal-outline"
          badge="Coming Soon"
          disabled
          onPress={() => Alert.alert("Coming Soon", "Custom Prompt mode will be added in a future release.")}
        />
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  content: { padding: spacing.lg, paddingBottom: 110, gap: spacing.lg },
  header: { gap: 4 },
  greeting: { color: colors.text, fontSize: 26, fontWeight: "800" },
  subtitle: { color: colors.textMuted, fontSize: 14 },
  activeCard: {
    backgroundColor: colors.surface,
    borderColor: colors.primary,
    borderWidth: 1,
    borderRadius: radii.lg,
    padding: spacing.md,
    gap: spacing.xs,
  },
  activeTop: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    gap: spacing.sm,
  },
  activeTitleRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.xs,
    flex: 1,
  },
  activeHeading: { color: colors.text, fontSize: 15, fontWeight: "700", flex: 1 },
  activeTimer: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: colors.surfaceAlt,
    borderRadius: radii.pill,
    paddingHorizontal: 8,
    paddingVertical: 2,
  },
  activeTimerText: {
    color: colors.text,
    fontSize: 12,
    fontWeight: "700",
    fontVariant: ["tabular-nums"],
  },
  activeStage: { color: colors.textMuted, fontSize: 13 },
  activeBarTrack: {
    height: 6,
    backgroundColor: colors.surfaceAlt,
    borderRadius: radii.pill,
    overflow: "hidden",
    marginTop: 2,
  },
  activeBarFill: {
    height: "100%",
    backgroundColor: colors.primary,
    borderRadius: radii.pill,
  },
  activeTap: { color: colors.accent, fontSize: 12, fontWeight: "700", marginTop: 2 },
  list: { gap: spacing.md },
});
