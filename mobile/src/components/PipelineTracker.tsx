import React, { useEffect, useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { colors, radii, spacing } from "../theme/tokens";
import type { JobStatus, PipelineStep } from "../types";
import { computeElapsedSeconds, formatElapsedTimer } from "../utils/validation";

interface Props {
  steps: PipelineStep[];
  progressPercent: number;
  stage: string;
  queuePosition: number;
  status?: JobStatus["status"];
  createdAt?: string | null;
  startedAt?: string | null;
  completedAt?: string | null;
}

export function PipelineTracker({
  steps,
  progressPercent,
  stage,
  queuePosition,
  status,
  createdAt,
  startedAt,
  completedAt,
}: Props) {
  const clamped = Math.max(0, Math.min(100, progressPercent));
  const isFinished = status === "completed" || status === "failed";
  const [nowMs, setNowMs] = useState(() => Date.now());

  useEffect(() => {
    if (isFinished) return;
    setNowMs(Date.now());
    const id = setInterval(() => {
      setNowMs(Date.now());
    }, 1000);
    return () => clearInterval(id);
  }, [isFinished, startedAt, createdAt]);

  const elapsedSec = computeElapsedSeconds({
    createdAt,
    startedAt,
    completedAt: isFinished ? completedAt : null,
    nowMs,
  });
  const timerLabel = formatElapsedTimer(elapsedSec);

  return (
    <View style={styles.container}>
      {queuePosition > 0 ? (
        <View style={styles.queueBanner}>
          <Ionicons name="people-outline" size={20} color={colors.warning} />
          <Text style={styles.queueText}>
            Waiting in queue — Position #{queuePosition}
          </Text>
        </View>
      ) : null}

      <View style={styles.headerRow}>
        <Text style={styles.stage}>{stage}</Text>
        <View style={styles.headerMeta}>
          <View style={styles.timerPill}>
            <Ionicons name="time-outline" size={14} color={colors.textMuted} />
            <Text style={styles.timerText}>{timerLabel}</Text>
          </View>
          <Text style={styles.pct}>{clamped}%</Text>
        </View>
      </View>

      <View style={styles.barTrack}>
        <View style={[styles.barFill, { width: `${clamped}%` }]} />
      </View>

      <View style={styles.stepsList}>
        {steps.map((step) => {
          const iconName: keyof typeof Ionicons.glyphMap =
            step.status === "done"
              ? "checkmark-circle"
              : step.status === "in_progress"
                ? "sync-circle"
                : step.status === "failed"
                  ? "close-circle"
                  : "ellipse-outline";
          const iconColor =
            step.status === "done"
              ? colors.success
              : step.status === "in_progress"
                ? colors.accent
                : step.status === "failed"
                  ? colors.danger
                  : colors.textMuted;

          return (
            <View key={step.id} style={styles.stepRow}>
              <Ionicons name={iconName} size={22} color={iconColor} />
              <Text
                style={[
                  styles.stepLabel,
                  step.status === "pending" && { color: colors.textMuted },
                ]}
              >
                {step.label}
              </Text>
            </View>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.lg,
    padding: spacing.lg,
    gap: spacing.md,
  },
  queueBanner: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    backgroundColor: "rgba(245, 158, 11, 0.14)",
    borderColor: colors.warning,
    borderWidth: 1,
    borderRadius: radii.md,
    padding: spacing.sm,
  },
  queueText: { color: colors.warning, fontWeight: "700", fontSize: 14 },
  headerRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    gap: spacing.sm,
  },
  stage: { color: colors.text, fontSize: 15, fontWeight: "600", flex: 1 },
  headerMeta: { flexDirection: "row", alignItems: "center", gap: spacing.sm },
  timerPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    backgroundColor: colors.surfaceAlt,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.pill,
    paddingHorizontal: 8,
    paddingVertical: 3,
  },
  timerText: {
    color: colors.text,
    fontSize: 13,
    fontWeight: "700",
    fontVariant: ["tabular-nums"],
  },
  pct: { color: colors.accent, fontSize: 18, fontWeight: "800" },
  barTrack: {
    height: 10,
    backgroundColor: colors.surfaceAlt,
    borderRadius: radii.pill,
    overflow: "hidden",
  },
  barFill: {
    height: "100%",
    backgroundColor: colors.primary,
    borderRadius: radii.pill,
  },
  stepsList: { gap: spacing.sm, marginTop: spacing.xs },
  stepRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm },
  stepLabel: { color: colors.text, fontSize: 15, fontWeight: "600" },
});
