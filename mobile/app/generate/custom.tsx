import React, { useEffect, useState } from "react";
import { Alert, ScrollView, StyleSheet, View } from "react-native";
import * as Device from "expo-device";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { api } from "../../src/api/client";
import { AspectRatioSelector } from "../../src/components/AspectRatioSelector";
import { DropdownSelector } from "../../src/components/DropdownSelector";
import { PrimaryButton } from "../../src/components/PrimaryButton";
import { VideoLengthSelector } from "../../src/components/VideoLengthSelector";
import { loadCustomDraft, saveCustomDraft } from "../../src/services/drafts";
import { colors, spacing } from "../../src/theme/tokens";
import type { AspectRatio, CatalogItem, CharacterType } from "../../src/types";
import { validateCustomVideoBounds } from "../../src/utils/validation";

const FALLBACK_CHARACTERS: CatalogItem[] = [
  { id: "real_human", label: "Real Human Beings" },
  { id: "animated", label: "Animated Characters" },
];

const FALLBACK_GENRES: CatalogItem[] = [
  { id: "romance", label: "Romance" },
  { id: "comedy", label: "Comedy" },
  { id: "action", label: "Action" },
  { id: "scifi", label: "Sci-Fi" },
  { id: "horror", label: "Horror" },
  { id: "thriller", label: "Thriller" },
  { id: "drama", label: "Drama" },
  { id: "fantasy", label: "Fantasy" },
  { id: "mystery", label: "Mystery" },
  { id: "motivational", label: "Motivational" },
  { id: "documentary", label: "Documentary" },
];

export default function CustomVideoScreen() {
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const [characterTypes, setCharacterTypes] = useState(FALLBACK_CHARACTERS);
  const [genres, setGenres] = useState(FALLBACK_GENRES);

  const [characterType, setCharacterType] = useState<CharacterType>("real_human");
  const [genre, setGenre] = useState<string>("comedy");
  const [minLength, setMinLength] = useState<number>(15);
  const [maxLength, setMaxLength] = useState<number>(30);
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>("9:16");
  const [hydrated, setHydrated] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    loadCustomDraft()
      .then((draft) => {
        if (draft) {
          setCharacterType(draft.characterType);
          setGenre(draft.genre);
          setMinLength(draft.minLength);
          setMaxLength(draft.maxLength);
          setAspectRatio(draft.aspectRatio);
        }
      })
      .finally(() => setHydrated(true));

    api
      .getCatalog()
      .then((cat) => {
        if (cat.character_types.length) setCharacterTypes(cat.character_types);
        if (cat.video_genres.length) setGenres(cat.video_genres);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!hydrated) return;
    saveCustomDraft({ characterType, genre, minLength, maxLength, aspectRatio });
  }, [hydrated, characterType, genre, minLength, maxLength, aspectRatio]);

  const handleGenerate = async () => {
    const err = validateCustomVideoBounds(minLength, maxLength);
    if (err) {
      Alert.alert("Check video length", err);
      return;
    }

    setSubmitting(true);
    try {
      const job = await api.startCustomVideo({
        character_type: characterType,
        genre,
        min_length_seconds: minLength,
        max_length_seconds: maxLength,
        aspect_ratio: aspectRatio,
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
        <DropdownSelector
          label="Character Type"
          options={characterTypes}
          selected={characterType}
          onChange={(v) => setCharacterType(v as CharacterType)}
        />

        <DropdownSelector
          label="Video Type / Genre"
          options={genres}
          selected={genre}
          onChange={setGenre}
        />

        <VideoLengthSelector
          minSeconds={minLength}
          maxSeconds={maxLength}
          onChange={(min, max) => {
            setMinLength(min);
            setMaxLength(max);
          }}
        />

        <AspectRatioSelector
          selected={aspectRatio}
          onChange={setAspectRatio}
        />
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
});
