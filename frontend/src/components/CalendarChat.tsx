'use client';

import axios from 'axios';
import { FormEvent, useEffect, useRef, useState } from 'react';
import {
  ChatAlternativeSlot,
  ChatPendingAction,
  sendCalendarChat,
} from '@/lib/api';

interface ChatMessage {
  id: number;
  role: 'user' | 'assistant';
  text: string;
  error?: boolean;
}

function getChatErrorMessage(error: unknown): string {
  if (axios.isAxiosError<{ detail?: unknown }>(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === 'string') return detail;
    if (error.response?.status === 404) {
      return 'The calendar chat endpoint is not deployed. Deploy the updated backend and try again.';
    }
    if (!error.response) {
      return 'Cannot reach the calendar backend. Check that it is running and the API URL is correct.';
    }
    return `Calendar API request failed (HTTP ${error.response.status}).`;
  }
  return error instanceof Error ? error.message : 'The calendar assistant could not respond.';
}

function slotLabel(slot: ChatAlternativeSlot): string {
  const options: Intl.DateTimeFormatOptions = {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    timeZone: slot.timezone,
    timeZoneName: 'short',
  };
  const start = new Date(slot.start_time).toLocaleString(undefined, options);
  const end = new Date(slot.end_time).toLocaleTimeString(undefined, {
    hour: 'numeric',
    minute: '2-digit',
    timeZone: slot.timezone,
    timeZoneName: 'short',
  });
  return `${start} - ${end}`;
}

function pendingActions(pending: ChatPendingAction | null): Array<{ label: string; message: string }> {
  if (!pending) return [];
  if (pending.phase === 'confirm_delete') {
    return [
      { label: 'Confirm delete', message: 'yes' },
      { label: 'Keep event', message: 'no' },
    ];
  }
  if (pending.phase === 'choose_event') {
    return pending.candidates.map((candidate, index) => ({
      label: `${index + 1}. ${candidate.summary}`,
      message: String(index + 1),
    }));
  }
  if (pending.phase === 'choose_slot') {
    return pending.alternative_slots.map((slot, index) => ({
      label: `Book ${slotLabel(slot)}`,
      message: String(index + 1),
    }));
  }
  return [];
}

export default function CalendarChat({
  onCalendarChanged,
}: {
  onCalendarChanged: () => void;
}) {
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      id: 0,
      role: 'assistant',
      text: 'I can schedule, edit, and cancel shared-calendar events. Try "Schedule a 1-hour design sync tomorrow at 3 PM IST."',
    },
  ]);
  const [input, setInput] = useState('');
  const [pendingAction, setPendingAction] = useState<ChatPendingAction | null>(null);
  const [sending, setSending] = useState(false);
  const messageId = useRef(0);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  const sendMessage = async (rawMessage: string) => {
    const message = rawMessage.trim();
    if (!message || sending) return;

    const currentPending = pendingAction;
    setInput('');
    setMessages((current) => [
      ...current,
      { id: ++messageId.current, role: 'user', text: message },
    ]);
    setSending(true);

    try {
      const response = await sendCalendarChat(message, currentPending);
      setPendingAction(response.data.pending_action);
      setMessages((current) => [
        ...current,
        { id: ++messageId.current, role: 'assistant', text: response.data.reply },
      ]);
      if (response.data.refresh_calendar) onCalendarChanged();
    } catch (error) {
      setMessages((current) => [
        ...current,
        { id: ++messageId.current, role: 'assistant', text: getChatErrorMessage(error), error: true },
      ]);
    } finally {
      setSending(false);
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void sendMessage(input);
  };

  const actions = pendingActions(pendingAction);

  return (
    <aside className="flex h-[min(760px,85vh)] min-h-[480px] flex-col overflow-hidden rounded-xl border bg-white shadow-sm">
      <header className="border-b px-4 py-3">
        <h2 className="font-semibold text-gray-800">Calendar assistant</h2>
        <p className="mt-1 text-xs text-gray-500">Powered by Gemini - your calendar stays in the app</p>
      </header>

      <div
        className="flex-1 space-y-3 overflow-y-auto p-4"
        role="log"
        aria-live="polite"
        aria-label="Calendar assistant conversation"
      >
        {messages.map((message) => (
          <div
            key={message.id}
            className={`max-w-[92%] rounded-2xl px-3 py-2 text-sm ${
              message.role === 'user'
                ? 'ml-auto bg-blue-600 text-white'
                : message.error
                  ? 'mr-auto border border-red-200 bg-red-50 text-red-700'
                  : 'mr-auto bg-gray-100 text-gray-800'
            }`}
          >
            {message.text}
          </div>
        ))}
        {sending && (
          <p className="text-sm text-gray-500" role="status">
            Thinking...
          </p>
        )}
        <div ref={bottomRef} />
      </div>

      {actions.length > 0 && (
        <div className="flex flex-wrap gap-2 border-t px-3 py-2">
          {actions.map((action) => (
            <button
              key={`${action.message}-${action.label}`}
              type="button"
              onClick={() => void sendMessage(action.message)}
              disabled={sending}
              className="rounded-lg border border-blue-200 bg-blue-50 px-3 py-2 text-left text-xs font-medium text-blue-800 hover:bg-blue-100 disabled:opacity-50"
            >
              {action.label}
            </button>
          ))}
        </div>
      )}

      <form onSubmit={handleSubmit} className="border-t p-3">
        <label className="sr-only" htmlFor="calendar-chat-message">
          Message the calendar assistant
        </label>
        <div className="flex items-end gap-2">
          <textarea
            id="calendar-chat-message"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault();
                void sendMessage(input);
              }
            }}
            disabled={sending}
            rows={2}
            maxLength={4000}
            placeholder="Ask to schedule, edit, or cancel..."
            className="min-w-0 flex-1 resize-none rounded-lg border border-gray-300 px-3 py-2 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-100 disabled:bg-gray-50"
          />
          <button
            type="submit"
            disabled={sending || !input.trim()}
            className="rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            Send
          </button>
        </div>
        <p className="mt-2 text-[11px] leading-4 text-gray-500">
          Messages you send, including event titles and times, go to Gemini. Existing calendar events stay with the calendar API.
        </p>
      </form>
    </aside>
  );
}
