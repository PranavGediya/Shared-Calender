'use client';

import React, { useState, useEffect } from 'react';
import { CalendarEvent, AlternativeSlot, ConflictResponse } from '@/lib/api';
import { format } from 'date-fns';

interface EventModalProps {
  isOpen: boolean;
  onClose: () => void;
  onSubmit: (data: EventFormData, force?: boolean) => Promise<void>;
  onDelete?: () => Promise<void>;
  event?: CalendarEvent | null;
  conflict?: ConflictResponse | null;
  mode: 'create' | 'edit';
  defaultDate?: Date;
}

export interface EventFormData {
  summary: string;
  description: string;
  start_time: string;
  end_time: string;
  timezone: string;
}

export default function EventModal({
  isOpen,
  onClose,
  onSubmit,
  onDelete,
  event,
  conflict,
  mode,
  defaultDate,
}: EventModalProps) {
  const [formData, setFormData] = useState<EventFormData>({
    summary: '',
    description: '',
    start_time: '',
    end_time: '',
    timezone: 'Asia/Kolkata',
  });
  const [loading, setLoading] = useState(false);
  const [showConflict, setShowConflict] = useState(false);
  const [currentConflict, setCurrentConflict] = useState<ConflictResponse | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);

  useEffect(() => {
    if (event && mode === 'edit') {
      const startDt = new Date(event.start_time);
      const endDt = new Date(event.end_time);
      setFormData({
        summary: event.summary,
        description: event.description || '',
        start_time: format(startDt, "yyyy-MM-dd'T'HH:mm"),
        end_time: format(endDt, "yyyy-MM-dd'T'HH:mm"),
        timezone: event.timezone || 'Asia/Kolkata',
      });
    } else if (defaultDate) {
      const start = format(defaultDate, "yyyy-MM-dd'T'HH:mm");
      const end = format(new Date(defaultDate.getTime() + 60 * 60 * 1000), "yyyy-MM-dd'T'HH:mm");
      setFormData({
        summary: '',
        description: '',
        start_time: start,
        end_time: end,
        timezone: 'Asia/Kolkata',
      });
    }
    setShowConflict(false);
    setCurrentConflict(null);
    setValidationError(null);
  }, [event, mode, defaultDate, isOpen]);

  useEffect(() => {
    if (conflict) {
      setCurrentConflict(conflict);
      setShowConflict(true);
    }
  }, [conflict]);

  const handleSubmit = async (e: React.FormEvent, force = false) => {
    e.preventDefault();
    const startTime = new Date(formData.start_time).getTime();
    const endTime = new Date(formData.end_time).getTime();
    if (!Number.isFinite(startTime) || !Number.isFinite(endTime) || endTime <= startTime) {
      setValidationError('End date and time must be after the start date and time.');
      return;
    }
    setValidationError(null);
    setLoading(true);
    try {
      await onSubmit(formData, force);
    } catch (err: any) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const handleAlternativeClick = (slot: AlternativeSlot) => {
    const startDt = new Date(slot.start_time);
    const endDt = new Date(slot.end_time);
    setFormData(prev => ({
      ...prev,
      start_time: format(startDt, "yyyy-MM-dd'T'HH:mm"),
      end_time: format(endDt, "yyyy-MM-dd'T'HH:mm"),
      timezone: slot.timezone,
    }));
    setShowConflict(false);
    setCurrentConflict(null);
  };

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 bg-black bg-opacity-50 flex items-center justify-center z-50 p-4">
      <div className="bg-white rounded-xl shadow-2xl w-full max-w-lg max-h-[90vh] overflow-y-auto">
        {/* Header */}
        <div className="flex items-center justify-between p-6 border-b">
          <h2 className="text-xl font-semibold text-gray-800">
            {mode === 'create' ? '📅 New Event' : '✏️ Edit Event'}
          </h2>
          <button
            onClick={onClose}
            className="text-gray-400 hover:text-gray-600 text-2xl leading-none"
          >
            ×
          </button>
        </div>

        {/* Conflict Warning */}
        {showConflict && currentConflict && (
          <div className="mx-6 mt-4 p-4 bg-red-50 border border-red-200 rounded-lg">
            <h3 className="text-red-800 font-semibold flex items-center gap-2">
              ⚠️ Scheduling Conflict Detected
            </h3>
            <p className="text-red-700 text-sm mt-1">{currentConflict.message}</p>
            
            {currentConflict.conflicts.map((c, i) => (
              <div key={i} className="mt-2 text-sm text-red-600">
                <strong>{c.conflicting_user_name}</strong> has "{c.conflicting_event_summary}" 
                from {new Date(c.conflicting_start).toLocaleTimeString()} to {new Date(c.conflicting_end).toLocaleTimeString()}
              </div>
            ))}

            {currentConflict.alternative_slots.length > 0 && (
              <div className="mt-3">
                <p className="text-sm font-medium text-gray-700">Available alternative slots:</p>
                <div className="flex flex-wrap gap-2 mt-2">
                  {currentConflict.alternative_slots.map((slot, i) => (
                    <button
                      key={i}
                      onClick={() => handleAlternativeClick(slot)}
                      className="px-3 py-1.5 bg-green-100 text-green-800 rounded-md text-sm 
                                 hover:bg-green-200 transition border border-green-300"
                    >
                      {new Date(slot.start_time).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })} - 
                      {new Date(slot.end_time).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Form */}
        <form onSubmit={(e) => handleSubmit(e, false)} className="p-6 space-y-4">
          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Event Title *</label>
            <input
              type="text"
              required
              value={formData.summary}
              onChange={(e) => setFormData({ ...formData, summary: e.target.value })}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 
                         focus:ring-blue-500 focus:border-blue-500 outline-none"
              placeholder="e.g., Team Standup"
            />
          </div>

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Description</label>
            <textarea
              value={formData.description}
              onChange={(e) => setFormData({ ...formData, description: e.target.value })}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 
                         focus:ring-blue-500 focus:border-blue-500 outline-none"
              rows={2}
              placeholder="Optional description"
            />
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">Start Time *</label>
              <input
                type="datetime-local"
                required
                value={formData.start_time}
                onChange={(e) => {
                  setFormData({ ...formData, start_time: e.target.value });
                  setValidationError(null);
                }}
                className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 
                           focus:ring-blue-500 focus:border-blue-500 outline-none"
              />
            </div>
            <div>
              <label className="block text-sm font-medium text-gray-700 mb-1">End Time *</label>
              <input
                type="datetime-local"
                required
                value={formData.end_time}
                onChange={(e) => {
                  setFormData({ ...formData, end_time: e.target.value });
                  setValidationError(null);
                }}
                className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 
                           focus:ring-blue-500 focus:border-blue-500 outline-none"
              />
            </div>
          </div>

          {validationError && (
            <p role="alert" className="text-sm text-red-600">
              {validationError}
            </p>
          )}

          <div>
            <label className="block text-sm font-medium text-gray-700 mb-1">Timezone</label>
            <select
              value={formData.timezone}
              onChange={(e) => setFormData({ ...formData, timezone: e.target.value })}
              className="w-full px-3 py-2 border border-gray-300 rounded-lg focus:ring-2 
                         focus:ring-blue-500 focus:border-blue-500 outline-none"
            >
              <option value="Asia/Kolkata">IST (Asia/Kolkata)</option>
              <option value="UTC">UTC</option>
              <option value="America/New_York">EST (America/New_York)</option>
              <option value="America/Los_Angeles">PST (America/Los_Angeles)</option>
              <option value="Europe/London">GMT (Europe/London)</option>
            </select>
          </div>

          {/* Buttons */}
          <div className="flex gap-3 pt-2">
            <button
              type="submit"
              disabled={loading}
              className="flex-1 bg-blue-600 text-white py-2.5 rounded-lg hover:bg-blue-700 
                         transition disabled:opacity-50 font-medium"
            >
              {loading ? 'Saving...' : mode === 'create' ? 'Create Event' : 'Update Event'}
            </button>
            
            {showConflict && (
              <button
                type="button"
                onClick={(e) => handleSubmit(e as any, true)}
                disabled={loading}
                className="px-4 py-2.5 bg-amber-500 text-white rounded-lg hover:bg-amber-600 
                           transition disabled:opacity-50 font-medium text-sm"
              >
                Force Create
              </button>
            )}
            
            {mode === 'edit' && onDelete && (
              <button
                type="button"
                onClick={onDelete}
                disabled={loading}
                className="px-4 py-2.5 bg-red-600 text-white rounded-lg hover:bg-red-700 
                           transition disabled:opacity-50 font-medium text-sm"
              >
                Delete
              </button>
            )}
          </div>
        </form>
      </div>
    </div>
  );
}