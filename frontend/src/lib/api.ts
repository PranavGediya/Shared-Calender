import axios from 'axios';

const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

const api = axios.create({
  baseURL: API_URL,
  headers: {
    'Content-Type': 'application/json',
  },
});

// Add auth token to requests
api.interceptors.request.use((config) => {
  if (typeof window !== 'undefined') {
    const token = localStorage.getItem('auth_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
  }
  return config;
});

export interface CalendarEvent {
  id: string;
  google_event_id: string;
  summary: string;
  description?: string;
  start_time: string;
  end_time: string;
  timezone: string;
  creator_email: string;
  creator_name?: string;
  created_at?: string;
  updated_at?: string;
}

export interface ConflictInfo {
  conflicting_event_id: string;
  conflicting_event_summary: string;
  conflicting_user_email: string;
  conflicting_user_name: string;
  conflicting_start: string;
  conflicting_end: string;
}

export interface AlternativeSlot {
  start_time: string;
  end_time: string;
  timezone: string;
}

export interface ConflictResponse {
  has_conflict: boolean;
  message: string;
  conflicts: ConflictInfo[];
  alternative_slots: AlternativeSlot[];
}

export interface EventCreateResponse {
  success: boolean;
  event?: CalendarEvent;
  conflict?: ConflictResponse;
}

export interface ChatCandidate {
  event_id: string;
  summary: string;
  start_time: string;
  end_time: string;
  timezone: string;
}

export interface ChatAlternativeSlot {
  start_time: string;
  end_time: string;
  timezone: string;
}

export interface ChatIntent {
  action: 'create' | 'update' | 'delete' | 'clarify';
  summary?: string | null;
  event_query?: string | null;
  description?: string | null;
  start_time?: string | null;
  end_time?: string | null;
  timezone?: string | null;
  clarification?: string | null;
}

export interface ChatPendingAction {
  phase: 'clarify' | 'choose_event' | 'confirm_delete' | 'choose_slot';
  intent: ChatIntent;
  question?: string | null;
  target_event_id?: string | null;
  target_event_summary?: string | null;
  candidates: ChatCandidate[];
  alternative_slots: ChatAlternativeSlot[];
}

export interface CalendarChatResponse {
  reply: string;
  pending_action: ChatPendingAction | null;
  refresh_calendar: boolean;
}

// Auth
export const getAuthUrl = () =>
  api.get<{ auth_url: string; code_verifier: string }>('/auth/login');
export const getMe = () => api.get('/auth/me');
export const exchangeAuthCode = (code: string, state: string, codeVerifier: string) =>
  api.post<{ token: string }>('/auth/callback', { code, state, code_verifier: codeVerifier });

// Events
export const getEvents = () => api.get<{ events: CalendarEvent[]; count: number }>('/events');

export const createEvent = (data: {
  summary: string;
  description?: string;
  start_time: string;
  end_time: string;
  timezone: string;
}, force = false) => 
  api.post<EventCreateResponse>(`/events?force=${force}`, data);

export const updateEvent = (eventId: string, data: {
  summary?: string;
  description?: string;
  start_time?: string;
  end_time?: string;
  timezone?: string;
}, force = false) =>
  api.patch<EventCreateResponse>(`/events/${eventId}?force=${force}`, data);

export const deleteEvent = (eventId: string) =>
  api.delete(`/events/${eventId}`);

export const checkConflicts = (data: {
  summary: string;
  start_time: string;
  end_time: string;
  timezone: string;
}, excludeId?: string) =>
  api.post<ConflictResponse>(
    `/events/check-conflicts${excludeId ? `?exclude_event_id=${excludeId}` : ''}`, 
    data
  );

export const sendCalendarChat = (message: string, pendingAction?: ChatPendingAction | null) =>
  api.post<CalendarChatResponse>('/chat', {
    message,
    pending_action: pendingAction || null,
  });

export default api;