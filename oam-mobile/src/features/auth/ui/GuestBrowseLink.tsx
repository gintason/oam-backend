import { Pressable, View } from "react-native";
import { useRouter } from "expo-router";
import { useTranslation } from "react-i18next";
import { Store } from "lucide-react-native";
import { Text } from "@/shared/ui";
import { colors } from "@/shared/theme";

/**
 * "Browse the marketplace without an account" — App Store guideline 5.1.1(v):
 * shopping that doesn't need an account must be open to signed-out visitors.
 */
export function GuestBrowseLink() {
  const router = useRouter();
  const { t } = useTranslation();
  return (
    <Pressable
      onPress={() => router.push("/marketplace" as never)}
      accessibilityRole="link"
      hitSlop={8}
      style={{ marginTop: 18, alignSelf: "center", flexDirection: "row", alignItems: "center", gap: 8,
               paddingHorizontal: 16, paddingVertical: 10, borderRadius: 999, borderWidth: 1, borderColor: colors.hairline }}
    >
      <Store size={16} color={colors.brand.green} />
      <View>
        <Text variant="label" color="green">{t("auth.guestBrowse", "Browse the marketplace without an account")}</Text>
      </View>
    </Pressable>
  );
}
