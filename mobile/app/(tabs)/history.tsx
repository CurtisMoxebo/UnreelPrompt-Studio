import React, { useCallback, useState } from "react";
import {
  Alert,
  FlatList,
  Pressable,
  RefreshControl,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { useFocusEffect } from "expo-router";
import { Ionicons } from "@expo/vector-icons";
import { api } from "../../src/api/client";
import { VideoModal } from "../../src/components/VideoModal";
import {
  deleteLocalVideo,
  downloadVideoToDevice,
  getLocalVideoUri,
  saveVideoToGallery,
  shareLocalVideo,
} from "../../src/services/localVideos";
import { colors, radii, spacing } from "../../src/theme/tokens";
import type { VideoRecord } from "../../src/types";
import { formatDuration } from "../../src/utils/validation";

export default function HistoryScreen() {
  const [videos, setVideos] = useState<VideoRecord[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const [selected, setSelected] = useState<VideoRecord | null>(null);
  const [selectedLocalUri, setSelectedLocalUri] = useState<string | null>(null);

  const loadVideos = useCallback(async () => {
    setRefreshing(true);
    try {
      const list = await api.listVideos();
      setVideos(list);
    } catch (err) {
      Alert.alert("Could not load history", (err as Error).message);
    } finally {
      setRefreshing(false);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      loadVideos();
    }, [loadVideos])
  );

  const openVideo = async (video: VideoRecord) => {
    let uri = await getLocalVideoUri(video.id);
    if (!uri && video.download_url) {
      try {
        uri = await downloadVideoToDevice(video.id, video.download_url);
        await api.confirmVideoSaved(video.id);
      } catch {
        // Fallback to streaming URL if local download fails
      }
    }
    setSelectedLocalUri(uri);
    setSelected(video);
  };

  const handleRename = async (videoId: string, newTitle: string) => {
    const updated = await api.updateVideoTitle(videoId, newTitle);
    setVideos((prev) => prev.map((v) => (v.id === videoId ? updated : v)));
    setSelected(updated);
    Alert.alert("Updated", "Video title saved.");
  };

  const handleSaveToGallery = async (_video: VideoRecord, localUri: string | null) => {
    if (!localUri) {
      Alert.alert("Unavailable", "No local video file found on this device.");
      return;
    }
    try {
      await saveVideoToGallery(localUri);
      Alert.alert("Saved", "Video saved to your device gallery.");
    } catch (err) {
      Alert.alert("Save failed", (err as Error).message);
    }
  };

  const handleShare = async (localUri: string | null) => {
    if (!localUri) {
      Alert.alert("Unavailable", "No local video file found to share.");
      return;
    }
    try {
      await shareLocalVideo(localUri);
    } catch (err) {
      Alert.alert("Share failed", (err as Error).message);
    }
  };

  const handleDelete = async (videoId: string) => {
    try {
      await api.deleteVideo(videoId);
      await deleteLocalVideo(videoId);
      setVideos((prev) => prev.filter((v) => v.id !== videoId));
      setSelected(null);
    } catch (err) {
      Alert.alert("Delete failed", (err as Error).message);
    }
  };

  return (
    <View style={styles.screen}>
      <FlatList
        data={videos}
        keyExtractor={(item) => item.id}
        contentContainerStyle={styles.list}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={loadVideos} tintColor={colors.primary} />
        }
        ListEmptyComponent={
          <View style={styles.empty}>
            <Ionicons name="film-outline" size={44} color={colors.textMuted} />
            <Text style={styles.emptyTitle}>No videos yet</Text>
            <Text style={styles.emptySub}>Videos you generate will appear here.</Text>
          </View>
        }
        renderItem={({ item }) => (
          <Pressable style={styles.card} onPress={() => openVideo(item)}>
            <View style={styles.thumb}>
              <Ionicons name="play" size={22} color={colors.text} />
            </View>
            <View style={styles.info}>
              <Text style={styles.title} numberOfLines={1}>
                {item.title}
              </Text>
              <Text style={styles.meta}>
                {item.video_type.replace("_", " ")} • {item.aspect_ratio} •{" "}
                {formatDuration(item.length_seconds)}
              </Text>
              <Text style={styles.date}>
                GPU: {formatDuration(item.gpu_execution_seconds ?? item.generation_time_seconds)}
                {typeof item.estimated_cost_usd === "number"
                  ? ` • ~$${item.estimated_cost_usd.toFixed(4)}`
                  : ""}
              </Text>
            </View>
            <Ionicons name="chevron-forward" size={18} color={colors.textMuted} />
          </Pressable>
        )}
      />

      <VideoModal
        video={selected}
        localUri={selectedLocalUri}
        visible={selected !== null}
        onClose={() => setSelected(null)}
        onSaveTitle={handleRename}
        onSaveToGallery={handleSaveToGallery}
        onShare={handleShare}
        onDelete={handleDelete}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  list: { padding: spacing.lg, paddingBottom: 110, gap: spacing.md, flexGrow: 1 },
  empty: { flex: 1, alignItems: "center", justifyContent: "center", gap: 8, paddingTop: 80 },
  emptyTitle: { color: colors.text, fontSize: 18, fontWeight: "700" },
  emptySub: { color: colors.textMuted, fontSize: 14 },
  card: {
    flexDirection: "row",
    alignItems: "center",
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    padding: spacing.md,
    gap: spacing.md,
  },
  thumb: {
    width: 48,
    height: 48,
    borderRadius: radii.sm,
    backgroundColor: colors.primarySoft,
    alignItems: "center",
    justifyContent: "center",
  },
  info: { flex: 1, gap: 2 },
  title: { color: colors.text, fontSize: 16, fontWeight: "700" },
  meta: { color: colors.textMuted, fontSize: 13 },
  date: { color: colors.accent, fontSize: 12 },
});
