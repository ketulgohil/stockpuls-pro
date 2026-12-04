import { create } from 'zustand';
import { persist, createJSONStorage } from 'zustand/middleware';

export type Density = 'compact' | 'comfortable';
export type WsStatus = 'connected' | 'connecting' | 'disconnected' | 'error';

export interface AppState {
  // Navigation & UI
  sidebarCollapsed: boolean;
  mobileDrawerOpen: boolean;
  activeTab: string;
  activeSubTab: Record<string, string>;

  // Preferences
  theme: 'dark'; // Dark OLED locked
  density: Density;
  reducedMotion: boolean;

  // Real-time telemetry
  wsStatus: WsStatus;
  wsLatency: number;

  // Actions
  toggleSidebar: () => void;
  setSidebarCollapsed: (collapsed: boolean) => void;
  setMobileDrawerOpen: (open: boolean) => void;
  setActiveTab: (tab: string) => void;
  setActiveSubTab: (parent: string, subTab: string) => void;
  setDensity: (density: Density) => void;
  setReducedMotion: (reduced: boolean) => void;
  setWsStatus: (status: WsStatus) => void;
  setWsLatency: (latency: number) => void;
}

export const useAppStore = create<AppState>()(
  persist(
    (set) => ({
      sidebarCollapsed: false,
      mobileDrawerOpen: false,
      activeTab: 'dashboard',
      activeSubTab: {
        'upstox': 'scanner',
        'traderdesk': 'step-1',
        'paper-trading': 'positions',
      },
      theme: 'dark',
      density: 'compact',
      reducedMotion: false,
      wsStatus: 'disconnected',
      wsLatency: 0,

      toggleSidebar: () =>
        set((state) => ({ sidebarCollapsed: !state.sidebarCollapsed })),

      setSidebarCollapsed: (collapsed: boolean) =>
        set({ sidebarCollapsed: collapsed }),

      setMobileDrawerOpen: (open: boolean) =>
        set({ mobileDrawerOpen: open }),

      setActiveTab: (tab: string) =>
        set({ activeTab: tab }),

      setActiveSubTab: (parent: string, subTab: string) =>
        set((state) => ({
          activeSubTab: {
            ...state.activeSubTab,
            [parent]: subTab,
          },
        })),

      setDensity: (density: Density) =>
        set({ density }),

      setReducedMotion: (reducedMotion: boolean) =>
        set({ reducedMotion }),

      setWsStatus: (wsStatus: WsStatus) =>
        set({ wsStatus }),

      setWsLatency: (wsLatency: number) =>
        set({ wsLatency }),
    }),
    {
      name: 'stockpulse-app-storage',
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({
        sidebarCollapsed: state.sidebarCollapsed,
        activeTab: state.activeTab,
        activeSubTab: state.activeSubTab,
        density: state.density,
        reducedMotion: state.reducedMotion,
      }),
    }
  )
);
