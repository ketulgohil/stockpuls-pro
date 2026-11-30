/**
 * Journal Store - Paper Trading Trade Journal Management
 */

import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';
import type { JournalEntry } from '@/api/endpoints';

interface JournalState {
  journalEntries: JournalEntry[];
  addJournalEntry: (entry: Omit<JournalEntry, 'id'>) => void;
  updateJournalEntry: (id: string, updates: Partial<JournalEntry>) => void;
  deleteJournalEntry: (id: string) => void;
  getJournalEntriesByTrade: (tradeId: string) => JournalEntry[];
  getJournalEntriesBySymbol: (symbol: string) => JournalEntry[];
  getJournalEntriesByDateRange: (start: number, end: number) => JournalEntry[];
  clearJournal: () => void;
}

const generateId = () => `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;

export const useJournalStore = create<JournalState>()(
  persist(
    (set, get) => ({
      journalEntries: [],

      addJournalEntry: (entry) =>
        set((state) => ({
          journalEntries: [{ ...entry, id: generateId() }, ...state.journalEntries],
        })),

      updateJournalEntry: (id, updates) =>
        set((state) => ({
          journalEntries: state.journalEntries.map((j) =>
            j.id === id ? { ...j, ...updates } : j
          ),
        })),

      deleteJournalEntry: (id) =>
        set((state) => ({
          journalEntries: state.journalEntries.filter((j) => j.id !== id),
        })),

      getJournalEntriesByTrade: (tradeId) =>
        get().journalEntries.filter((j) => j.tradeId === tradeId),

      getJournalEntriesBySymbol: (symbol) =>
        get().journalEntries.filter((j) => j.symbol === symbol),

      getJournalEntriesByDateRange: (start, end) =>
        get().journalEntries.filter((j) => j.date >= start && j.date <= end),

      clearJournal: () => set({ journalEntries: [] }),
    }),
    {
      name: 'stockpulse-paper-trading-journal',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({ journalEntries: state.journalEntries }),
    }
  )
);