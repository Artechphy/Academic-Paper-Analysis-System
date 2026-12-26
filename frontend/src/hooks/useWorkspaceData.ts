import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, apiV2 } from '../api/v2';
import type {
  FormalSubmission,
  ParagraphAnchor,
  SpecSnapshot,
  VersionDetail,
  WorkspaceSummary,
} from '../types/v2';

interface UseWorkspaceDataOptions {
  workspaces: WorkspaceSummary[];
  setWorkspaces: React.Dispatch<React.SetStateAction<WorkspaceSummary[]>>;
  notify: (msg: string) => void;
}

export function useWorkspaceData({
  workspaces,
  setWorkspaces,
  notify,
}: UseWorkspaceDataOptions) {
  const [activeWorkspaceId, setActiveWorkspaceId] = useState<string | null>(null);
  const [activeSnapshot, setActiveSnapshot] = useState<SpecSnapshot | null>(null);
  const [selectedVersionId, selectVersion] = useState<string | null>(null);
  const [focusAnchor, setFocusAnchor] = useState<ParagraphAnchor | null>(null);
  const [versionDetail, setVersionDetail] = useState<VersionDetail | null>(null);
  const [loadingVersion, setLoadingVersion] = useState(false);
  const [submissions, setSubmissions] = useState<FormalSubmission[]>([]);

  const selectedVersionIdRef = useRef<string | null>(null);
  selectedVersionIdRef.current = selectedVersionId;

  const setSelectedVersionId = useCallback((id: string | null) => {
    setFocusAnchor(null);
    selectVersion(id);
  }, []);

  const activeWorkspace = workspaces.find((w) => w.id === activeWorkspaceId) ?? null;

  useEffect(() => {
    if (!activeWorkspace?.active_spec_snapshot_id) {
      setActiveSnapshot(null);
      return;
    }
    apiV2
      .getSpecSnapshot(activeWorkspace.active_spec_snapshot_id)
      .then(setActiveSnapshot)
      .catch(() => setActiveSnapshot(null));
  }, [activeWorkspace?.active_spec_snapshot_id]);

  const loadWorkspaceDelivery = useCallback((workspaceId: string) => {
    apiV2.listSubmissions(workspaceId).then(setSubmissions).catch(() => setSubmissions([]));
  }, []);

  useEffect(() => {
    if (!activeWorkspaceId) {
      setSubmissions([]);
      return;
    }
    loadWorkspaceDelivery(activeWorkspaceId);
  }, [activeWorkspaceId, loadWorkspaceDelivery]);

  useEffect(() => {
    if (!activeWorkspaceId || !selectedVersionId) {
      setVersionDetail(null);
      return;
    }
    let cancelled = false;
    let pollTimer: number | null = null;

    async function fetchVersion(initial: boolean) {
      if (initial) setLoadingVersion(true);
      try {
        const detail = await apiV2.getVersion(activeWorkspaceId!, selectedVersionId!);
        if (cancelled) return;
        setVersionDetail(detail);
        if (detail.analysis_status === 'pending' || detail.analysis_status === 'running') {
          pollTimer = window.setTimeout(() => fetchVersion(false), 1200);
        } else {
          const updated = await apiV2.getWorkspace(activeWorkspaceId!);
          if (!cancelled) {
            setWorkspaces((prev) => prev.map((w) => (w.id === updated.id ? updated : w)));
          }
        }
      } catch (err) {
        if (!cancelled) notify(err instanceof ApiError ? err.message : '加载版本详情失败');
      } finally {
        if (!cancelled && initial) setLoadingVersion(false);
      }
    }

    fetchVersion(true);
    return () => {
      cancelled = true;
      if (pollTimer !== null) window.clearTimeout(pollTimer);
    };
  }, [activeWorkspaceId, selectedVersionId, notify, setWorkspaces]);

  const resetWorkspaceState = useCallback(() => {
    setActiveWorkspaceId(null);
    setSelectedVersionId(null);
    setVersionDetail(null);
    setSubmissions([]);
  }, [setSelectedVersionId]);

  return {
    activeWorkspaceId,
    setActiveWorkspaceId,
    activeWorkspace,
    activeSnapshot,
    selectedVersionId,
    selectVersion,
    setSelectedVersionId,
    focusAnchor,
    setFocusAnchor,
    versionDetail,
    setVersionDetail,
    loadingVersion,
    submissions,
    selectedVersionIdRef,
    loadWorkspaceDelivery,
    resetWorkspaceState,
  };
}
