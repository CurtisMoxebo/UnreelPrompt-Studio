import AsyncStorage from "@react-native-async-storage/async-storage";
import * as FileSystem from "expo-file-system/legacy";
import * as MediaLibrary from "expo-media-library";
import * as Sharing from "expo-sharing";
import { getApiBaseUrl } from "../api/client";

const LOCAL_MAP_KEY = "unreelprompt_local_video_map";

async function readLocalMap(): Promise<Record<string, string>> {
  const raw = await AsyncStorage.getItem(LOCAL_MAP_KEY);
  return raw ? JSON.parse(raw) : {};
}

async function writeLocalMap(map: Record<string, string>): Promise<void> {
  await AsyncStorage.setItem(LOCAL_MAP_KEY, JSON.stringify(map));
}

export async function getLocalVideoUri(videoId: string): Promise<string | null> {
  const map = await readLocalMap();
  const uri = map[videoId];
  if (!uri) return null;
  const info = await FileSystem.getInfoAsync(uri);
  return info.exists ? uri : null;
}

export async function downloadVideoToDevice(
  videoId: string,
  downloadUrl: string
): Promise<string> {
  const dir = `${FileSystem.documentDirectory}videos/`;
  await FileSystem.makeDirectoryAsync(dir, { intermediates: true });

  const resolvedUrl = downloadUrl.startsWith("http")
    ? downloadUrl
    : `${await getApiBaseUrl()}${downloadUrl}`;

  const dest = `${dir}${videoId}.mp4`;
  const result = await FileSystem.downloadAsync(resolvedUrl, dest);
  if (result.status < 200 || result.status >= 300) {
    throw new Error(`Failed to download video (HTTP ${result.status})`);
  }

  const map = await readLocalMap();
  map[videoId] = result.uri;
  await writeLocalMap(map);
  return result.uri;
}

export async function saveVideoToGallery(localUri: string): Promise<void> {
  const { status } = await MediaLibrary.requestPermissionsAsync();
  if (status !== "granted") {
    throw new Error("Photo library permission is required to save videos.");
  }
  await MediaLibrary.saveToLibraryAsync(localUri);
}

export async function shareLocalVideo(localUri: string): Promise<void> {
  const available = await Sharing.isAvailableAsync();
  if (!available) {
    throw new Error("Sharing is not available on this device.");
  }
  await Sharing.shareAsync(localUri, { mimeType: "video/mp4" });
}

export async function deleteLocalVideo(videoId: string): Promise<void> {
  const map = await readLocalMap();
  const uri = map[videoId];
  if (uri) {
    await FileSystem.deleteAsync(uri, { idempotent: true });
    delete map[videoId];
    await writeLocalMap(map);
  }
}
