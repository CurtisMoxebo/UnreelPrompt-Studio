import React, { useEffect, useState } from "react";
import {
  Alert,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
} from "react-native";
import * as Device from "expo-device";
import * as DocumentPicker from "expo-document-picker";
import * as ImagePicker from "expo-image-picker";
import { Stack, useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Ionicons } from "@expo/vector-icons";
import { api } from "../../src/api/client";
import { AspectRatioSelector } from "../../src/components/AspectRatioSelector";
import { DropdownSelector } from "../../src/components/DropdownSelector";
import { DurationSlider } from "../../src/components/DurationSlider";
import { JsonImportModal } from "../../src/components/JsonImportModal";
import { PrimaryButton } from "../../src/components/PrimaryButton";
import { PromptResourceModal } from "../../src/components/PromptResourceModal";
import {
  clearPersonalizedDraft,
  loadPersonalizedDraft,
  savePersonalizedDraft,
} from "../../src/services/drafts";
import { colors, radii, spacing } from "../../src/theme/tokens";
import type {
  AspectRatio,
  PersonalizedClipInput,
  PersonalizedResourceInput,
  ResourceKind,
} from "../../src/types";
import { MAX_CLIP_SECONDS, validatePersonalizedInput } from "../../src/utils/validation";

export default function PersonalizedVideoScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const [title, setTitle] = useState("");
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>("9:16");
  const [styleGuide, setStyleGuide] = useState("");
  const [resources, setResources] = useState<PersonalizedResourceInput[]>([]);
  const [clips, setClips] = useState<PersonalizedClipInput[]>([
    { script: "", duration_seconds: 5, resource_ids: [], use_previous_frame: false },
  ]);
  const [promptModalOpen, setPromptModalOpen] = useState(false);
  const [jsonModalOpen, setJsonModalOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [hydrated, setHydrated] = useState(false);
  const [submitLabel, setSubmitLabel] = useState<string>("Generate Video");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    loadPersonalizedDraft()
      .then((draft) => {
        if (draft) {
          setTitle(draft.title ?? "");
          setAspectRatio(draft.aspectRatio ?? "9:16");
          setStyleGuide(draft.styleGuide ?? "");
          setResources(Array.isArray(draft.resources) ? draft.resources : []);
          if (Array.isArray(draft.clips) && draft.clips.length > 0) {
            setClips(draft.clips);
          }
        }
      })
      .finally(() => setHydrated(true));
  }, []);

  useEffect(() => {
    if (!hydrated) return;
    savePersonalizedDraft({ title, aspectRatio, styleGuide, resources, clips });
  }, [hydrated, title, aspectRatio, styleGuide, resources, clips]);

  const addLocalMediaItems = (
    items: Array<{ uri: string; name: string; mimeType: string; kind: ResourceKind }>
  ) => {
    if (items.length === 0) return;
    const now = Date.now();
    setResources((prev) => [
      ...prev,
      ...items.map((item, i) => ({
        resource_id: `res_${now}_${prev.length + i + 1}`,
        kind: item.kind,
        label: item.name,
        local_uri: item.uri,
        mime_type: item.mimeType,
      })),
    ]);
  };

  const pickPhotoOrVideo = async () => {
    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ["images", "videos"],
      allowsMultipleSelection: true,
      quality: 0.85,
    });
    if (result.canceled || !result.assets.length) return;
    const items = result.assets.map((asset, idx) => {
      const kind: ResourceKind = asset.type === "video" ? "video" : "image";
      const ext = kind === "video" ? "mp4" : "png";
      const name = asset.fileName || `${kind}_${Date.now()}_${idx + 1}.${ext}`;
      const mime = asset.mimeType || (kind === "video" ? "video/mp4" : "image/png");
      return { uri: asset.uri, name, mimeType: mime, kind };
    });
    addLocalMediaItems(items);
  };

  const pickAudioOrFile = async () => {
    const result = await DocumentPicker.getDocumentAsync({
      type: ["audio/*", "image/*", "video/*"],
      multiple: true,
      copyToCacheDirectory: true,
    });
    if (result.canceled || !result.assets.length) return;
    const items = result.assets.map((asset, idx) => {
      const mime = asset.mimeType || "application/octet-stream";
      const kind: ResourceKind = mime.startsWith("audio/")
        ? "audio"
        : mime.startsWith("video/")
          ? "video"
          : "image";
      return {
        uri: asset.uri,
        name: asset.name || `media_${Date.now()}_${idx + 1}`,
        mimeType: mime,
        kind,
      };
    });
    addLocalMediaItems(items);
  };

  const handleAddMedia = () => {
    Alert.alert("Add Media", "Pick a photo, video, or audio file from your device:", [
      { text: "Photo / Video (Gallery)", onPress: pickPhotoOrVideo },
      { text: "Audio / Media File", onPress: pickAudioOrFile },
      { text: "Cancel", style: "cancel" },
    ]);
  };

  const handleSavePromptResource = (label: string, prompt: string) => {
    setResources((prev) => [
      ...prev,
      {
        resource_id: `res_${Date.now()}_${prev.length + 1}`,
        kind: "prompt",
        label,
        prompt,
      },
    ]);
  };

  const removeResource = (id: string) => {
    setResources((prev) => prev.filter((r) => r.resource_id !== id));
    setClips((prev) =>
      prev.map((c) => ({ ...c, resource_ids: c.resource_ids.filter((rid) => rid !== id) }))
    );
  };

  const addClip = () => {
    setClips((prev) => [
      ...prev,
      {
        script: "",
        duration_seconds: 5,
        resource_ids: [],
        use_previous_frame: prev.length > 0,
      },
    ]);
  };

  const updateClip = (index: number, patch: Partial<PersonalizedClipInput>) => {
    setClips((prev) => prev.map((c, i) => (i === index ? { ...c, ...patch } : c)));
  };

  const setClipResources = (clipIndex: number, resourceIds: string[]) => {
    setClips((prev) =>
      prev.map((c, i) =>
        i === clipIndex ? { ...c, resource_ids: resourceIds } : c
      )
    );
  };

  const removeClip = (index: number) => {
    if (clips.length <= 1) return;
    setClips((prev) => prev.filter((_, i) => i !== index));
  };

  const handleClearForm = () => {
    Alert.alert("Clear Form", "Remove title, resources, and all clips?", [
      { text: "Cancel", style: "cancel" },
      {
        text: "Clear All",
        style: "destructive",
        onPress: async () => {
          setTitle("");
          setAspectRatio("9:16");
          setStyleGuide("");
          setResources([]);
          setClips([
            {
              script: "",
              duration_seconds: 5,
              resource_ids: [],
              use_previous_frame: false,
            },
          ]);
          await clearPersonalizedDraft();
        },
      },
    ]);
  };

  const handleGenerate = async () => {
    const err = validatePersonalizedInput(title, clips, resources);
    if (err) {
      Alert.alert("Check your clips", err);
      return;
    }
    setSubmitting(true);
    try {
      const toUpload = resources.filter(
        (r) => r.kind !== "prompt" && !r.object_key && r.local_uri
      );
      const uploadedKeys: Record<string, string> = {};
      for (let i = 0; i < toUpload.length; i++) {
        const res = toUpload[i];
        setSubmitLabel(`Uploading media ${i + 1}/${toUpload.length}...`);
        const uploaded = await api.uploadResource(
          res.local_uri!,
          res.label || `${res.kind}_${i + 1}`,
          res.mime_type || "application/octet-stream"
        );
        uploadedKeys[res.resource_id] = uploaded.object_key;
      }

      setSubmitLabel("Starting generation...");
      const preparedResources = resources.map(({ local_uri: _u, mime_type: _m, ...rest }) => ({
        ...rest,
        object_key: rest.object_key || uploadedKeys[rest.resource_id],
      }));

      const job = await api.startPersonalizedVideo({
        title: title.trim(),
        aspect_ratio: aspectRatio,
        style_guide: styleGuide.trim(),
        resources: preparedResources,
        clips,
        phone_model: Device.modelName || `${Device.brand || "Mobile"} Device`,
      });
      router.replace({ pathname: "/generate/progress", params: { jobId: job.job_id } });
    } catch (e) {
      Alert.alert("Could not start generation", (e as Error).message);
    } finally {
      setSubmitting(false);
      setSubmitLabel("Generate Video");
    }
  };

  return (
    <KeyboardAvoidingView
      style={styles.root}
      behavior={Platform.OS === "ios" ? "padding" : "height"}
      keyboardVerticalOffset={Platform.OS === "ios" ? 96 : 0}
    >
      <Stack.Screen
        options={{
          headerRight: () => (
            <Pressable
              onPress={() => setMenuOpen(true)}
              hitSlop={10}
              style={styles.headerMenuBtn}
            >
              <Ionicons name="ellipsis-vertical" size={22} color={colors.text} />
            </Pressable>
          ),
        }}
      />

      <ScrollView
        style={styles.screen}
        contentContainerStyle={styles.content}
        keyboardShouldPersistTaps="handled"
        automaticallyAdjustKeyboardInsets
      >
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

        <View style={styles.field}>
          <Text style={styles.label}>Style & Voice Guide (Optional)</Text>
          <TextInput
            style={[styles.input, styles.multiline]}
            multiline
            value={styleGuide}
            onChangeText={setStyleGuide}
            placeholder="Lock consistent lighting, visual style, character outfits, and speaker voices across every clip..."
            placeholderTextColor={colors.textMuted}
          />
        </View>

        {/* Resources section: Media (photo/video/audio) or Prompt modal */}
        <View style={styles.card}>
          <Text style={styles.sectionTitle}>Resources ({resources.length})</Text>
          <View style={styles.row}>
            <PrimaryButton
              label="+ Media"
              variant="secondary"
              disabled={submitting}
              onPress={handleAddMedia}
              style={styles.flex}
            />
            <PrimaryButton
              label="+ Prompt"
              variant="secondary"
              disabled={submitting}
              onPress={() => setPromptModalOpen(true)}
              style={styles.flex}
            />
          </View>

          {resources.map((res, rIdx) => (
            <View key={res.resource_id} style={styles.resourceRow}>
              <View style={styles.numBadge}>
                <Text style={styles.numBadgeText}>#{rIdx + 1}</Text>
              </View>
              <View style={{ flex: 1 }}>
                <Text style={styles.resTitle}>
                  [{res.kind.toUpperCase()}] {res.label}
                </Text>
                {res.prompt ? (
                  <Text style={styles.muted} numberOfLines={2}>
                    {res.prompt}
                  </Text>
                ) : null}
              </View>
              <Pressable onPress={() => removeResource(res.resource_id)} hitSlop={8}>
                <Ionicons name="trash-outline" size={20} color={colors.danger} />
              </Pressable>
            </View>
          ))}
        </View>

        {/* Clips section */}
        <View style={styles.clipsHeader}>
          <Text style={styles.sectionTitle}>Clip Scripts ({clips.length})</Text>
          <PrimaryButton label="+ Add Clip" variant="secondary" onPress={addClip} />
        </View>

        {clips.map((clip, idx) => (
          <View key={idx} style={styles.card}>
            <View style={styles.clipsHeader}>
              <Text style={styles.label}>Clip {idx + 1}</Text>
              {clips.length > 1 ? (
                <Pressable onPress={() => removeClip(idx)} hitSlop={8}>
                  <Ionicons name="close-circle-outline" size={22} color={colors.danger} />
                </Pressable>
              ) : null}
            </View>

            <TextInput
              style={[styles.input, styles.multiline]}
              multiline
              placeholder="Describe visual action, dialogue, and sound effects..."
              placeholderTextColor={colors.textMuted}
              value={clip.script}
              onChangeText={(txt) => updateClip(idx, { script: txt })}
            />

            <DurationSlider
              value={clip.duration_seconds}
              min={1}
              max={MAX_CLIP_SECONDS}
              onChange={(val) => updateClip(idx, { duration_seconds: val })}
            />

            {idx > 0 ? (
              <View style={styles.clipsHeader}>
                <Text style={styles.muted}>Use last frame from Clip {idx}</Text>
                <Switch
                  value={clip.use_previous_frame}
                  onValueChange={(val) => updateClip(idx, { use_previous_frame: val })}
                />
              </View>
            ) : null}

            {resources.length > 0 ? (
              <DropdownSelector
                multi
                label="Resources for this Clip"
                selected={clip.resource_ids}
                placeholder="None (text-only)"
                options={resources.map((r, rIdx) => ({
                  id: r.resource_id,
                  label: `#${rIdx + 1} [${r.kind.toUpperCase()}] ${r.label || r.resource_id}`,
                }))}
                onChange={(rids) => setClipResources(idx, rids)}
              />
            ) : (
              <Text style={styles.muted}>
                Add resources above to pick ones for this clip.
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
          label={submitLabel}
          onPress={handleGenerate}
          loading={submitting}
        />
      </View>

      <PromptResourceModal
        visible={promptModalOpen}
        defaultLabel={`AI Image ${resources.length + 1}`}
        onClose={() => setPromptModalOpen(false)}
        onSave={handleSavePromptResource}
      />

      <JsonImportModal
        visible={jsonModalOpen}
        existingResources={resources}
        onClose={() => setJsonModalOpen(false)}
        onApply={(data) => {
          setTitle(data.title);
          setAspectRatio(data.aspectRatio);
          setStyleGuide(data.styleGuide);
          setResources(data.resources);
          setClips(data.clips);
        }}
      />

      <Modal
        visible={menuOpen}
        transparent
        animationType="fade"
        onRequestClose={() => setMenuOpen(false)}
      >
        <Pressable style={styles.menuBackdrop} onPress={() => setMenuOpen(false)}>
          <View
            style={[
              styles.menuBox,
              { top: Platform.OS === "ios" ? insets.top + 44 : 52 },
            ]}
          >
            <Pressable
              style={({ pressed }) => [styles.menuItem, pressed && styles.menuItemPressed]}
              onPress={() => {
                setMenuOpen(false);
                setJsonModalOpen(true);
              }}
            >
              <Ionicons name="code-slash-outline" size={18} color={colors.accent} />
              <Text style={styles.menuItemText}>Import from JSON</Text>
            </Pressable>
            <View style={styles.menuDivider} />
            <Pressable
              style={({ pressed }) => [styles.menuItem, pressed && styles.menuItemPressed]}
              onPress={() => {
                setMenuOpen(false);
                handleClearForm();
              }}
            >
              <Ionicons name="trash-outline" size={18} color={colors.danger} />
              <Text style={[styles.menuItemText, { color: colors.danger }]}>Clear Form</Text>
            </Pressable>
          </View>
        </Pressable>
      </Modal>
    </KeyboardAvoidingView>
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
  headerMenuBtn: { paddingHorizontal: 6, paddingVertical: 4 },
  menuBackdrop: {
    flex: 1,
    backgroundColor: "rgba(0, 0, 0, 0.35)",
  },
  menuBox: {
    position: "absolute",
    right: spacing.md,
    minWidth: 200,
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    overflow: "hidden",
    ...Platform.select({
      ios: {
        shadowColor: "#000",
        shadowOffset: { width: 0, height: 8 },
        shadowOpacity: 0.4,
        shadowRadius: 14,
      },
      android: { elevation: 12 },
    }),
  },
  menuItem: {
    flexDirection: "row",
    alignItems: "center",
    gap: spacing.sm,
    paddingHorizontal: spacing.md,
    paddingVertical: 14,
  },
  menuItemPressed: { backgroundColor: colors.surfaceAlt },
  menuItemText: { color: colors.text, fontSize: 15, fontWeight: "600" },
  menuDivider: { height: 1, backgroundColor: colors.border },
  clipsHeader: {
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
  numBadge: {
    backgroundColor: colors.primarySoft,
    borderColor: colors.primary,
    borderWidth: 1,
    borderRadius: radii.pill,
    paddingHorizontal: 8,
    paddingVertical: 2,
  },
  numBadgeText: { color: colors.text, fontSize: 11, fontWeight: "800" },
});
