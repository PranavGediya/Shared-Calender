'use client';

import React, { useState, useEffect, useCallback, useRef } from 'react';
import axios from 'axios';
import FullCalendar from '@fullcalendar/react';
import dayGridPlugin from '@fullcalendar/daygrid';
import interactionPlugin from '@fullcalendar/interaction';
import timeGridPlugin from '@fullcalendar/timegrid';

import { 
  CalendarEvent, ConflictResponse, 
  getEvents, createEvent, updateEvent, deleteEvent 
} from '@/lib/api';
import { useAuth } from '@/lib/auth-context';
import EventModal, { EventFormData } from './EventModal';

// Map of known user colors (first user = blue, second = green, etc.)
const USER_COLORS = ['#3b82f6', '#10b981', '#f59e0b', '#ef4444', '#8b5cf6'];
const userColorMap: Record<string, string> = {};
let colorIndex = 0;

function getErrorMessage(error: unknown): string {
  if (axios.isAxiosError<{ detail?: unknown }>(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          if (item && typeof item === 'object' && 'msg' in item && typeof item.msg === 'string') {
            return item.msg;
          }
          return JSON.stringify(item);
        })
        .join('; ');
    }
    if (detail !== undefined) return JSON.stringify(detail);
  }
  return error instanceof Error ? error.message : 'An unexpected error occurred.';
}

function getUserColor(email: string): string {
  if (!userColorMap[email]) {
    userColorMap[email] = USER_COLORS[colorIndex % USER_COLORS.length];
    colorIndex++;
  }
  return userColorMap[email];
}

