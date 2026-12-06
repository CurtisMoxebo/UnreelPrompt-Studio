import React, { useEffect, useState } from "react";
import { View } from "react-native";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { LaunchScreen } from "../src/components/LaunchScreen";
import { AuthProvider, useAuth } from "../src/context/AuthContext";
import { colors } from "../src/theme/tokens";

function RootGate() {
  const { user, loading } = useAuth();
  const [minDelayDone, setMinDelayDone] = useState(false);
  const [mountLaunch, setMountLaunch] = useState(true);

  useEffect(() => {
    const timer = setTimeout(() => setMinDelayDone(true), 900);
    return () => clearTimeout(timer);
  }, []);

  const showLaunch = loading || !minDelayDone;

  return (
    <View style={{ flex: 1, backgroundColor: colors.bg }}>
      {!loading ? (
        <Stack
          screenOptions={{
            headerStyle: { backgroundColor: colors.bg },
            headerTintColor: colors.text,
            contentStyle: { backgroundColor: colors.bg },
            animation: "fade",
          }}
        >
          <Stack.Protected guard={Boolean(user)}>
            <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
            <Stack.Screen name="generate/custom" options={{ title: "Custom Video" }} />
            <Stack.Screen name="generate/personalized" options={{ title: "Personalized Video" }} />
            <Stack.Screen
              name="generate/progress"
              options={{ title: "Generation Pipeline", headerBackVisible: false }}
            />
          </Stack.Protected>
          <Stack.Protected guard={!user}>
            <Stack.Screen name="(auth)" options={{ headerShown: false }} />
          </Stack.Protected>
        </Stack>
      ) : null}

      {mountLaunch ? (
        <LaunchScreen
          visible={showLaunch}
          onFadeComplete={() => setMountLaunch(false)}
        />
      ) : null}
    </View>
  );
}

export default function RootLayout() {
  return (
    <View style={{ flex: 1, backgroundColor: colors.bg }}>
      <AuthProvider>
        <StatusBar style="light" />
        <RootGate />
      </AuthProvider>
    </View>
  );
}
