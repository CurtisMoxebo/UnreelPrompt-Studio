import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { colors, radii, spacing } from "../theme/tokens";

const MIN_LIMIT = 5;
const MAX_LIMIT = 180;
const STEP = 5;

const PRESETS: Array<{ label: string; min: number; max: number }> = [
  { label: "Quick\n10–15s", min: 10, max: 15 },
  { label: "Short\n15–30s", min: 15, max: 30 },
  { label: "Reel\n30–60s", min: 30, max: 60 },
  { label: "Story\n60–120s", min: 60, max: 120 },
];

interface Props {
  minSeconds: number;
  maxSeconds: number;
  onChange: (min: number, max: number) => void;
}

export function VideoLengthSelector({
  minSeconds,
  maxSeconds,
  onChange,
}: Props) {
  const minScenes = Math.max(1, Math.ceil(minSeconds / 10));
  const maxScenes = Math.max(minScenes, Math.ceil(maxSeconds / 10));
  const sceneLabel =
    minScenes === maxScenes
      ? `${minScenes} scene${minScenes > 1 ? "s" : ""}`
      : `${minScenes}–${maxScenes} scenes`;

  const leftPct = ((minSeconds - MIN_LIMIT) / (MAX_LIMIT - MIN_LIMIT)) * 100;
  const widthPct = Math.max(
    4,
    ((maxSeconds - minSeconds) / (MAX_LIMIT - MIN_LIMIT)) * 100
  );

  const adjustMin = (delta: number) => {
    const next = Math.max(MIN_LIMIT, Math.min(maxSeconds, minSeconds + delta));
    onChange(next, maxSeconds);
  };

  const adjustMax = (delta: number) => {
    const next = Math.min(MAX_LIMIT, Math.max(minSeconds, maxSeconds + delta));
    onChange(minSeconds, next);
  };

  return (
    <View style={styles.wrap}>
      <View style={styles.headerRow}>
        <Text style={styles.label}>Video Length</Text>
        <View style={styles.rangeBadge}>
          <Text style={styles.rangeText}>
            {minSeconds}s – {maxSeconds}s
          </Text>
        </View>
      </View>

      {/* Quick Presets */}
      <View style={styles.presetsRow}>
        {PRESETS.map((p) => {
          const active = minSeconds === p.min && maxSeconds === p.max;
          return (
            <Pressable
              key={p.label}
              onPress={() => onChange(p.min, p.max)}
              style={[styles.presetBtn, active && styles.presetBtnActive]}
            >
              <Text style={[styles.presetText, active && styles.presetTextActive]}>
                {p.label}
              </Text>
            </Pressable>
          );
        })}
      </View>

      {/* Visual Range Bar */}
      <View style={styles.card}>
        <View style={styles.track}>
          <View
            style={[
              styles.fill,
              { left: `${leftPct}%`, width: `${widthPct}%` },
            ]}
          />
        </View>

        <View style={styles.steppersRow}>
          <Stepper
            title="Minimum"
            value={minSeconds}
            canDec={minSeconds > MIN_LIMIT}
            canInc={minSeconds + STEP <= maxSeconds}
            onDec={() => adjustMin(-STEP)}
            onInc={() => adjustMin(STEP)}
          />
          <View style={styles.divider} />
          <Stepper
            title="Maximum"
            value={maxSeconds}
            canDec={maxSeconds - STEP >= minSeconds}
            canInc={maxSeconds < MAX_LIMIT}
            onDec={() => adjustMax(-STEP)}
            onInc={() => adjustMax(STEP)}
          />
        </View>

        <Text style={styles.footnote}>
          Estimated {sceneLabel} • max 10s per scene
        </Text>
      </View>
    </View>
  );
}

function Stepper({
  title,
  value,
  canDec,
  canInc,
  onDec,
  onInc,
}: {
  title: string;
  value: number;
  canDec: boolean;
  canInc: boolean;
  onDec: () => void;
  onInc: () => void;
}) {
  return (
    <View style={styles.stepper}>
      <Text style={styles.stepperTitle}>{title}</Text>
      <View style={styles.stepperControls}>
        <Pressable
          onPress={onDec}
          disabled={!canDec}
          style={[styles.stepBtn, !canDec && styles.stepBtnDisabled]}
        >
          <Ionicons name="remove" size={18} color={colors.text} />
        </Pressable>
        <Text style={styles.stepperVal}>{value}s</Text>
        <Pressable
          onPress={onInc}
          disabled={!canInc}
          style={[styles.stepBtn, !canInc && styles.stepBtnDisabled]}
        >
          <Ionicons name="add" size={18} color={colors.text} />
        </Pressable>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: spacing.sm },
  headerRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  label: { color: colors.text, fontSize: 15, fontWeight: "700" },
  rangeBadge: {
    backgroundColor: colors.primarySoft,
    borderColor: colors.primary,
    borderWidth: 1,
    borderRadius: radii.pill,
    paddingHorizontal: 12,
    paddingVertical: 4,
  },
  rangeText: { color: colors.text, fontSize: 13, fontWeight: "700" },
  presetsRow: { flexDirection: "row", gap: spacing.xs },
  presetBtn: {
    flex: 1,
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    paddingVertical: 9,
    alignItems: "center",
  },
  presetBtnActive: {
    backgroundColor: colors.primarySoft,
    borderColor: colors.primary,
  },
  presetText: {
    color: colors.textMuted,
    fontSize: 12,
    fontWeight: "600",
    textAlign: "center",
    lineHeight: 16,
  },
  presetTextActive: { color: colors.text },
  card: {
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    padding: spacing.md,
    gap: spacing.md,
  },
  track: {
    height: 8,
    backgroundColor: colors.surfaceAlt,
    borderRadius: radii.pill,
    overflow: "hidden",
    position: "relative",
  },
  fill: {
    position: "absolute",
    top: 0,
    bottom: 0,
    backgroundColor: colors.primary,
    borderRadius: radii.pill,
  },
  steppersRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  divider: {
    width: 1,
    height: 44,
    backgroundColor: colors.border,
    marginHorizontal: spacing.sm,
  },
  stepper: { flex: 1, alignItems: "center", gap: 6 },
  stepperTitle: { color: colors.textMuted, fontSize: 12, fontWeight: "600" },
  stepperControls: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
  },
  stepBtn: {
    width: 34,
    height: 34,
    borderRadius: 17,
    backgroundColor: colors.surfaceAlt,
    borderColor: colors.border,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  stepBtnDisabled: { opacity: 0.35 },
  stepperVal: {
    color: colors.text,
    fontSize: 16,
    fontWeight: "800",
    minWidth: 42,
    textAlign: "center",
  },
  footnote: {
    color: colors.textMuted,
    fontSize: 12,
    textAlign: "center",
  },
});
