import React, { useState } from "react";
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
import * as Clipboard from "expo-clipboard";
import { colors, radii, spacing } from "../theme/tokens";
import type { PersonalizedResourceInput } from "../types";
import {
  PERSONALIZED_JSON_TEMPLATE,
  parsePersonalizedJson,
  type ParsedPersonalizedImport,
} from "../utils/jsonImport";
import { PrimaryButton } from "./PrimaryButton";

interface Props {
  visible: boolean;
  existingResources: PersonalizedResourceInput[];
  onClose: () => void;
  onApply: (data: ParsedPersonalizedImport) => void;
}

export function JsonImportModal({
  visible,
  existingResources,
  onClose,
  onApply,
}: Props) {
  const [text, setText] = useState(PERSONALIZED_JSON_TEMPLATE);
  const [copied, setCopied] = useState(false);

  const handleCopyTemplate = async () => {
    await Clipboard.setStringAsync(PERSONALIZED_JSON_TEMPLATE);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handlePasteClipboard = async () => {
    const pasted = await Clipboard.getStringAsync();
    if (!pasted) {
      Alert.alert("Clipboard Empty", "Copy your JSON first, then tap Paste.");
      return;
    }
    setText(pasted);
  };

  const handleValidate = () => {
    const result = parsePersonalizedJson(text, existingResources);
    if (!result.ok) {
      Alert.alert("Invalid JSON", result.error);
      return;
    }
    onApply(result.data);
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
        behavior={Platform.OS === "ios" ? "padding" : "height"}
        style={styles.backdrop}
      >
        <View style={styles.sheet}>
          <View style={styles.header}>
            <Text style={styles.title}>Import from JSON</Text>
            <Pressable onPress={onClose} hitSlop={10}>
              <Ionicons name="close" size={24} color={colors.textMuted} />
            </Pressable>
          </View>

          <Text style={styles.hint}>
            Use resource numbers (1 = first resource, 2 = second, etc.). Currently{" "}
            {existingResources.length} resource(s) added.
          </Text>

          <View style={styles.toolbar}>
            <Pressable
              onPress={handleCopyTemplate}
              style={styles.toolBtn}
            >
              <Text style={styles.toolText}>
                {copied ? "Copied ✓" : "Copy Template"}
              </Text>
            </Pressable>
            <Pressable
              onPress={handlePasteClipboard}
              style={styles.toolBtn}
            >
              <Text style={styles.toolText}>Paste</Text>
            </Pressable>
            <Pressable
              onPress={() => setText(PERSONALIZED_JSON_TEMPLATE)}
              style={styles.toolBtn}
            >
              <Text style={styles.toolText}>Reset</Text>
            </Pressable>
            <Pressable onPress={() => setText("")} style={styles.toolBtn}>
              <Text style={styles.toolText}>Clear</Text>
            </Pressable>
          </View>

          <TextInput
            style={styles.editor}
            multiline
            scrollEnabled
            maxLength={undefined}
            autoCapitalize="none"
            autoCorrect={false}
            spellCheck={false}
            value={text}
            onChangeText={setText}
            placeholder="Paste your JSON here..."
            placeholderTextColor={colors.textMuted}
          />

          <View style={styles.actions}>
            <PrimaryButton
              label="Cancel"
              variant="secondary"
              onPress={onClose}
              style={styles.btn}
            />
            <PrimaryButton
              label="Validate & Fill"
              onPress={handleValidate}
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
    backgroundColor: "rgba(0, 0, 0, 0.78)",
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
    maxHeight: "88%",
  },
  header: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  title: { color: colors.text, fontSize: 18, fontWeight: "800" },
  hint: { color: colors.textMuted, fontSize: 12, lineHeight: 17 },
  toolbar: { flexDirection: "row", flexWrap: "wrap", gap: spacing.xs },
  toolBtn: {
    backgroundColor: colors.surfaceAlt,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.pill,
    paddingHorizontal: 12,
    paddingVertical: 5,
  },
  toolText: { color: colors.accent, fontSize: 12, fontWeight: "600" },
  editor: {
    backgroundColor: colors.bg,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    color: colors.text,
    padding: spacing.md,
    minHeight: 240,
    maxHeight: 340,
    textAlignVertical: "top",
    fontSize: 13,
    fontFamily: Platform.OS === "ios" ? "Menlo" : "monospace",
  },
  actions: {
    flexDirection: "row",
    gap: spacing.sm,
    marginTop: spacing.xs,
  },
  btn: { flex: 1 },
});
