import React from "react";
import { Alert, ScrollView, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { OptionCard } from "../../src/components/OptionCard";
import { useAuth } from "../../src/context/AuthContext";
import { colors, spacing } from "../../src/theme/tokens";

export default function HomeScreen() {
  const router = useRouter();
  const { user } = useAuth();

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <View style={styles.header}>
        <Text style={styles.greeting}>Hey, {user?.username || "Creator"}</Text>
        <Text style={styles.subtitle}>Choose how you want to create your next AI video</Text>
      </View>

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
  list: { gap: spacing.md },
});
