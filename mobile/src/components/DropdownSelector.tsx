import React, { useState } from "react";
import {
  FlatList,
  Modal,
  Pressable,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { Ionicons } from "@expo/vector-icons";
import { colors, radii, spacing } from "../theme/tokens";
import { PrimaryButton } from "./PrimaryButton";

export interface DropdownOption {
  id: string;
  label: string;
}

interface SingleProps {
  multi?: false;
  label: string;
  options: DropdownOption[];
  selected: string;
  placeholder?: string;
  onChange: (id: string) => void;
}

interface MultiProps {
  multi: true;
  label: string;
  options: DropdownOption[];
  selected: string[];
  placeholder?: string;
  onChange: (ids: string[]) => void;
}

type Props = SingleProps | MultiProps;

export function DropdownSelector(props: Props) {
  const { label, options, placeholder = "Select an option" } = props;
  const [open, setOpen] = useState(false);

  const isSelected = (id: string) =>
    props.multi ? props.selected.includes(id) : props.selected === id;

  const summaryText = (() => {
    if (props.multi) {
      if (props.selected.length === 0) return placeholder;
      const labels = options
        .filter((o) => props.selected.includes(o.id))
        .map((o) => o.label);
      if (labels.length <= 2) return labels.join(", ");
      return `${labels.slice(0, 2).join(", ")} (+${labels.length - 2})`;
    }
    const current = options.find((o) => o.id === props.selected);
    return current ? current.label : placeholder;
  })();

  const hasSelection = props.multi
    ? props.selected.length > 0
    : Boolean(options.find((o) => o.id === props.selected));

  const handlePressOption = (id: string) => {
    if (props.multi) {
      const exists = props.selected.includes(id);
      const next = exists
        ? props.selected.filter((x) => x !== id)
        : [...props.selected, id];
      props.onChange(next);
    } else {
      props.onChange(id);
      setOpen(false);
    }
  };

  return (
    <View style={styles.wrap}>
      <Text style={styles.label}>{label}</Text>
      <Pressable
        onPress={() => setOpen(true)}
        style={({ pressed }) => [styles.trigger, pressed && styles.triggerPressed]}
      >
        <Text
          style={[styles.triggerText, !hasSelection && styles.placeholder]}
          numberOfLines={1}
        >
          {summaryText}
        </Text>
        <Ionicons name="chevron-down" size={20} color={colors.textMuted} />
      </Pressable>

      <Modal
        visible={open}
        transparent
        animationType="fade"
        onRequestClose={() => setOpen(false)}
      >
        <Pressable style={styles.backdrop} onPress={() => setOpen(false)}>
          <Pressable style={styles.sheet} onPress={(e) => e.stopPropagation()}>
            <View style={styles.sheetHeader}>
              <Text style={styles.sheetTitle}>{label}</Text>
              <Pressable onPress={() => setOpen(false)} hitSlop={10}>
                <Ionicons name="close" size={22} color={colors.textMuted} />
              </Pressable>
            </View>

            <FlatList
              data={options}
              keyExtractor={(item) => item.id}
              style={styles.list}
              renderItem={({ item }) => {
                const active = isSelected(item.id);
                return (
                  <Pressable
                    onPress={() => handlePressOption(item.id)}
                    style={({ pressed }) => [
                      styles.optionRow,
                      active && styles.optionRowActive,
                      pressed && styles.optionRowPressed,
                    ]}
                  >
                    <Text
                      style={[styles.optionText, active && styles.optionTextActive]}
                      numberOfLines={1}
                    >
                      {item.label}
                    </Text>
                    {props.multi ? (
                      <Ionicons
                        name={active ? "checkbox" : "square-outline"}
                        size={22}
                        color={active ? colors.primary : colors.textMuted}
                      />
                    ) : active ? (
                      <Ionicons name="checkmark" size={20} color={colors.primary} />
                    ) : null}
                  </Pressable>
                );
              }}
            />

            {props.multi ? (
              <View style={styles.doneWrap}>
                <PrimaryButton label="Done" onPress={() => setOpen(false)} />
              </View>
            ) : null}
          </Pressable>
        </Pressable>
      </Modal>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: spacing.sm },
  label: { color: colors.text, fontSize: 15, fontWeight: "700" },
  trigger: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: spacing.sm,
    backgroundColor: colors.surface,
    borderColor: colors.border,
    borderWidth: 1,
    borderRadius: radii.md,
    paddingHorizontal: spacing.md,
    paddingVertical: 13,
  },
  triggerPressed: {
    borderColor: colors.primary,
  },
  triggerText: {
    flex: 1,
    color: colors.text,
    fontSize: 15,
    fontWeight: "600",
  },
  placeholder: {
    color: colors.textMuted,
  },
  backdrop: {
    flex: 1,
    backgroundColor: "rgba(0, 0, 0, 0.72)",
    justifyContent: "flex-end",
  },
  sheet: {
    backgroundColor: colors.surface,
    borderTopLeftRadius: radii.lg,
    borderTopRightRadius: radii.lg,
    borderColor: colors.border,
    borderTopWidth: 1,
    maxHeight: "65%",
    paddingBottom: spacing.xl,
  },
  sheetHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    paddingHorizontal: spacing.lg,
    paddingVertical: spacing.md,
    borderBottomWidth: 1,
    borderBottomColor: colors.border,
  },
  sheetTitle: {
    color: colors.text,
    fontSize: 17,
    fontWeight: "700",
  },
  list: {
    paddingHorizontal: spacing.md,
    paddingTop: spacing.xs,
  },
  optionRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: spacing.sm,
    paddingHorizontal: spacing.md,
    paddingVertical: 14,
    borderRadius: radii.md,
    marginVertical: 2,
  },
  optionRowActive: {
    backgroundColor: colors.primarySoft,
  },
  optionRowPressed: {
    backgroundColor: colors.surfaceAlt,
  },
  optionText: {
    flex: 1,
    color: colors.textMuted,
    fontSize: 15,
    fontWeight: "600",
  },
  optionTextActive: {
    color: colors.text,
  },
  doneWrap: {
    paddingHorizontal: spacing.lg,
    paddingTop: spacing.md,
  },
});
