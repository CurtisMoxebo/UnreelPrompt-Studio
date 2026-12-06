import React, { useEffect, useState } from "react";
import { Alert, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import * as Device from "expo-device";
import { useRouter } from "expo-router";
import { api } from "../../src/api/client";
import { ChipSelector } from "../../src/components/ChipSelector";
import { DropdownSelector } from "../../src/components/DropdownSelector";
import { PrimaryButton } from "../../src/components/PrimaryButton";
import { colors, radii, spacing } from "../../src/theme/tokens";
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

const FALLBACK_ASPECTS: CatalogItem[] = [
  { id: "9:16", label: "9:16 (Vertical)" },
  { id: "16:9", label: "16:9 (Landscape)" },
];

export default function CustomVideoScreen() {
  const router = useRouter();
  const [characterTypes, setCharacterTypes] = useState(FALLBACK_CHARACTERS);
  const [genres, setGenres] = useState(FALLBACK_GENRES);
  const [aspectRatios, setAspectRatios] = useState(FALLBACK_ASPECTS);

  const [characterType, setCharacterType] = useState<CharacterType>("real_human");
  const [genre, setGenre] = useState<string>("comedy");
  const [minLength, setMinLength] = useState<string>("15");
  const [maxLength, setMaxLength] = useState<string>("30");
  const [aspectRatio, setAspectRatio] = useState<AspectRatio>("9:16");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    api
      .getCatalog()
      .then((cat) => {
        if (cat.character_types.length) setCharacterTypes(cat.character_types);
        if (cat.video_genres.length) setGenres(cat.video_genres);
        if (cat.aspect_ratios.length) setAspectRatios(cat.aspect_ratios);
      })
      .catch(() => {});
  }, []);

  const handleGenerate = async () => {
    const minNum = Number(minLength);
    const maxNum = Number(maxLength);
    const err = validateCustomVideoBounds(minNum, maxNum);
    if (err) {
      Alert.alert("Check video length", err);
      return;
    }

    setSubmitting(true);
    try {
      const job = await api.startCustomVideo({
        character_type: characterType,
        genre,
        min_length_seconds: minNum,
        max_length_seconds: maxNum,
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
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <ChipSelector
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

      <View style={styles.lengthSection}>
        <Text style={styles.label}>Video Length (seconds)</Text>
        <Text style={styles.hint}>Default: 15s – 30s (split into scenes of ≤ 10s each)</Text>
        <View style={styles.row}>
          <View style={styles.half}>
            <Text style={styles.subLabel}>Minimum (s)</Text>
            <TextInput
              style={styles.input}
              keyboardType="number-pad"
              value={minLength}
              onChangeText={setMinLength}
            />
          </View>
          <View style={styles.half}>
            <Text style={styles.subLabel}>Maximum (s)</Text>
            <TextInput
              style={styles.input}
              keyboardType="number-pad"
              value={maxLength}
              onChangeText={setMaxLength}
            />
          </View>
        </View>
      </View>

      <ChipSelector
        label="Aspect Ratio"
        options={aspectRatios}
        selected={aspectRatio}
        onChange={(v) => setAspectRatio(v as AspectRatio)}
      />

      <PrimaryButton
        label="Generate Custom Video"
        onPress={handleGenerate}
        loading={submitting}
      />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg },
  content: { padding: spacing.lg, gap: spacing.lg, paddingBottom: 48 },
  lengthSection: { gap: spacing.xs },
  label: { color: colors.text, fontSize: 15, fontWeight: "700" },
  hint: { color: colors.textMuted, fontSize: 12 },
  row: { flexDirection: "row", gap: spacing.md, marginTop: 4 },
  half: { flex: 1, gap: 4 },
  subLabel: { color: colors.textMuted, fontSize: 12 },
  input: {
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    color: colors.text,
    paddingHorizontal: spacing.md,
    paddingVertical: 11,
    fontSize: 16,
  },
});
