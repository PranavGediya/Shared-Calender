'use client';

import axios from 'axios';
import dynamic from 'next/dynamic';
import { useEffect, useRef, useState } from 'react';
import { useAuth } from '@/lib/auth-context';
import { exchangeAuthCode, getAuthUrl } from '@/lib/api';
import CalendarChat from '@/components/CalendarChat';

const CalendarView = dynamic(() => import('@/components/CalendarView'), {
  ssr: false,
  loading: () => (
    <div className="flex items-center justify-center min-h-[600px] text-gray-500">
      Loading calendar...
    </div>
  ),
});

export default function Home() {
  const { user, login, logout, loading, authError } = useAuth();
  const [authLoading, setAuthLoading] = useState(false);
  const [loginError, setLoginError] = useState<string | null>(null);
  const [calendarRefresh, setCalendarRefresh] = useState(0);
  const callbackHandled = useRef(false);

  useEffect(() => {
    if (callbackHandled.current) return;

    const query = new URLSearchParams(window.location.search);
    const oauthError = query.get('error');
    const code = query.get('code');
    const state = query.get('state');
    if (!oauthError && !code && !state) return;

    callbackHandled.current = true;
    window.history.replaceState({}, document.title, window.location.pathname);

    if (oauthError) {
      sessionStorage.removeItem('oauth_state');
      sessionStorage.removeItem('oauth_code_verifier');
      setLoginError(query.get('error_description') || `Google sign-in was denied (${oauthError}).`);
      return;
    }

    const expectedState = sessionStorage.getItem('oauth_state');
    const codeVerifier = sessionStorage.getItem('oauth_code_verifier');
    sessionStorage.removeItem('oauth_state');
    sessionStorage.removeItem('oauth_code_verifier');
    if (!code || !state || !expectedState || state !== expectedState || !codeVerifier) {
      setLoginError('Google sign-in could not be verified. Please try again.');
      return;
    }

    setAuthLoading(true);
    setLoginError(null);
    exchangeAuthCode(code, state, codeVerifier)
      .then((response) => {
        if (typeof response.data.token !== 'string' || !response.data.token) {
          throw new Error('The authentication service did not return a session token.');
        }
        return login(response.data.token);
      })
      .catch((error: unknown) => {
        if (axios.isAxiosError<{ detail?: string }>(error)) {
          const detail = error.response?.data?.detail;
          if (typeof detail === 'string') {
            setLoginError(detail);
            return;
          }
        }
        setLoginError(error instanceof Error ? error.message : 'Google sign-in failed.');
      })
      .finally(() => setAuthLoading(false));
  }, [login]);

  const handleLogin = async () => {
    setAuthLoading(true);
    setLoginError(null);
    sessionStorage.removeItem('oauth_state');
    sessionStorage.removeItem('oauth_code_verifier');

    try {
      const response = await getAuthUrl();
      const authUrl = response.data.auth_url;
      const codeVerifier = response.data.code_verifier;
      if (typeof authUrl !== 'string' || !authUrl || typeof codeVerifier !== 'string') {
        throw new Error('The authentication service did not return valid Google sign-in data.');
      }
      const googleAuthUrl = new URL(authUrl);
      const state = googleAuthUrl.searchParams.get('state');
      if (!state) {
        throw new Error('The Google sign-in URL is missing its OAuth state parameter.');
      }
      sessionStorage.setItem('oauth_state', state);
      sessionStorage.setItem('oauth_code_verifier', codeVerifier);
      window.location.assign(googleAuthUrl.toString());
    } catch (error) {
      if (axios.isAxiosError<{ detail?: string }>(error)) {
        const detail = error.response?.data?.detail;
        if (typeof detail === 'string') {
          setLoginError(detail);
        } else {
          setLoginError(error.message);
        }
      } else {
        setLoginError(error instanceof Error ? error.message : 'Could not start Google sign-in.');
      }
      setAuthLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-screen">
        <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-blue-600" />
      </div>
    );
  }

  if (!user) {
    return (
      <main className="flex items-center justify-center min-h-screen bg-gradient-to-br from-blue-50 to-indigo-100 p-4">
        <div className="w-full max-w-md rounded-2xl bg-white p-10 text-center shadow-lg">
          <h1 className="mb-2 text-3xl font-bold text-gray-800">Shared Calendar</h1>
          <p className="mb-8 text-gray-500">
            Sign in with Google to view and manage the shared calendar.
          </p>
          {(loginError || authError) && (
            <p role="alert" className="mb-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">
              {loginError || authError}
            </p>
          )}
          <button
            onClick={handleLogin}
            disabled={authLoading}
            className="mx-auto flex items-center gap-3 rounded-xl bg-blue-600 px-8 py-3 text-lg font-medium text-white transition hover:bg-blue-700 disabled:opacity-50"
          >
            {authLoading ? (
              <span className="animate-spin" aria-hidden="true">⟳</span>
            ) : (
              <svg className="h-6 w-6" viewBox="0 0 24 24" aria-hidden="true">
                <path fill="#fff" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 01-2.2 3.32v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.1z"/>
                <path fill="#fff" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"/>
                <path fill="#fff" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"/>
                <path fill="#fff" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"/>
              </svg>
            )}
            Sign in with Google
          </button>
        </div>
      </main>
    );
  }

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-40 border-b bg-white shadow-sm">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3">
          <h1 className="text-xl font-bold text-gray-800">Shared Calendar</h1>
          <div className="flex items-center gap-4">
            <div className="text-right">
              <p className="text-sm font-medium text-gray-700">{user.name}</p>
              <p className="text-xs text-gray-500">{user.email}</p>
            </div>
            <button
              onClick={logout}
              className="rounded-lg px-4 py-2 text-sm text-red-600 transition hover:bg-red-50"
            >
              Sign Out
            </button>
          </div>
        </div>
      </header>
      <main className="mx-auto grid max-w-7xl items-start gap-6 px-4 py-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <CalendarView refreshSignal={calendarRefresh} />
        <CalendarChat onCalendarChanged={() => setCalendarRefresh((value) => value + 1)} />
      </main>
    </div>
  );
}
