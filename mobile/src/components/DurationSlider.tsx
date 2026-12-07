import React, { useRef, useState } from "react";
import { PanResponder, StyleSheet, Text, View } from "react-native";
import { colors, radii, spacing } from "../theme/tokens";

interface Props {
  label?: string;
  value: number;
  min?: number;
  max?: number;
  onChange: (next: number) => void;
}

export function DurationSlider({
  label = "Scene Duration",
  value,
  min = 1,
  max = 10,
  onChange,
}: Props) {
  const [trackWidth, setTrackWidth] = useState(0);
  const trackWidthRef = useRef(0);
  const onChangeRef = useRef(onChange);
  onChangeRef.current = onChange;

  const clamped = Math.max(min, Math.min(max, Math.round(value)));
  const ratio = (clamped - min) / Math.max(1, max - min);

  const updateFromX = (x: number) => {
    const w = trackWidthRef.current;
    if (w <= 0) return;
    const pct = Math.max(0, Math.min(1, x / w));
    const snapped = Math.round(min + pct * (max - min));
    onChangeRef.current(snapped);
  };

  const panResponder = useRef(
    PanResponder.create({
      onStartShouldSetPanResponder: () => true,
      onMoveShouldSetPanResponder: () => true,
      onPanResponderGrant: (evt) => updateFromX(evt.nativeEvent.locationX),
      onPanResponderMove: (evt) => updateFromX(evt.nativeEvent.locationX),
    })
  ).current;

  const thumbSize = 22;
  const thumbLeft = Math.max(
    0,
    Math.min(trackWidth - thumbSize, ratio * trackWidth - thumbSize / 2)
  );

  return (
    <View style={styles.wrap}>
      <View style={styles.header}>
        <Text style={styles.label}>{label}</Text>
        <View style={styles.badge}>
          <Text style={styles.badgeText}>{clamped}s</Text>
        </View>
      </View>

      <View
        style={styles.touchArea}
        onLayout={(e) => {
          const w = e.nativeEvent.layout.width;
          trackWidthRef.current = w;
          setTrackWidth(w);
        }}
        {...panResponder.panHandlers}
      >
        <View style={styles.track} pointerEvents="none">
          <View style={[styles.fill, { width: `${ratio * 100}%` }]} />
        </View>
        {trackWidth > 0 ? (
          <View
            pointerEvents="none"
            style={[styles.thumb, { left: thumbLeft }]}
          />
        ) : null}
      </View>

      <View style={styles.ticks}>
        <Text style={styles.tickText}>{min}s</Text>
        <Text style={styles.tickText}>{Math.round((min + max) / 2)}s</Text>
        <Text style={styles.tickText}>{max}s</Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: 4 },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  label: { color: colors.textMuted, fontSize: 13, fontWeight: "600" },
  badge: {
    backgroundColor: colors.primarySoft,
    borderColor: colors.primary,
    borderWidth: 1,
    borderRadius: radii.pill,
    paddingHorizontal: 10,
    paddingVertical: 2,
  },
  badgeText: { color: colors.text, fontSize: 13, fontWeight: "700" },
  touchArea: {
    height: 34,
    justifyContent: "center",
    position: "relative",
  },
  track: {
    height: 8,
    backgroundColor: colors.surfaceAlt,
    borderRadius: radii.pill,
    overflow: "hidden",
  },
  fill: {
    height: "100%",
    backgroundColor: colors.primary,
    borderRadius: radii.pill,
  },
  thumb: {
    position: "absolute",
    width: 22,
    height: 22,
    borderRadius: 11,
    backgroundColor: colors.text,
    borderWidth: 3,
    borderColor: colors.primary,
  },
  ticks: {
    flexDirection: "row",
    justifyContent: "space-between",
  },
  tickText: {
    color: colors.textMuted,
    fontSize: 11,
  },
});
