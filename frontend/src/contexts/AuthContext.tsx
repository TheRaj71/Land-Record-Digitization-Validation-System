import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { useAuth, useUser } from '@clerk/react';
import { createApiClient, type ApiClient } from '../lib/api';
import type { UserProfile } from '../types/api';

interface AuthContextValue {
  api: ApiClient;
  profile: UserProfile | null;
  isLoadingProfile: boolean;
  profileError: string | null;
  refreshProfile: () => Promise<void>;
  isAdmin: boolean;
  clerkUser: ReturnType<typeof useUser>['user'];
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProfileProvider({ children }: { children: ReactNode }) {
  const { isLoaded, isSignedIn, getToken, signOut } = useAuth();
  const { user: clerkUser } = useUser();

  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [isLoadingProfile, setIsLoadingProfile] = useState<boolean>(true);
  const [profileError, setProfileError] = useState<string | null>(null);

  const api = useMemo(() => createApiClient(() => getToken()), [getToken]);

  const refreshProfile = useCallback(async () => {
    if (!isLoaded) return;
    if (!isSignedIn) {
      setProfile(null);
      setIsLoadingProfile(false);
      setProfileError(null);
      return;
    }

    setIsLoadingProfile(true);
    setProfileError(null);
    try {
      const me = await api.getMe();
      setProfile(me);
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Unable to load user profile from backend.';
      setProfileError(message);
    } finally {
      setIsLoadingProfile(false);
    }
  }, [api, isLoaded, isSignedIn]);

  useEffect(() => {
    void refreshProfile();
  }, [refreshProfile]);

  const value = useMemo<AuthContextValue>(
    () => ({
      api,
      profile,
      isLoadingProfile,
      profileError,
      refreshProfile,
      isAdmin: profile?.role === 'ADMIN',
      clerkUser,
      signOut: () => signOut(),
    }),
    [api, profile, isLoadingProfile, profileError, refreshProfile, clerkUser, signOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAppAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAppAuth must be used inside AuthProfileProvider');
  }
  return ctx;
}
