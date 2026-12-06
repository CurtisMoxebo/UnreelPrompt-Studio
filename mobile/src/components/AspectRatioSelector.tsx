import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { colors, radii, spacing } from "../theme/tokens";
import type { AspectRatio } from "../types";

interface Props {
  label?: string;
  selected: AspectRatio;
  onChange: (ratio: AspectRatio) => void;
}

const OPTIONS: Array<{ id: AspectRatio; width: number; height: number }> = [
  { id: "9:16", width: 14, height: 24 },
  { id: "16:9", width: 24, height: 14 },
];

export function AspectRatioSelector({
  label = "Aspect Ratio",
  selected,
  onChange,
}: Props) {
  return (
    <View style={styles.wrap}>
      <Text style={styles.label}>{label}</Text>
      <View style={styles.row}>
        {OPTIONS.map((opt) => {
          const active = selected === opt.id;
          return (
            <Pressable
              key={opt.id}
              onPress={() => onChange(opt.id)}
              accessibilityRole="radio"
              accessibilityState={{ selected: active }}
              style={({ pressed }) => [
                styles.button,
                active && styles.buttonActive,
                pressed && !active && styles.buttonPressed,
              ]}
            >
              <Text style={[styles.text, active && styles.textActive]}>
                {opt.id}
              </Text>
              <View
                style={[
                  styles.shape,
                  { width: opt.width, height: opt.height },
                  active && styles.shapeActive,
                ]}
              />
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: spacing.sm },
  label: { color: colors.text, fontSize: 15, fontWeight: "700" },
  row: { flexDirection: "row", gap: spacing.sm },
  button: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: spacing.sm,
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    paddingVertical: 14,
  },
  buttonActive: {
    backgroundColor: colors.primarySoft,
    borderColor: colors.primary,
  },
  buttonPressed: {
    backgroundColor: colors.surfaceAlt,
  },
  text: {
    color: colors.textMuted,
    fontSize: 16,
    fontWeight: "700",
  },
  textActive: {
    color: colors.text,
  },
  shape: {
    borderWidth: 2,
    borderColor: colors.textMuted,
    borderRadius: 4,
  },
  shapeActive: {
    borderColor: colors.primary,
    backgroundColor: "rgba(124, 92, 255, 0.28)",
  },
});
