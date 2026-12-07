import React, { createContext, useContext, useEffect, useState } from "react";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { api, getStoredToken, setStoredToken } from "../api/client";
import { setTrackedActiveJob } from "../services/backgroundJobs";
import type { User } from "../types";

const CACHED_USER_KEY = "unreelprompt_cached_user";

interface AuthContextValue {
  user: User | null;
  loading: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  signUp: (email: string, username: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    (async () => {
      try {
        const [token, cachedRaw] = await Promise.all([
          getStoredToken(),
          AsyncStorage.getItem(CACHED_USER_KEY),
        ]);

        if (!token) {
          setLoading(false);
          return;
        }

        // Restore cached user immediately so reopening the app lands straight on Home
        if (cachedRaw) {
          setUser(JSON.parse(cachedRaw) as User);
          setLoading(false);
          // Refresh profile silently in background
          api
            .me()
            .then((fresh) => {
              setUser(fresh);
              AsyncStorage.setItem(CACHED_USER_KEY, JSON.stringify(fresh));
            })
            .catch(async (err: Error) => {
              if (err.message.toLowerCase().includes("invalid") || err.message.toLowerCase().includes("expired")) {
                await setStoredToken(null);
                await AsyncStorage.removeItem(CACHED_USER_KEY);
                setUser(null);
              }
            });
          return;
        }

        const profile = await api.me();
        setUser(profile);
        await AsyncStorage.setItem(CACHED_USER_KEY, JSON.stringify(profile));
      } catch {
        await setStoredToken(null);
        await AsyncStorage.removeItem(CACHED_USER_KEY);
        setUser(null);
      } finally {
        setLoading(false);
      }
    })();
  }, []);

  const signIn = async (email: string, password: string) => {
    const res = await api.login(email, password);
    await setStoredToken(res.access_token);
    await AsyncStorage.setItem(CACHED_USER_KEY, JSON.stringify(res.user));
    setUser(res.user);
  };

  const signUp = async (email: string, username: string, password: string) => {
    const res = await api.register(email, username, password);
    await setStoredToken(res.access_token);
    await AsyncStorage.setItem(CACHED_USER_KEY, JSON.stringify(res.user));
    setUser(res.user);
  };

  const signOut = async () => {
    await api.clearPushToken().catch(() => {});
    await setTrackedActiveJob(null);
    await setStoredToken(null);
    await AsyncStorage.removeItem(CACHED_USER_KEY);
    setUser(null);
  };

  return (
    <AuthContext.Provider value={{ user, loading, signIn, signUp, signOut }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
