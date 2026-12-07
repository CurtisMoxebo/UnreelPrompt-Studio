import React, { useState } from "react";
import {
  Alert,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
} from "react-native";
import * as Device from "expo-device";
import * as ImagePicker from "expo-image-picker";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Ionicons } from "@expo/vector-icons";
import { api } from "../../src/api/client";
import { AspectRatioSelector } from "../../src/components/AspectRatioSelector";
import { DropdownSelector } from "../../src/components/DropdownSelector";
import { PrimaryButton } from "../../src/components/PrimaryButton";
import { colors, radii, spacing } from "../../src/theme/tokens";
import type {
  AspectRatio,
  PersonalizedResourceInput,
  PersonalizedSceneInput,
} from "../../src/types";
import { MAX_SCENE_SECONDS, validatePersonalizedInput } from "../../src/utils/validation";

export default function PersonalizedVideoScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const [title, setTitle] = useState("My Personalized Video");
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>("9:16");
  const [resources, setResources] = useState<PersonalizedResourceInput[]>([]);
  const [scenes, setScenes] = useState<PersonalizedSceneInput[]>([
    { script: "", duration_seconds: 5, resource_ids: [], use_previous_frame: false },
  ]);
  const [promptResLabel, setPromptResLabel] = useState("");
  const [promptResText, setPromptResText] = useState("");
  const [uploading, setUploading] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const pickMediaResource = async (kind: "image" | "video") => {
    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: kind === "image" ? ["images"] : ["videos"],
      quality: 0.85,
    });
    if (result.canceled || !result.assets[0]) return;
    const asset = result.assets[0];
    setUploading(true);
    try {
      const ext = kind === "image" ? "png" : "mp4";
      const name = asset.fileName || `resource_${Date.now()}.${ext}`;
      const mime = asset.mimeType || (kind === "image" ? "image/png" : "video/mp4");
      const uploaded = await api.uploadResource(asset.uri, name, mime);
      const id = `res_${resources.length + 1}`;
      setResources((prev) => [
        ...prev,
        {
          resource_id: id,
          kind,
          label: name,
          object_key: uploaded.object_key,
          local_uri: asset.uri,
        },
      ]);
    } catch (err) {
      Alert.alert("Upload failed", (err as Error).message);
    } finally {
      setUploading(false);
    }
  };

  const addPromptResource = () => {
    if (!promptResText.trim()) {
      Alert.alert("Missing prompt", "Describe the image you want the AI to generate.");
      return;
    }
    const id = `res_${resources.length + 1}`;
    setResources((prev) => [
      ...prev,
      {
        resource_id: id,
        kind: "prompt",
        label: promptResLabel.trim() || `AI Image ${prev.length + 1}`,
        prompt: promptResText.trim(),
      },
    ]);
    setPromptResLabel("");
    setPromptResText("");
  };

  const removeResource = (id: string) => {
    setResources((prev) => prev.filter((r) => r.resource_id !== id));
    setScenes((prev) =>
      prev.map((s) => ({ ...s, resource_ids: s.resource_ids.filter((rid) => rid !== id) }))
    );
  };

  const addScene = () => {
    setScenes((prev) => [
      ...prev,
      {
        script: "",
        duration_seconds: 5,
        resource_ids: [],
        use_previous_frame: prev.length > 0,
      },
    ]);
  };

  const updateScene = (index: number, patch: Partial<PersonalizedSceneInput>) => {
    setScenes((prev) => prev.map((s, i) => (i === index ? { ...s, ...patch } : s)));
  };

  const selectSceneResource = (sceneIndex: number, resourceId: string) => {
    setScenes((prev) =>
      prev.map((s, i) =>
        i === sceneIndex
          ? { ...s, resource_ids: resourceId ? [resourceId] : [] }
          : s
      )
    );
  };

  const removeScene = (index: number) => {
    if (scenes.length <= 1) return;
    setScenes((prev) => prev.filter((_, i) => i !== index));
  };

  const handleGenerate = async () => {
    const err = validatePersonalizedInput(title, scenes, resources);
    if (err) {
      Alert.alert("Check your scenes", err);
      return;
    }
    setSubmitting(true);
    try {
      const job = await api.startPersonalizedVideo({
        title: title.trim(),
        aspect_ratio: aspectRatio,
        resources: resources.map(({ local_uri: _u, ...rest }) => rest),
        scenes,
        phone_model: Device.modelName || `${Device.brand || "Mobile"} Device`,
      });
      router.replace({ pathname: "/generate/progress", params: { jobId: job.job_id } });
    } catch (e) {
      Alert.alert("Could not start generation", (e as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <View style={styles.root}>
      <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <View style={styles.field}>
        <Text style={styles.label}>Video Title</Text>
        <TextInput
          style={styles.input}
          value={title}
          onChangeText={setTitle}
          placeholder="Give your video a title"
          placeholderTextColor={colors.textMuted}
        />
      </View>

      <AspectRatioSelector
        selected={aspectRatio}
        onChange={setAspectRatio}
      />

      {/* Resources section */}
      <View style={styles.card}>
        <Text style={styles.sectionTitle}>Resources (Characters, Settings, Media)</Text>
        <View style={styles.row}>
          <PrimaryButton
            label={uploading ? "Uploading..." : "+ Image"}
            variant="secondary"
            loading={uploading}
            onPress={() => pickMediaResource("image")}
            style={styles.flex}
          />
          <PrimaryButton
            label="+ Video"
            variant="secondary"
            disabled={uploading}
            onPress={() => pickMediaResource("video")}
            style={styles.flex}
          />
        </View>

        <TextInput
          style={styles.input}
          placeholder="AI Image label (e.g. Main Hero)"
          placeholderTextColor={colors.textMuted}
          value={promptResLabel}
          onChangeText={setPromptResLabel}
        />
        <TextInput
          style={styles.input}
          placeholder="Or describe an image for AI to generate..."
          placeholderTextColor={colors.textMuted}
          value={promptResText}
          onChangeText={setPromptResText}
        />
        <PrimaryButton label="+ Add AI Image Prompt Resource" variant="secondary" onPress={addPromptResource} />

        {resources.map((res) => (
          <View key={res.resource_id} style={styles.resourceRow}>
            <View style={{ flex: 1 }}>
              <Text style={styles.resTitle}>
                [{res.kind.toUpperCase()}] {res.label}
              </Text>
              {res.prompt ? <Text style={styles.muted}>{res.prompt}</Text> : null}
            </View>
            <Pressable onPress={() => removeResource(res.resource_id)} hitSlop={8}>
              <Ionicons name="trash-outline" size={20} color={colors.danger} />
            </Pressable>
          </View>
        ))}
      </View>

      {/* Scenes section */}
      <View style={styles.scenesHeader}>
        <Text style={styles.sectionTitle}>Scene Scripts ({scenes.length})</Text>
        <PrimaryButton label="+ Add Scene" variant="secondary" onPress={addScene} />
      </View>

      {scenes.map((scene, idx) => (
        <View key={idx} style={styles.card}>
          <View style={styles.scenesHeader}>
            <Text style={styles.label}>Scene {idx + 1}</Text>
            {scenes.length > 1 ? (
              <Pressable onPress={() => removeScene(idx)} hitSlop={8}>
                <Ionicons name="close-circle-outline" size={22} color={colors.danger} />
              </Pressable>
            ) : null}
          </View>

          <TextInput
            style={[styles.input, styles.multiline]}
            multiline
            placeholder="Describe visual action, dialogue, and sound effects..."
            placeholderTextColor={colors.textMuted}
            value={scene.script}
            onChangeText={(txt) => updateScene(idx, { script: txt })}
          />

          <View style={styles.row}>
            <Text style={styles.muted}>Duration (max {MAX_SCENE_SECONDS}s):</Text>
            <TextInput
              style={[styles.input, styles.durInput]}
              keyboardType="numeric"
              value={String(scene.duration_seconds)}
              onChangeText={(v) => {
                const n = Number(v);
                updateScene(idx, { duration_seconds: Number.isFinite(n) ? n : 0 });
              }}
            />
          </View>

          {idx > 0 ? (
            <View style={styles.scenesHeader}>
              <Text style={styles.muted}>Use last frame from Scene {idx}</Text>
              <Switch
                value={scene.use_previous_frame}
                onValueChange={(val) => updateScene(idx, { use_previous_frame: val })}
              />
            </View>
          ) : null}

          {resources.length > 0 ? (
            <DropdownSelector
              label="Resource for this Scene"
              selected={scene.resource_ids[0] ?? ""}
              placeholder="None (text-only)"
              options={[
                { id: "", label: "None (text-only)" },
                ...resources.map((r) => ({
                  id: r.resource_id,
                  label: `[${r.kind.toUpperCase()}] ${r.label || r.resource_id}`,
                })),
              ]}
              onChange={(rid) => selectSceneResource(idx, rid)}
            />
          ) : (
            <Text style={styles.muted}>
              Add resources above to pick one for this scene.
            </Text>
          )}
        </View>
      ))}
      </ScrollView>

      <View
        style={[
          styles.footer,
          { paddingBottom: Math.max(insets.bottom + 14, 28) },
        ]}
      >
        <PrimaryButton
          label="Generate Video"
          onPress={handleGenerate}
          loading={submitting}
        />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: colors.bg },
  screen: { flex: 1 },
  content: { padding: spacing.lg, gap: spacing.lg, paddingBottom: 24 },
  footer: {
    paddingHorizontal: spacing.lg,
    paddingTop: spacing.sm,
    backgroundColor: colors.bg,
  },
  field: { gap: spacing.xs },
  card: {
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.lg,
    padding: spacing.md,
    gap: spacing.sm,
  },
  sectionTitle: { color: colors.text, fontSize: 17, fontWeight: "700" },
  label: { color: colors.text, fontSize: 15, fontWeight: "700" },
  muted: { color: colors.textMuted, fontSize: 13 },
  row: { flexDirection: "row", alignItems: "center", gap: spacing.sm },
  flex: { flex: 1 },
  scenesHeader: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
  },
  input: {
    backgroundColor: colors.bg,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    color: colors.text,
    paddingHorizontal: spacing.md,
    paddingVertical: 10,
    fontSize: 14,
  },
  multiline: { minHeight: 82, textAlignVertical: "top" },
  durInput: { width: 72, textAlign: "center" },
  resourceRow: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: colors.bg,
    borderRadius: radii.sm,
    padding: spacing.sm,
    gap: spacing.sm,
  },
  resTitle: { color: colors.text, fontSize: 13, fontWeight: "600" },
});
