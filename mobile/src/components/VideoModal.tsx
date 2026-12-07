import React, { useEffect, useState } from "react";
import {
  Alert,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { useVideoPlayer, VideoView } from "expo-video";
import { Ionicons } from "@expo/vector-icons";
import { colors, radii, spacing } from "../theme/tokens";
import type { VideoRecord } from "../types";
import { formatDuration } from "../utils/validation";
import { PrimaryButton } from "./PrimaryButton";

interface Props {
  video: VideoRecord | null;
  localUri: string | null;
  visible: boolean;
  onClose: () => void;
  onSaveTitle: (videoId: string, newTitle: string) => Promise<void>;
  onSaveToGallery: (video: VideoRecord, localUri: string | null) => Promise<void>;
  onShare: (localUri: string | null) => Promise<void>;
  onDelete: (videoId: string) => Promise<void>;
}

export function VideoModal({
  video,
  localUri,
  visible,
  onClose,
  onSaveTitle,
  onSaveToGallery,
  onShare,
  onDelete,
}: Props) {
  const [title, setTitle] = useState("");
  const [savingTitle, setSavingTitle] = useState(false);

  useEffect(() => {
    setTitle(video?.title ?? "");
  }, [video]);

  const playbackUri = localUri || video?.download_url || null;
  const player = useVideoPlayer(playbackUri, (p) => {
    p.loop = false;
  });

  if (!video) return null;

  const handleRename = async () => {
    if (!title.trim() || title.trim() === video.title) return;
    setSavingTitle(true);
    try {
      await onSaveTitle(video.id, title.trim());
    } finally {
      setSavingTitle(false);
    }
  };

  return (
    <Modal visible={visible} animationType="slide" transparent onRequestClose={onClose}>
      <KeyboardAvoidingView
        behavior={Platform.OS === "ios" ? "padding" : "height"}
        style={styles.backdrop}
      >
        <ScrollView
          style={{ flexGrow: 0 }}
          contentContainerStyle={styles.sheet}
          keyboardShouldPersistTaps="handled"
          bounces={false}
        >
          <View style={styles.topRow}>
            <Text style={styles.heading}>Video Preview</Text>
            <Pressable onPress={onClose} hitSlop={10}>
              <Ionicons name="close" size={26} color={colors.text} />
            </Pressable>
          </View>

          <View style={styles.playerWrap}>
            {playbackUri ? (
              <VideoView
                player={player}
                style={styles.player}
                nativeControls
                contentFit="contain"
              />
            ) : (
              <View style={styles.noVideo}>
                <Text style={styles.muted}>
                  Local copy not found on this device.
                </Text>
              </View>
            )}
          </View>

          <View style={styles.metaRow}>
            <Text style={styles.muted}>
              {video.video_type.replace("_", " ")} • {video.aspect_ratio} •{" "}
              {formatDuration(video.length_seconds)}
              {typeof video.estimated_cost_usd === "number"
                ? ` • ~$${video.estimated_cost_usd.toFixed(4)}`
                : ""}
            </Text>
          </View>

          <View style={styles.titleRow}>
            <TextInput
              value={title}
              onChangeText={setTitle}
              placeholder="Video title"
              placeholderTextColor={colors.textMuted}
              style={styles.input}
            />
            <PrimaryButton
              label="Rename"
              onPress={handleRename}
              loading={savingTitle}
              style={styles.renameBtn}
            />
          </View>

          <View style={styles.actionsGrid}>
            <PrimaryButton
              label="Save to Gallery"
              variant="secondary"
              onPress={() => onSaveToGallery(video, localUri)}
              style={styles.actionBtn}
            />
            <PrimaryButton
              label="Share"
              variant="secondary"
              onPress={() => onShare(localUri)}
              style={styles.actionBtn}
            />
          </View>

          <View style={styles.actionsGrid}>
            <PrimaryButton
              label="Post on Social (Soon)"
              variant="secondary"
              disabled
              onPress={() => Alert.alert("Coming Soon", "Direct social posting will be added in a future update.")}
              style={styles.actionBtn}
            />
            <PrimaryButton
              label="Delete"
              variant="danger"
              onPress={() =>
                Alert.alert("Delete Video", "Remove this video from your history and device?", [
                  { text: "Cancel", style: "cancel" },
                  { text: "Delete", style: "destructive", onPress: () => onDelete(video.id) },
                ])
              }
              style={styles.actionBtn}
            />
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.75)",
    justifyContent: "flex-end",
  },
  sheet: {
    backgroundColor: colors.bg,
    borderTopLeftRadius: radii.lg,
    borderTopRightRadius: radii.lg,
    borderColor: colors.border,
    borderTopWidth: 1,
    padding: spacing.lg,
    gap: spacing.md,
  },
  topRow: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
  },
  heading: { color: colors.text, fontSize: 19, fontWeight: "800" },
  playerWrap: {
    height: 240,
    backgroundColor: "#000",
    borderRadius: radii.md,
    overflow: "hidden",
  },
  player: { width: "100%", height: "100%" },
  noVideo: { flex: 1, alignItems: "center", justifyContent: "center" },
  metaRow: { flexDirection: "row", justifyContent: "space-between" },
  muted: { color: colors.textMuted, fontSize: 13 },
  titleRow: { flexDirection: "row", gap: spacing.sm, alignItems: "center" },
  input: {
    flex: 1,
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    color: colors.text,
    paddingHorizontal: spacing.md,
    paddingVertical: 10,
    fontSize: 15,
  },
  renameBtn: { paddingVertical: 11, paddingHorizontal: 14 },
  actionsGrid: { flexDirection: "row", gap: spacing.sm },
  actionBtn: { flex: 1 },
});
