import React, { useEffect, useState } from "react";
import {
  Alert,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { colors, radii, spacing } from "../theme/tokens";
import { PrimaryButton } from "./PrimaryButton";

interface Props {
  visible: boolean;
  defaultLabel: string;
  onClose: () => void;
  onSave: (label: string, prompt: string) => void;
}

export function PromptResourceModal({
  visible,
  defaultLabel,
  onClose,
  onSave,
}: Props) {
  const [label, setLabel] = useState("");
  const [prompt, setPrompt] = useState("");

  useEffect(() => {
    if (visible) {
      setLabel("");
      setPrompt("");
    }
  }, [visible]);

  const handleSave = () => {
    if (!prompt.trim()) {
      Alert.alert("Empty prompt", "Please write a description for the AI image.");
      return;
    }
    onSave(label.trim() || defaultLabel, prompt.trim());
    onClose();
  };

  return (
    <Modal
      visible={visible}
      transparent
      animationType="slide"
      onRequestClose={onClose}
    >
      <KeyboardAvoidingView
        behavior={Platform.OS === "ios" ? "padding" : undefined}
        style={styles.backdrop}
      >
        <View style={styles.sheet}>
          <View style={styles.header}>
            <Text style={styles.title}>New AI Prompt Resource</Text>
            <Pressable onPress={onClose} hitSlop={10}>
              <Ionicons name="close" size={24} color={colors.textMuted} />
            </Pressable>
          </View>

          <Text style={styles.fieldLabel}>Name (optional)</Text>
          <TextInput
            style={styles.input}
            placeholder={defaultLabel}
            placeholderTextColor={colors.textMuted}
            value={label}
            onChangeText={setLabel}
          />

          <Text style={styles.fieldLabel}>Prompt</Text>
          <TextInput
            style={[styles.input, styles.bigBox]}
            multiline
            placeholder="Describe the character, outfit, lighting, location, or style in detail..."
            placeholderTextColor={colors.textMuted}
            value={prompt}
            onChangeText={setPrompt}
            autoFocus
          />

          <View style={styles.actions}>
            <PrimaryButton
              label="Cancel"
              variant="secondary"
              onPress={onClose}
              style={styles.btn}
            />
            <PrimaryButton
              label="Add Prompt"
              onPress={handleSave}
              style={styles.btn}
            />
          </View>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: "rgba(0, 0, 0, 0.75)",
    justifyContent: "flex-end",
  },
  sheet: {
    backgroundColor: colors.surface,
    borderTopLeftRadius: radii.lg,
    borderTopRightRadius: radii.lg,
    borderTopWidth: 1,
    borderColor: colors.border,
    padding: spacing.lg,
    paddingBottom: spacing.xl,
    gap: spacing.sm,
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: spacing.xs,
  },
  title: { color: colors.text, fontSize: 18, fontWeight: "800" },
  fieldLabel: { color: colors.textMuted, fontSize: 13, fontWeight: "600" },
  input: {
    backgroundColor: colors.bg,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    color: colors.text,
    paddingHorizontal: spacing.md,
    paddingVertical: 12,
    fontSize: 15,
  },
  bigBox: {
    minHeight: 180,
    textAlignVertical: "top",
  },
  actions: {
    flexDirection: "row",
    gap: spacing.sm,
    marginTop: spacing.sm,
  },
  btn: { flex: 1 },
});