export default function CalendarView({ refreshSignal = 0 }: { refreshSignal?: number }) {
  const { user } = useAuth();
  const [events, setEvents] = useState<CalendarEvent[]>([]);
  const [loading, setLoading] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [modalMode, setModalMode] = useState<'create' | 'edit'>('create');
  const [selectedEvent, setSelectedEvent] = useState<CalendarEvent | null>(null);
  const [conflict, setConflict] = useState<ConflictResponse | null>(null);
  const [defaultDate, setDefaultDate] = useState<Date | undefined>(undefined);
  const [lastRefresh, setLastRefresh] = useState<string>('');
  const calendarRef = useRef<any>(null);

  const fetchEvents = useCallback(async () => {
    if (!user) return;
    setLoading(true);
    try {
      const res = await getEvents();
      setEvents(res.data.events);
      setLastRefresh(new Date().toLocaleTimeString());
    } catch (err) {
      console.error('Failed to fetch events:', err);
    } finally {
      setLoading(false);
    }
  }, [user]);

  // Initial fetch and polling (every 10 seconds)
  useEffect(() => {
    fetchEvents();
    const interval = setInterval(fetchEvents, 10000);
    return () => clearInterval(interval);
  }, [fetchEvents, refreshSignal]);

  // Transform events for FullCalendar
  const calendarEvents = events.map((event) => ({
    id: event.google_event_id,
    title: `${event.summary} (${event.creator_name || event.creator_email})`,
    start: event.start_time,
    end: event.end_time,
    backgroundColor: getUserColor(event.creator_email),
    borderColor: getUserColor(event.creator_email),
    extendedProps: {
      ...event,
    },
  }));

  const handleDateClick = (info: any) => {
    setSelectedEvent(null);
    setConflict(null);
    setModalMode('create');
    setDefaultDate(info.date);
    setModalOpen(true);
  };

  const handleEventClick = (info: any) => {
    const event = info.event.extendedProps as CalendarEvent;
    setSelectedEvent(event);
    setConflict(null);
    setModalMode('edit');
    setModalOpen(true);
  };

  const handleCreateSubmit = async (formData: EventFormData, force = false) => {
    const isoStart = new Date(formData.start_time).toISOString();
    const isoEnd = new Date(formData.end_time).toISOString();
    
    try {
      const res = await createEvent({
        summary: formData.summary,
        description: formData.description,
        start_time: isoStart,
        end_time: isoEnd,
        timezone: formData.timezone,
      }, force);

      if (res.data.success) {
        setModalOpen(false);
        setConflict(null);
        await fetchEvents();
      } else if (res.data.conflict) {
        setConflict(res.data.conflict);
      }
    } catch (err: unknown) {
      alert(`Error: ${getErrorMessage(err)}`);
    }
  };

  const handleEditSubmit = async (formData: EventFormData, force = false) => {
    if (!selectedEvent) return;
    
    const isoStart = new Date(formData.start_time).toISOString();
    const isoEnd = new Date(formData.end_time).toISOString();
    
    try {
      const res = await updateEvent(selectedEvent.google_event_id, {
        summary: formData.summary,
        description: formData.description,
        start_time: isoStart,
        end_time: isoEnd,
        timezone: formData.timezone,
      }, force);

      if (res.data.success) {
        setModalOpen(false);
        setConflict(null);
        await fetchEvents();
      } else if (res.data.conflict) {
        setConflict(res.data.conflict);
      }
    } catch (err: unknown) {
      alert(`Error: ${getErrorMessage(err)}`);
    }
  };

  const handleDelete = async () => {
    if (!selectedEvent) return;
    if (!confirm(`Delete "${selectedEvent.summary}"?`)) return;
    
    try {
      await deleteEvent(selectedEvent.google_event_id);
      setModalOpen(false);
      await fetchEvents();
    } catch (err: unknown) {
      alert(`Error: ${getErrorMessage(err)}`);
    }
  };

  return (
    <div className="h-full">
      {/* Toolbar */}
      <div className="flex items-center justify-between mb-4 flex-wrap gap-2">
        <div className="flex items-center gap-3">
          <button
            onClick={fetchEvents}
            disabled={loading}
            className="px-4 py-2 bg-blue-600 text-white rounded-lg hover:bg-blue-700 
                       transition text-sm font-medium disabled:opacity-50 flex items-center gap-2"
          >
            {loading ? (
              <span className="animate-spin">⟳</span>
            ) : (
              <span>🔄</span>
            )}
            Refresh
          </button>
          <span className="text-xs text-gray-500">
            Last updated: {lastRefresh || 'Never'}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={() => {
              setSelectedEvent(null);
              setConflict(null);
              setModalMode('create');
              setDefaultDate(new Date());
              setModalOpen(true);
            }}
            className="px-4 py-2 bg-green-600 text-white rounded-lg hover:bg-green-700 
                       transition text-sm font-medium"
          >
            + New Event
          </button>
        </div>
      </div>

      {/* User Legend */}
      <div className="flex items-center gap-4 mb-4 flex-wrap">
        {Object.entries(userColorMap).map(([email, color]) => (
          <div key={email} className="flex items-center gap-2 text-sm">
            <div
              className="w-3 h-3 rounded-full"
              style={{ backgroundColor: color }}
            />
            <span className="text-gray-600">{email}</span>
          </div>
        ))}
      </div>

      {/* Calendar */}
      <div className="bg-white rounded-xl shadow-sm border p-4">
        <FullCalendar
          ref={calendarRef}
          plugins={[dayGridPlugin, timeGridPlugin, interactionPlugin]}
          initialView="timeGridWeek"
          headerToolbar={{
            left: 'prev,next today',
            center: 'title',
            right: 'dayGridMonth,timeGridWeek,timeGridDay',
          }}
          events={calendarEvents}
          dateClick={handleDateClick}
          eventClick={handleEventClick}
          editable={false}
          selectable={true}
          nowIndicator={true}
          allDaySlot={false}
          slotMinTime="06:00:00"
          slotMaxTime="22:00:00"
          height="auto"
          aspectRatio={1.8}
          eventTimeFormat={{
            hour: '2-digit',
            minute: '2-digit',
            meridiem: 'short',
          }}
        />
      </div>

      {/* Event Modal */}
      <EventModal
        isOpen={modalOpen}
        onClose={() => {
          setModalOpen(false);
          setConflict(null);
        }}
        onSubmit={modalMode === 'create' ? handleCreateSubmit : handleEditSubmit}
        onDelete={modalMode === 'edit' ? handleDelete : undefined}
        event={selectedEvent}
        conflict={conflict}
        mode={modalMode}
        defaultDate={defaultDate}
      />
    </div>
  );
}