'use client';

import React, {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  ReactNode,
} from 'react';
import { getMe } from './api';

interface User {
  email: string;
  name: string;
}

interface AuthContextType {
  user: User | null;
  token: string | null;
  login: (token: string) => Promise<void>;
  logout: () => void;
  loading: boolean;
  authError: string | null;
}

const AuthContext = createContext<AuthContextType>({
  user: null,
  token: null,
  login: async () => {},
  logout: () => {},
  loading: true,
  authError: null,
});

function parseUser(data: unknown): User {
  if (!data || typeof data !== 'object') {
    throw new Error('The authentication service returned an invalid user.');
  }

  const response = data as Record<string, unknown>;
  const profile =
    response.user && typeof response.user === 'object'
      ? (response.user as Record<string, unknown>)
      : response;

  if (typeof profile.email !== 'string' || !profile.email) {
    throw new Error('The authentication service did not return a user email.');
  }

  return {
    email: profile.email,
    name: typeof profile.name === 'string' && profile.name ? profile.name : profile.email,
  };
}

function getErrorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Authentication failed.';
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState<string | null>(null);

  const login = useCallback(async (newToken: string) => {
    if (!newToken.trim()) {
      throw new Error('Google sign-in did not return an authentication token.');
    }

    localStorage.setItem('auth_token', newToken);
    setToken(newToken);

    try {
      const response = await getMe();
      const authenticatedUser = parseUser(response.data);
      localStorage.setItem('user_email', authenticatedUser.email);
      localStorage.setItem('user_name', authenticatedUser.name);
      setUser(authenticatedUser);
      setAuthError(null);
    } catch (error) {
      localStorage.removeItem('auth_token');
      localStorage.removeItem('user_email');
      localStorage.removeItem('user_name');
      setToken(null);
      setUser(null);
      throw error;
    }
  }, []);

  const logout = useCallback(() => {
    localStorage.removeItem('auth_token');
    localStorage.removeItem('user_email');
    localStorage.removeItem('user_name');
    setToken(null);
    setUser(null);
    setAuthError(null);
  }, []);

  useEffect(() => {
    let active = true;
    const savedToken = localStorage.getItem('auth_token');

    if (!savedToken) {
      setLoading(false);
      return () => {
        active = false;
      };
    }

    login(savedToken)
      .catch((error: unknown) => {
        if (active) {
          setAuthError(getErrorMessage(error));
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [login]);

  return (
    <AuthContext.Provider value={{ user, token, login, logout, loading, authError }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
