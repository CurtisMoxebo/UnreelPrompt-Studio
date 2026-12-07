import React, { useEffect, useState } from "react";
import { AppState, View } from "react-native";
import * as Notifications from "expo-notifications";
import { Stack, useRouter } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { LaunchScreen } from "../src/components/LaunchScreen";
import { AuthProvider, useAuth } from "../src/context/AuthContext";
import {
  checkTrackedJobNow,
  registerBackgroundJobTask,
} from "../src/services/backgroundJobs";
import { registerForNotificationsAsync } from "../src/services/notifications";
import { colors } from "../src/theme/tokens";

function RootGate() {
  const { user, loading } = useAuth();
  const router = useRouter();
  const [minDelayDone, setMinDelayDone] = useState(false);
  const [mountLaunch, setMountLaunch] = useState(true);

  useEffect(() => {
    const timer = setTimeout(() => setMinDelayDone(true), 900);
    return () => clearTimeout(timer);
  }, []);

  useEffect(() => {
    if (!user) return;
    registerForNotificationsAsync();
    registerBackgroundJobTask();
    checkTrackedJobNow();

    const appStateSub = AppState.addEventListener("change", (nextState) => {
      if (nextState === "active") {
        checkTrackedJobNow();
      }
    });

    const openJobFromNotification = (response: Notifications.NotificationResponse | null) => {
      const jobId = response?.notification.request.content.data?.jobId;
      if (typeof jobId === "string" && jobId.length > 0) {
        router.push({ pathname: "/generate/progress", params: { jobId } });
      }
    };

    Notifications.getLastNotificationResponseAsync()
      .then(openJobFromNotification)
      .catch(() => {});

    const notifSub = Notifications.addNotificationResponseReceivedListener(
      openJobFromNotification
    );

    return () => {
      appStateSub.remove();
      notifSub.remove();
    };
  }, [user, router]);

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
