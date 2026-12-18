import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, apiV2 } from '../api/v2';
import type {
  FinalReview,
  FormalSubmission,
  IssueAnchor,
  SpecSnapshot,
  VersionDetail,
  WorkspaceIssue,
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
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [runRefresh, setRunRefresh] = useState(0);
  const [issueAnchor, setIssueAnchor] = useState<IssueAnchor | null>(null);
  const [draftIndex, setDraftIndex] = useState<number | null>(null);
  const [workspaceIssues, setWorkspaceIssues] = useState<WorkspaceIssue[]>([]);
  const [issuesRefresh, setIssuesRefresh] = useState(0);
  const [activeIssueId, setActiveIssueId] = useState<string | null>(null);
  const [issueSelectTick, setIssueSelectTick] = useState(0);
  const [versionDetail, setVersionDetail] = useState<VersionDetail | null>(null);
  const [loadingVersion, setLoadingVersion] = useState(false);
  const [activeViolationId, setActiveViolationId] = useState<string | null>(null);
  const [submissions, setSubmissions] = useState<FormalSubmission[]>([]);
  const [workspaceReviews, setWorkspaceReviews] = useState<FinalReview[]>([]);
  const [annotatedPageMode, setAnnotatedPageMode] = useState<'issues_only' | 'full'>('issues_only');
  const [downloadingAnnotatedVersionId, setDownloadingAnnotatedVersionId] = useState<string | null>(null);

  const selectedVersionIdRef = useRef<string | null>(null);
  const selectedRunIdRef = useRef<string | null>(null);
  selectedVersionIdRef.current = selectedVersionId;
  selectedRunIdRef.current = selectedRunId;

  const setSelectedVersionId = useCallback((id: string | null) => {
    setIssueAnchor(null);
    setDraftIndex(null);
    setActiveIssueId(null);
    selectVersion(id);
    setSelectedRunId(null);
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
    Promise.all([
      apiV2.listSubmissions(workspaceId).catch(() => [] as FormalSubmission[]),
      apiV2.listWorkspaceReviews(workspaceId).catch(() => [] as FinalReview[]),
    ]).then(([subs, revs]) => {
      setSubmissions(subs);
      setWorkspaceReviews(revs);
    });
  }, []);

  useEffect(() => {
    if (!activeWorkspaceId) {
      setSubmissions([]);
      setWorkspaceReviews([]);
      setWorkspaceIssues([]);
      setActiveIssueId(null);
      return;
    }
    loadWorkspaceDelivery(activeWorkspaceId);
  }, [activeWorkspaceId, loadWorkspaceDelivery]);

  useEffect(() => {
    if (!activeWorkspaceId) return;
    let live = true;
    apiV2
      .listIssues(activeWorkspaceId)
      .then((rows) => { if (live) setWorkspaceIssues(rows); })
      .catch(() => { if (live) setWorkspaceIssues([]); });
    return () => { live = false; };
  }, [activeWorkspaceId, selectedVersionId, versionDetail?.run_id, issuesRefresh]);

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
        const detail = await apiV2.getVersion(activeWorkspaceId!, selectedVersionId!, selectedRunId);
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
  }, [activeWorkspaceId, selectedVersionId, selectedRunId, runRefresh, notify, setWorkspaces]);

  const handleDownloadAnnotatedPdf = useCallback(
    async (target: { id: string; version_no: number; file_name: string; run_id?: string | null }) => {
      if (!activeWorkspaceId || downloadingAnnotatedVersionId !== null) return;
      setDownloadingAnnotatedVersionId(target.id);
      try {
        const { blob, filename } = await apiV2.exportVersionAnnotatedPdf(activeWorkspaceId, target.id, {
          pageMode: annotatedPageMode,
          runId: target.run_id ?? undefined,
          onStatus: (st) => {
            if (st === 'queued') notify(`v${target.version_no} 批注版导出排队中…`);
          },
        });
        const stem = target.file_name.replace(/\.(docx|pdf)$/i, '');
        const resolvedName = filename || `${stem}_v${target.version_no}_批注版.pdf`;
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = resolvedName;
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
        notify(`已下载 v${target.version_no} 批注版 PDF`);
      } catch (err) {
        notify(err instanceof ApiError ? err.message : `导出 v${target.version_no} 批注版 PDF 失败`);
      } finally {
        setDownloadingAnnotatedVersionId(null);
      }
    },
    [activeWorkspaceId, annotatedPageMode, downloadingAnnotatedVersionId, notify],
  );

  const resetWorkspaceState = useCallback(() => {
    setActiveWorkspaceId(null);
    setSelectedVersionId(null);
    setVersionDetail(null);
    setSubmissions([]);
    setWorkspaceReviews([]);
  }, [setSelectedVersionId]);

  return {
    activeWorkspaceId,
    setActiveWorkspaceId,
    activeWorkspace,
    activeSnapshot,
    selectedVersionId,
    selectVersion,
    setSelectedVersionId,
    selectedRunId,
    setSelectedRunId,
    setRunRefresh,
    issueAnchor,
    setIssueAnchor,
    draftIndex,
    setDraftIndex,
    workspaceIssues,
    setWorkspaceIssues,
    setIssuesRefresh,
    activeIssueId,
    setActiveIssueId,
    issueSelectTick,
    setIssueSelectTick,
    versionDetail,
    setVersionDetail,
    loadingVersion,
    activeViolationId,
    setActiveViolationId,
    submissions,
    workspaceReviews,
    annotatedPageMode,
    setAnnotatedPageMode,
    downloadingAnnotatedVersionId,
    selectedVersionIdRef,
    selectedRunIdRef,
    loadWorkspaceDelivery,
    handleDownloadAnnotatedPdf,
    resetWorkspaceState,
  };
}
