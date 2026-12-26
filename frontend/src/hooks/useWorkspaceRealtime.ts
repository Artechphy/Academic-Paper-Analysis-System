import { useEffect, useState, type MutableRefObject } from 'react';
import { apiV2 } from '../api/v2';
import { subscribeWorkspaceEvents } from '../api/workspaceStream';
import type {
  Account,
  RealtimeConnectionState,
  VersionDetail,
  WorkspaceSummary,
} from '../types/v2';

interface UseWorkspaceRealtimeOptions {
  enabled: boolean;
  workspaceId: string | null;
  user: Account | null;
  selectedVersionIdRef: MutableRefObject<string | null>;
  onSelectVersion: (id: string | null) => void;
  onWorkspaceUpdated: (updated: WorkspaceSummary) => void;
  onVersionDetailUpdated: (detail: VersionDetail) => void;
  onLoadDelivery: (workspaceId: string) => void;
}

export function useWorkspaceRealtime({
  enabled,
  workspaceId,
  user,
  selectedVersionIdRef,
  onSelectVersion,
  onWorkspaceUpdated,
  onVersionDetailUpdated,
  onLoadDelivery,
}: UseWorkspaceRealtimeOptions): RealtimeConnectionState {
  const [realtimeState, setRealtimeState] = useState<RealtimeConnectionState>('connecting');

  useEffect(() => {
    if (!enabled || !workspaceId || !user || user.role === 'secretary') {
      return;
    }
    let disposed = false;
    let workspaceBusy = false;
    let workspaceQueued = false;

    const refreshWorkspaceSnapshot = async (targetVersionId: string | null) => {
      if (workspaceBusy) {
        workspaceQueued = true;
        return;
      }
      workspaceBusy = true;
      try {
        do {
          workspaceQueued = false;
          const updated = await apiV2.getWorkspace(workspaceId);
          if (disposed) return;
          onWorkspaceUpdated(updated);
          const currentVersionId = selectedVersionIdRef.current;
          if (!currentVersionId && targetVersionId) {
            onSelectVersion(targetVersionId);
          } else if (currentVersionId && (!targetVersionId || targetVersionId === currentVersionId)) {
            const detail = await apiV2.getVersion(workspaceId, currentVersionId);
            if (!disposed) onVersionDetailUpdated(detail);
          }
        } while (workspaceQueued && !disposed);
      } catch {
        // Transient fetch errors will recover on subsequent event or resync.
      } finally {
        workspaceBusy = false;
      }
    };

    const fullResync = () => {
      void refreshWorkspaceSnapshot(null);
      onLoadDelivery(workspaceId);
    };

    const unsubscribe = subscribeWorkspaceEvents(workspaceId, {
      onStateChange: (state) => {
        if (!disposed) setRealtimeState(state);
      },
      onEvent: (event) => {
        // Events about opinions change nothing that the page shows.
        if (disposed || event.kind === 'issue_created' || event.kind === 'issue_event') return;
        void refreshWorkspaceSnapshot(event.version_id);
      },
      onResync: () => {
        if (!disposed) fullResync();
      },
    });

    return () => {
      disposed = true;
      unsubscribe();
    };
  }, [
    enabled,
    workspaceId,
    user,
    selectedVersionIdRef,
    onSelectVersion,
    onWorkspaceUpdated,
    onVersionDetailUpdated,
    onLoadDelivery,
  ]);

  return realtimeState;
}
