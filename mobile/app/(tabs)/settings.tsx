import React, { useEffect, useState } from "react";
import { Alert, KeyboardAvoidingView, Platform, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { getApiBaseUrl, setApiBaseUrl } from "../../src/api/client";
import { PrimaryButton } from "../../src/components/PrimaryButton";
import { useAuth } from "../../src/context/AuthContext";
import { colors, radii, spacing } from "../../src/theme/tokens";

export default function SettingsScreen() {
  const { user, signOut } = useAuth();
  const [apiUrl, setApiUrl] = useState("");

  useEffect(() => {
    getApiBaseUrl().then(setApiUrl);
  }, []);

  const handleSaveUrl = async () => {
    if (!apiUrl.trim().startsWith("http")) {
      Alert.alert("Invalid URL", "Backend URL must start with http:// or https://");
      return;
    }
    await setApiBaseUrl(apiUrl.trim());
    Alert.alert("Saved", "Backend URL updated.");
  };

  return (
    <KeyboardAvoidingView
      style={styles.screen}
      behavior={Platform.OS === "ios" ? "padding" : "height"}
    >
      <ScrollView
        contentContainerStyle={styles.content}
        keyboardShouldPersistTaps="handled"
        automaticallyAdjustKeyboardInsets
      >
      <View style={styles.section}>
        <Text style={styles.sectionTitle}>Account</Text>
        <Text style={styles.label}>Username</Text>
        <Text style={styles.value}>{user?.username}</Text>
        <Text style={styles.label}>Email</Text>
        <Text style={styles.value}>{user?.email}</Text>
      </View>

      <View style={styles.section}>
        <Text style={styles.sectionTitle}>Backend Server</Text>
        <Text style={styles.hint}>
          Use your computer&apos;s LAN IP (e.g. http://192.168.1.50:8000) when testing with Expo Go.
        </Text>
        <TextInput
          style={styles.input}
          value={apiUrl}
          onChangeText={setApiUrl}
          autoCapitalize="none"
          autoCorrect={false}
          placeholder="http://192.168.1.50:8000"
          placeholderTextColor={colors.textMuted}
        />
        <PrimaryButton label="Save Server URL" variant="secondary" onPress={handleSaveUrl} />
      </View>

      <PrimaryButton label="Sign Out" variant="danger" onPress={signOut} />
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  content: { padding: spacing.lg, paddingBottom: 110, gap: spacing.lg },
  section: {
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.lg,
    padding: spacing.lg,
    gap: spacing.sm,
  },
  sectionTitle: { color: colors.text, fontSize: 18, fontWeight: "700", marginBottom: 4 },
  label: { color: colors.textMuted, fontSize: 12 },
  value: { color: colors.text, fontSize: 16, fontWeight: "600", marginBottom: 6 },
  hint: { color: colors.textMuted, fontSize: 13 },
  input: {
    backgroundColor: colors.bg,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    color: colors.text,
    paddingHorizontal: spacing.md,
    paddingVertical: 11,
    fontSize: 14,
  },
});
