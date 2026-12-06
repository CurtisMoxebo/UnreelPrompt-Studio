import React, { useEffect, useRef } from "react";
import { Animated, Image, StyleSheet, Text, View } from "react-native";
import { colors, spacing } from "../theme/tokens";

interface Props {
  visible: boolean;
  onFadeComplete?: () => void;
}

export function LaunchScreen({ visible, onFadeComplete }: Props) {
  const opacity = useRef(new Animated.Value(1)).current;
  const scale = useRef(new Animated.Value(0.92)).current;

  useEffect(() => {
    Animated.spring(scale, {
      toValue: 1,
      friction: 6,
      tension: 70,
      useNativeDriver: true,
    }).start();
  }, [scale]);

  useEffect(() => {
    if (!visible) {
      Animated.timing(opacity, {
        toValue: 0,
        duration: 320,
        useNativeDriver: true,
      }).start(() => onFadeComplete?.());
    }
  }, [visible, opacity, onFadeComplete]);

  return (
    <Animated.View
      pointerEvents={visible ? "auto" : "none"}
      style={[styles.overlay, { opacity }]}
    >
      <Animated.View style={[styles.center, { transform: [{ scale }] }]}>
        <View style={styles.iconFrame}>
          <Image
            source={require("../../assets/splash-icon.png")}
            style={styles.icon}
            resizeMode="cover"
          />
        </View>
        <Text style={styles.title}>UnreelPrompt Studio</Text>
        <Text style={styles.tagline}>AI Video &amp; Sound, Direct from Your Pocket</Text>
      </Animated.View>
    </Animated.View>
  );
}

const styles = StyleSheet.create({
  overlay: {
    position: "absolute",
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
    backgroundColor: colors.bg,
    alignItems: "center",
    justifyContent: "center",
    zIndex: 999,
  },
  center: {
    alignItems: "center",
    gap: spacing.sm,
  },
  iconFrame: {
    width: 112,
    height: 112,
    borderRadius: 28,
    overflow: "hidden",
    borderWidth: 1,
    borderColor: colors.border,
    marginBottom: spacing.xs,
  },
  icon: {
    width: "100%",
    height: "100%",
  },
  title: {
    color: colors.text,
    fontSize: 24,
    fontWeight: "800",
    letterSpacing: 0.3,
  },
  tagline: {
    color: colors.textMuted,
    fontSize: 13,
    fontWeight: "500",
  },
});
