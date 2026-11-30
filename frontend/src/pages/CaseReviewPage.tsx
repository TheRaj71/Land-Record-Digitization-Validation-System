import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Download,
  Edit3,
  ExternalLink,
  FileText,
  Hand,
  History,
  Play,
  Plus,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Undo2,
  XCircle,
} from 'lucide-react';
import { useAppAuth } from '../contexts/AuthContext';
import { Card, ErrorBanner, LoadingState, PageHeader } from '../components/ui/States';
import { RecommendationBadge, StatusBadge } from '../components/ui/Badge';
import {
  formatBytes,
  formatDateTime,
  formatDocType,
  formatEnumLabel,
  formatFieldValue,
} from '../lib/format';
import type {
  AdminCaseHistoryPayload,
  AdminCaseReviewPayload,
  CaseDetail,
  DocType,
  ExtractedFieldItem,
} from '../types/api';

type AdminTab = 'fields' | 'canonical' | 'flags' | 'decision' | 'history';

export function CaseReviewPage() {
  const { caseId } = useParams<{ caseId: string }>();
  const { api, isAdmin } = useAppAuth();

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);

  const [adminReview, setAdminReview] = useState<AdminCaseReviewPayload | null>(null);
  const [adminHistory, setAdminHistory] = useState<AdminCaseHistoryPayload | null>(null);
  const [citizenCase, setCitizenCase] = useState<CaseDetail | null>(null);
  const [citizenSignedUrl, setCitizenSignedUrl] = useState<string | null>(null);

  const [selectedDocId, setSelectedDocId] = useState<string>('');
  const [showOcrText, setShowOcrText] = useState(false);
  const [activeTab, setActiveTab] = useState<AdminTab>('fields');

  // Admin inline edit states
  const [editingField, setEditingField] = useState<ExtractedFieldItem | null>(null);
  const [editValue, setEditValue] = useState('');
  const [editReason, setEditReason] = useState('');

  const [addingField, setAddingField] = useState(false);
  const [newFieldKey, setNewFieldKey] = useState('');
  const [newFieldValue, setNewFieldValue] = useState('');
  const [newFieldReason, setNewFieldReason] = useState('');

  const [resolvingFlagId, setResolvingFlagId] = useState<string | null>(null);
  const [flagNote, setFlagNote] = useState('');
  const [flagStatus, setFlagStatus] = useState<'RESOLVED' | 'OVERRIDDEN' | 'OPEN'>('RESOLVED');

  const [decisionNote, setDecisionNote] = useState('');
  const [busy, setBusy] = useState(false);

  const loadWorkspace = useCallback(async () => {
    if (!caseId) return;
    setLoading(true);
    setError(null);
    try {
      if (isAdmin) {
        const [reviewRes, historyRes] = await Promise.all([
          api.getAdminCaseReview(caseId),
          api.getAdminCaseHistory(caseId),
        ]);
        setAdminReview(reviewRes);
        setAdminHistory(historyRes);
        if (reviewRes.documents.length > 0 && !selectedDocId) {
          setSelectedDocId(reviewRes.documents[0].id);
        }
      } else {
        const detail = await api.getCase(caseId);
        setCitizenCase(detail);
        if (detail.documents.length > 0 && !selectedDocId) {
          setSelectedDocId(detail.documents[0].id);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load case details.');
    } finally {
      setLoading(false);
    }
  }, [api, caseId, isAdmin, selectedDocId]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  // Auto-poll while the case is in SUBMITTED or PROCESSING
  useEffect(() => {
    const status = isAdmin ? adminReview?.case.status : citizenCase?.status;
    if (status !== 'SUBMITTED' && status !== 'PROCESSING') return;

    const timer = window.setInterval(() => {
      void loadWorkspace();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [isAdmin, adminReview?.case.status, citizenCase?.status, loadWorkspace]);

  // Fetch signed URL for citizen view when selectedDocId changes
  useEffect(() => {
    if (isAdmin || !selectedDocId) return;
    let cancelled = false;
    api.getDocumentSignedUrl(selectedDocId).then((res) => {
      if (!cancelled) setCitizenSignedUrl(res.url);
    }).catch(() => {
      if (!cancelled) setCitizenSignedUrl(null);
    });
    return () => {
      cancelled = true;
    };
  }, [api, isAdmin, selectedDocId]);

  if (loading) return <LoadingState message="Loading document verification workspace..." />;
  if (error) return <ErrorBanner message={error} onRetry={loadWorkspace} />;

  const caseObj = isAdmin ? adminReview?.case : citizenCase;
  if (!caseObj) return <ErrorBanner message="Case not found." />;

  const docs = isAdmin ? adminReview?.documents ?? [] : citizenCase?.documents ?? [];
  const activeAdminDoc = isAdmin
    ? adminReview?.documents.find((d) => d.id === selectedDocId) ?? adminReview?.documents[0]
    : null;
  const activeCitizenDoc = !isAdmin
    ? citizenCase?.documents.find((d) => d.id === selectedDocId) ?? citizenCase?.documents[0]
    : null;

  const activeDoc = activeAdminDoc || activeCitizenDoc;
  const previewUrl = isAdmin ? activeAdminDoc?.signed_url : citizenSignedUrl;
  const canEditFields =
    isAdmin && (caseObj.status === 'AI_REVIEWED' || caseObj.status === 'UNDER_REVIEW');

  const handleConfirmField = async (fieldId: string) => {
    setBusy(true);
    setActionMsg(null);
    try {
      await api.confirmExtractedField(fieldId);
      setActionMsg('Field confirmed.');
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to confirm field.');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveFieldEdit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingField) return;
    setBusy(true);
    setActionMsg(null);
    try {
      let parsedValue: unknown = editValue;
      if (editingField.field_type === 'string_list') {
        parsedValue = editValue
          .split(',')
          .map((s) => s.trim())
          .filter(Boolean);
      }
      await api.editExtractedField(editingField.id, {
        value: parsedValue,
        reason: editReason.trim(),
      });
      setEditingField(null);
      setEditValue('');
      setEditReason('');
      setActionMsg('Field updated and risk score recalculated.');
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update field.');
    } finally {
      setBusy(false);
    }
  };

  const handleRevertField = async (fieldId: string) => {
    setBusy(true);
    setActionMsg(null);
    try {
      await api.revertExtractedField(fieldId, 'Reverted to original AI extraction');
      setActionMsg('Field reverted to AI value.');
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to revert field.');
    } finally {
      setBusy(false);
    }
  };

  const handleAddField = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeAdminDoc || !newFieldKey.trim()) return;
    setBusy(true);
    try {
      await api.addDocumentField(activeAdminDoc.id, {
        key: newFieldKey.trim(),
        value: newFieldValue.trim(),
        reason: newFieldReason.trim() || 'Added manually by officer',
      });
      setAddingField(false);
      setNewFieldKey('');
      setNewFieldValue('');
      setNewFieldReason('');
      setActionMsg('Manual field added and case re-evaluated.');
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to add field.');
    } finally {
      setBusy(false);
    }
  };

  const handleResolveFlag = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!resolvingFlagId) return;
    setBusy(true);
    try {
      await api.resolveFlag(resolvingFlagId, {
        status: flagStatus,
        note: flagNote.trim(),
      });
      setResolvingFlagId(null);
      setFlagNote('');
      setActionMsg('Flag updated and decision score recalculated.');
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to resolve flag.');
    } finally {
      setBusy(false);
    }
  };

  const handleDocTypeChange = async (docId: string, docType: DocType) => {
    setBusy(true);
    try {
      await api.updateDocumentType(docId, docType);
      setActionMsg('Document classification updated.');
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update document type.');
    } finally {
      setBusy(false);
    }
  };

  const handleDecision = async (decision: 'APPROVED' | 'REJECTED' | 'NEEDS_INFO') => {
    setBusy(true);
    setActionMsg(null);
    try {
      await api.decideCase(caseObj.id, { decision, note: decisionNote.trim() });
      setDecisionNote('');
      setActionMsg(`Case marked as ${formatEnumLabel(decision)}.`);
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to record decision.');
    } finally {
      setBusy(false);
    }
  };

  const handleClaimOrRelease = async (action: 'claim' | 'release') => {
    setBusy(true);
    try {
      if (action === 'claim') await api.claimCase(caseObj.id);
      else await api.releaseCase(caseObj.id);
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to ${action} case.`);
    } finally {
      setBusy(false);
    }
  };

  const handleCitizenSubmit = async () => {
    setBusy(true);
    try {
      await api.submitCase(caseObj.id);
      setActionMsg('Case submitted for AI verification.');
      await loadWorkspace();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to submit case.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex items-center gap-2 text-xs text-[#758078]">
        <Link to="/documents" className="inline-flex items-center gap-1 hover:text-[#174C3C]">
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to Documents
        </Link>
      </div>

      <PageHeader
        title={`${caseObj.reference_no} — Survey ${caseObj.claimed_survey_number}`}
        description={`${caseObj.claimed_owner_name} · ${caseObj.claimed_village}, ${caseObj.claimed_tehsil}, ${caseObj.claimed_district}, ${caseObj.claimed_state}`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={caseObj.status} />
            {isAdmin && adminReview?.latest_decision && (
              <RecommendationBadge
                recommendation={adminReview.latest_decision.recommendation}
                score={adminReview.latest_decision.score}
              />
            )}
            {isAdmin && caseObj.status === 'AI_REVIEWED' && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleClaimOrRelease('claim')}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#CBDAD0] bg-[#E8EFE9] px-3 py-1.5 text-xs font-medium text-[#174C3C] hover:bg-[#DCE7DE]"
              >
                <Hand className="h-3.5 w-3.5" />
                Claim Case
              </button>
            )}
            {isAdmin && caseObj.status === 'UNDER_REVIEW' && (
              <button
                type="button"
                disabled={busy}
                onClick={() => void handleClaimOrRelease('release')}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#E5EAE5] bg-white px-3 py-1.5 text-xs font-medium text-[#4E5A52] hover:bg-[#F7F8F5]"
              >
                <Undo2 className="h-3.5 w-3.5" />
                Release
              </button>
            )}
            {isAdmin && (
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setBusy(true);
                  api
                    .rerunCasePipeline(caseObj.id, 'OCR')
                    .then(() => {
                      setActionMsg('AI pipeline re-run started.');
                      return loadWorkspace();
                    })
                    .catch((e) => setError(e instanceof Error ? e.message : 'Failed to rerun.'))
                    .finally(() => setBusy(false));
                }}
                className="inline-flex items-center gap-1.5 rounded-lg border border-[#E5EAE5] bg-white px-3 py-1.5 text-xs font-medium text-[#202923] hover:bg-[#F7F8F5]"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Re-run Pipeline
              </button>
            )}
            {!isAdmin && (caseObj.status === 'DRAFT' || caseObj.status === 'NEEDS_INFO') && (
              <button
                type="button"
                disabled={busy || docs.length === 0}
                onClick={() => void handleCitizenSubmit()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-[#174C3C] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#103B2E] disabled:opacity-50"
              >
                <Play className="h-3.5 w-3.5" />
                Submit for Verification
              </button>
            )}
          </div>
        }
      />

      {actionMsg && (
        <div className="rounded-[10px] border border-[#C5E4D4] bg-[#E9F5EF] px-4 py-2.5 text-sm text-[#1D6D49]">
          {actionMsg}
        </div>
      )}

      {/* Split Workspace: Document Preview (Left) + Extracted Structured Data & Verification (Right) */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* LEFT PANE: Document Switcher & Preview */}
        <Card className="flex flex-col xl:col-span-6" padding="p-0">
          <div className="border-b border-[#E5EAE5] px-4 py-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-1.5">
                {docs.map((d) => (
                  <button
                    key={d.id}
                    type="button"
                    onClick={() => setSelectedDocId(d.id)}
                    className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-xs font-medium transition ${
                      activeDoc?.id === d.id
                        ? 'bg-[#174C3C] text-white'
                        : 'border border-[#E5EAE5] bg-[#F7F8F5] text-[#202923] hover:bg-[#E8EFE9]'
                    }`}
                  >
                    <FileText className="h-3.5 w-3.5" />
                    <span className="max-w-[140px] truncate">{d.file_name}</span>
                  </button>
                ))}
              </div>

              {previewUrl && (
                <div className="flex items-center gap-1.5">
                  {isAdmin && activeAdminDoc && (
                    <button
                      type="button"
                      onClick={() => setShowOcrText((v) => !v)}
                      className="rounded-md border border-[#E5EAE5] bg-white px-2.5 py-1 text-xs font-medium text-[#202923] hover:bg-[#F7F8F5]"
                    >
                      {showOcrText ? 'Show Document' : 'Show OCR Text'}
                    </button>
                  )}
                  <a
                    href={previewUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 rounded-md border border-[#E5EAE5] bg-white px-2.5 py-1 text-xs font-medium text-[#202923] hover:bg-[#F7F8F5]"
                  >
                    <ExternalLink className="h-3 w-3" />
                    Open
                  </a>
                  <a
                    href={previewUrl}
                    download={activeDoc?.file_name}
                    className="inline-flex items-center gap-1 rounded-md border border-[#E5EAE5] bg-white px-2.5 py-1 text-xs font-medium text-[#202923] hover:bg-[#F7F8F5]"
                  >
                    <Download className="h-3 w-3" />
                  </a>
                </div>
              )}
            </div>

            {activeDoc && (
              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-[#758078]">
                <span>
                  {formatBytes(activeDoc.size_bytes)} · {activeDoc.page_count || 1} page(s) ·{' '}
                  OCR: <strong className="text-[#202923]">{activeDoc.ocr_status}</strong>
                </span>
                {isAdmin && activeAdminDoc ? (
                  <div className="flex items-center gap-1.5">
                    <span>Classification:</span>
                    <select
                      value={
                        activeAdminDoc.doc_type_final ||
                        activeAdminDoc.doc_type_ai ||
                        activeAdminDoc.doc_type_user ||
                        'OTHER'
                      }
                      onChange={(e) =>
                        void handleDocTypeChange(activeAdminDoc.id, e.target.value as DocType)
                      }
                      className="rounded border border-[#E5EAE5] bg-white px-2 py-0.5 text-xs font-medium text-[#202923]"
                    >
                      <option value="SALE_DEED">Sale Deed</option>
                      <option value="RECORD_OF_RIGHTS">Record of Rights</option>
                      <option value="ENCUMBRANCE_CERT">Encumbrance Certificate</option>
                      <option value="ID_PROOF">ID Proof</option>
                      <option value="SITE_MAP">Site Map</option>
                      <option value="OTHER">Other</option>
                    </select>
                  </div>
                ) : (
                  <span>
                    Type:{' '}
                    <strong className="text-[#202923]">
                      {formatDocType(
                        activeDoc.doc_type_final || activeDoc.doc_type_ai || activeDoc.doc_type_user,
                      )}
                    </strong>
                  </span>
                )}
              </div>
            )}
          </div>

          <div className="flex-1 bg-[#F7F8F5] p-4 min-h-[520px]">
            {!activeDoc ? (
              <div className="flex h-full items-center justify-center text-sm text-[#758078]">
                No documents uploaded to this case.
              </div>
            ) : showOcrText && isAdmin && activeAdminDoc ? (
              <div className="h-[540px] overflow-y-auto rounded-lg border border-[#E5EAE5] bg-white p-4 text-xs leading-relaxed text-[#202923] whitespace-pre-wrap font-mono">
                {activeAdminDoc.ocr_pages.length > 0
                  ? activeAdminDoc.ocr_pages
                      .map((p, idx) =>
                        typeof p === 'string'
                          ? `--- Page ${idx + 1} ---\n${p}`
                          : `--- Page ${p.page ?? idx + 1} ---\n${p.text ?? ''}`,
                      )
                      .join('\n\n')
                  : 'No OCR text extracted yet.'}
              </div>
            ) : !previewUrl ? (
              <div className="flex h-full items-center justify-center text-sm text-[#758078]">
                Loading document preview...
              </div>
            ) : activeDoc.mime_type === 'application/pdf' ? (
              <iframe
                src={previewUrl}
                title={activeDoc.file_name}
                className="h-[560px] w-full rounded-lg border border-[#E5EAE5] bg-white"
              />
            ) : (
              <div className="flex h-[560px] items-center justify-center overflow-auto rounded-lg border border-[#E5EAE5] bg-white p-2">
                <img
                  src={previewUrl}
                  alt={activeDoc.file_name}
                  className="max-h-full max-w-full object-contain"
                />
              </div>
            )}
          </div>
        </Card>

        {/* RIGHT PANE: Structured Information & Verification Actions */}
        <div className="space-y-5 xl:col-span-6">
          {isAdmin && adminReview ? (
            <>
              <Card padding="p-0">
                {/* Tabs */}
                <div className="flex flex-wrap border-b border-[#E5EAE5] px-4 pt-3 gap-1">
                  {(
                    [
                      ['fields', `Extracted Fields (${activeAdminDoc?.fields.length ?? 0})`],
                      ['canonical', `Canonical (${adminReview.canonical_fields.length})`],
                      ['flags', `Flags (${adminReview.flags.length})`],
                      ['decision', 'AI Decision'],
                      ['history', 'Audit & Revisions'],
                    ] as Array<[AdminTab, string]>
                  ).map(([tabKey, label]) => (
                    <button
                      key={tabKey}
                      type="button"
                      onClick={() => setActiveTab(tabKey)}
                      className={`border-b-2 px-3 py-2 text-xs font-medium transition ${
                        activeTab === tabKey
                          ? 'border-[#174C3C] text-[#174C3C]'
                          : 'border-transparent text-[#758078] hover:text-[#202923]'
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>

                <div className="p-4 max-h-[460px] overflow-y-auto">
                  {activeTab === 'fields' && (
                    <div className="space-y-3">
                      <div className="flex items-center justify-between">
                        <span className="text-xs text-[#758078]">
                          {canEditFields
                            ? 'Confirm, edit, or revert AI-extracted fields.'
                            : 'Fields can be edited when case is AI Reviewed or Under Review.'}
                        </span>
                        {canEditFields && activeAdminDoc && (
                          <button
                            type="button"
                            onClick={() => setAddingField((v) => !v)}
                            className="inline-flex items-center gap-1 rounded-md border border-[#CBDAD0] bg-[#E8EFE9] px-2.5 py-1 text-xs font-medium text-[#174C3C]"
                          >
                            <Plus className="h-3 w-3" />
                            Add Field
                          </button>
                        )}
                      </div>

                      {addingField && (
                        <form
                          onSubmit={handleAddField}
                          className="rounded-lg border border-[#CBDAD0] bg-[#F7F8F5] p-3 space-y-2.5"
                        >
                          <div className="grid grid-cols-2 gap-2">
                            <select
                              required
                              value={newFieldKey}
                              onChange={(e) => setNewFieldKey(e.target.value)}
                              className="rounded border border-[#E5EAE5] bg-white px-2.5 py-1.5 text-xs"
                            >
                              <option value="">Select catalog field...</option>
                              {adminReview.field_catalog.map((f) => (
                                <option key={f.key} value={f.key}>
                                  {f.label} ({f.key})
                                </option>
                              ))}
                            </select>
                            <input
                              required
                              value={newFieldValue}
                              onChange={(e) => setNewFieldValue(e.target.value)}
                              placeholder="Field value"
                              className="rounded border border-[#E5EAE5] bg-white px-2.5 py-1.5 text-xs"
                            />
                          </div>
                          <input
                            required
                            minLength={3}
                            value={newFieldReason}
                            onChange={(e) => setNewFieldReason(e.target.value)}
                            placeholder="Audit reason (min 3 chars)"
                            className="w-full rounded border border-[#E5EAE5] bg-white px-2.5 py-1.5 text-xs"
                          />
                          <div className="flex justify-end gap-2">
                            <button
                              type="button"
                              onClick={() => setAddingField(false)}
                              className="rounded border border-[#E5EAE5] bg-white px-2.5 py-1 text-xs"
                            >
                              Cancel
                            </button>
                            <button
                              type="submit"
                              disabled={busy}
                              className="rounded bg-[#174C3C] px-3 py-1 text-xs font-medium text-white"
                            >
                              Save Field
                            </button>
                          </div>
                        </form>
                      )}

                      {!activeAdminDoc || activeAdminDoc.fields.length === 0 ? (
                        <p className="py-6 text-center text-xs text-[#758078]">
                          No extracted fields recorded for this document yet.
                        </p>
                      ) : (
                        activeAdminDoc.fields.map((field) => (
                          <div
                            key={field.id}
                            className="rounded-lg border border-[#E5EAE5] bg-white p-3"
                          >
                            <div className="flex items-start justify-between gap-2">
                              <div>
                                <div className="flex items-center gap-2">
                                  <span className="text-xs font-semibold text-[#202923]">
                                    {field.label}
                                  </span>
                                  <StatusBadge status={field.status} />
                                </div>
                                <div className="mt-1 text-sm font-medium text-[#174C3C]">
                                  {formatFieldValue(field.masked_value ?? field.current_value)}
                                </div>
                                {field.value_en !== null &&
                                  field.value_en !== undefined &&
                                  String(field.value_en) !== String(field.current_value) && (
                                    <div className="mt-0.5 text-xs text-[#758078]">
                                      English: {formatFieldValue(field.value_en)}
                                    </div>
                                  )}
                              </div>

                              <div className="text-right">
                                <span className="rounded bg-[#F7F8F5] px-1.5 py-0.5 text-[11px] font-medium text-[#4E5A52]">
                                  {Math.round(field.confidence * 100)}% conf.
                                </span>
                                {field.source_page && (
                                  <div className="mt-1 text-[11px] text-[#758078]">
                                    Page {field.source_page}
                                  </div>
                                )}
                              </div>
                            </div>

                            {field.source_snippet && (
                              <div className="mt-2 rounded bg-[#F7F8F5] px-2.5 py-1.5 text-[11px] text-[#4E5A52]">
                                “{field.source_snippet}”
                              </div>
                            )}

                            {editingField?.id === field.id ? (
                              <form onSubmit={handleSaveFieldEdit} className="mt-3 space-y-2 border-t border-[#E5EAE5] pt-2.5">
                                <input
                                  required
                                  value={editValue}
                                  onChange={(e) => setEditValue(e.target.value)}
                                  placeholder="Corrected value"
                                  className="w-full rounded border border-[#E5EAE5] px-2.5 py-1.5 text-xs"
                                />
                                <input
                                  required
                                  minLength={3}
                                  value={editReason}
                                  onChange={(e) => setEditReason(e.target.value)}
                                  placeholder="Reason for correction (required)"
                                  className="w-full rounded border border-[#E5EAE5] px-2.5 py-1.5 text-xs"
                                />
                                <div className="flex justify-end gap-2">
                                  <button
                                    type="button"
                                    onClick={() => setEditingField(null)}
                                    className="rounded border border-[#E5EAE5] px-2.5 py-1 text-xs"
                                  >
                                    Cancel
                                  </button>
                                  <button
                                    type="submit"
                                    disabled={busy}
                                    className="rounded bg-[#174C3C] px-2.5 py-1 text-xs font-medium text-white"
                                  >
                                    Save
                                  </button>
                                </div>
                              </form>
                            ) : (
                              canEditFields && (
                                <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-[#E5EAE5] pt-2">
                                  <button
                                    type="button"
                                    disabled={busy}
                                    onClick={() => void handleConfirmField(field.id)}
                                    className="inline-flex items-center gap-1 rounded border border-[#C5E4D4] bg-[#E9F5EF] px-2 py-1 text-[11px] font-medium text-[#1D6D49]"
                                  >
                                    <Check className="h-3 w-3" />
                                    Confirm
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      setEditingField(field);
                                      setEditValue(
                                        Array.isArray(field.current_value)
                                          ? field.current_value.join(', ')
                                          : String(field.current_value ?? ''),
                                      );
                                      setEditReason('');
                                    }}
                                    className="inline-flex items-center gap-1 rounded border border-[#E5EAE5] bg-white px-2 py-1 text-[11px] font-medium text-[#202923]"
                                  >
                                    <Edit3 className="h-3 w-3" />
                                    Edit
                                  </button>
                                  {field.status === 'EDITED' && (
                                    <button
                                      type="button"
                                      disabled={busy}
                                      onClick={() => void handleRevertField(field.id)}
                                      className="inline-flex items-center gap-1 rounded border border-[#E5EAE5] bg-white px-2 py-1 text-[11px] font-medium text-[#758078]"
                                    >
                                      <RotateCcw className="h-3 w-3" />
                                      Revert to AI
                                    </button>
                                  )}
                                </div>
                              )
                            )}
                          </div>
                        ))
                      )}
                    </div>
                  )}

                  {activeTab === 'canonical' && (
                    <div className="space-y-2.5">
                      {adminReview.canonical_fields.length === 0 ? (
                        <p className="py-6 text-center text-xs text-[#758078]">
                          No canonical fields merged yet.
                        </p>
                      ) : (
                        adminReview.canonical_fields.map((cf) => (
                          <div
                            key={cf.id}
                            className="flex items-center justify-between rounded-lg border border-[#E5EAE5] px-3 py-2.5 text-xs"
                          >
                            <div>
                              <div className="font-semibold text-[#202923]">
                                {formatEnumLabel(cf.key)}
                              </div>
                              <div className="mt-0.5 text-sm font-medium text-[#174C3C]">
                                {formatFieldValue(cf.value)}
                              </div>
                            </div>
                            <div className="flex flex-col items-end gap-1">
                              <StatusBadge status={cf.status} />
                              <span className="text-[11px] text-[#758078]">
                                {formatEnumLabel(cf.origin)}
                              </span>
                            </div>
                          </div>
                        ))
                      )}
                    </div>
                  )}

                  {activeTab === 'flags' && (
                    <div className="space-y-3">
                      {adminReview.flags.length === 0 ? (
                        <p className="py-6 text-center text-xs text-[#758078]">
                          No validation or cross-check flags raised.
                        </p>
                      ) : (
                        adminReview.flags.map((flag) => (
                          <div
                            key={flag.id}
                            className="rounded-lg border border-[#E5EAE5] p-3 text-xs"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold text-[#202923]">
                                {flag.rule_code}
                              </span>
                              <div className="flex items-center gap-1.5">
                                <StatusBadge status={flag.severity} />
                                <StatusBadge status={flag.status} />
                              </div>
                            </div>
                            <p className="mt-1.5 text-[#4E5A52]">{flag.message}</p>
                            {flag.resolution_note && (
                              <p className="mt-1 text-[11px] text-[#758078]">
                                Note: {flag.resolution_note}
                              </p>
                            )}

                            {resolvingFlagId === flag.id ? (
                              <form onSubmit={handleResolveFlag} className="mt-2.5 space-y-2 border-t border-[#E5EAE5] pt-2">
                                <div className="flex gap-2">
                                  <select
                                    value={flagStatus}
                                    onChange={(e) =>
                                      setFlagStatus(e.target.value as 'RESOLVED' | 'OVERRIDDEN' | 'OPEN')
                                    }
                                    className="rounded border border-[#E5EAE5] px-2 py-1 text-xs"
                                  >
                                    <option value="RESOLVED">Resolved</option>
                                    <option value="OVERRIDDEN">Overridden</option>
                                    <option value="OPEN">Re-open</option>
                                  </select>
                                  <input
                                    required
                                    minLength={3}
                                    value={flagNote}
                                    onChange={(e) => setFlagNote(e.target.value)}
                                    placeholder="Resolution note (required)"
                                    className="flex-1 rounded border border-[#E5EAE5] px-2 py-1 text-xs"
                                  />
                                </div>
                                <div className="flex justify-end gap-2">
                                  <button
                                    type="button"
                                    onClick={() => setResolvingFlagId(null)}
                                    className="rounded border border-[#E5EAE5] px-2 py-1 text-xs"
                                  >
                                    Cancel
                                  </button>
                                  <button
                                    type="submit"
                                    disabled={busy}
                                    className="rounded bg-[#174C3C] px-2.5 py-1 text-xs font-medium text-white"
                                  >
                                    Update Flag
                                  </button>
                                </div>
                              </form>
                            ) : (
                              <div className="mt-2">
                                <button
                                  type="button"
                                  onClick={() => {
                                    setResolvingFlagId(flag.id);
                                    setFlagStatus('RESOLVED');
                                    setFlagNote('');
                                  }}
                                  className="text-xs font-medium text-[#174C3C] hover:underline"
                                >
                                  Resolve / Override Flag
                                </button>
                              </div>
                            )}
                          </div>
                        ))
                      )}
                    </div>
                  )}

                  {activeTab === 'decision' && (
                    <div className="space-y-4">
                      {!adminReview.latest_decision ? (
                        <p className="py-6 text-center text-xs text-[#758078]">
                          No AI decision evaluation recorded yet.
                        </p>
                      ) : (
                        <div className="space-y-3">
                          <div className="flex items-center justify-between rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] p-3">
                            <div>
                              <div className="text-xs text-[#758078]">
                                Latest Evaluation (v{adminReview.latest_decision.version})
                              </div>
                              <div className="mt-1">
                                <RecommendationBadge
                                  recommendation={adminReview.latest_decision.recommendation}
                                  score={adminReview.latest_decision.score}
                                />
                              </div>
                            </div>
                            <span className="text-xs text-[#758078]">
                              {formatEnumLabel(adminReview.latest_decision.triggered_by)}
                            </span>
                          </div>

                          <div className="rounded-lg border border-[#E5EAE5] p-3">
                            <div className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-[#202923]">
                              <Sparkles className="h-3.5 w-3.5 text-[#174C3C]" />
                              Plain-English AI Summary
                            </div>
                            <p className="text-xs leading-relaxed text-[#4E5A52] whitespace-pre-wrap">
                              {adminReview.latest_decision.explanation ||
                                'No explanation text generated.'}
                            </p>
                          </div>
                        </div>
                      )}
                    </div>
                  )}

                  {activeTab === 'history' && (
                    <div className="space-y-3">
                      {!adminHistory ||
                      (adminHistory.field_revisions.length === 0 &&
                        adminHistory.audit_logs.length === 0) ? (
                        <p className="py-6 text-center text-xs text-[#758078]">
                          No revisions or audit events recorded yet.
                        </p>
                      ) : (
                        <>
                          {adminHistory.audit_logs.map((log) => (
                            <div
                              key={log.id}
                              className="flex items-start justify-between gap-3 rounded-lg border border-[#E5EAE5] px-3 py-2 text-xs"
                            >
                              <div>
                                <div className="flex items-center gap-1.5 font-semibold text-[#202923]">
                                  <History className="h-3 w-3 text-[#174C3C]" />
                                  {log.action}
                                </div>
                                <div className="text-[#758078]">
                                  {log.actor_email || 'System'} · {log.entity_type}
                                </div>
                              </div>
                              <span className="shrink-0 text-[11px] text-[#758078]">
                                {formatDateTime(log.created_at)}
                              </span>
                            </div>
                          ))}
                        </>
                      )}
                    </div>
                  )}
                </div>
              </Card>

              {/* Officer Final Decision Panel */}
              <Card>
                <h2 className="text-sm font-semibold text-[#202923]">
                  Officer Verification Decision
                </h2>
                <p className="mt-0.5 text-xs text-[#758078]">
                  Record an official decision on {caseObj.reference_no}. Approving creates or updates the verified Land Parcel record.
                </p>

                <textarea
                  rows={2}
                  value={decisionNote}
                  onChange={(e) => setDecisionNote(e.target.value)}
                  placeholder="Officer review note (optional for approval, recommended for rejection or needs-info)..."
                  className="mt-3 w-full rounded-lg border border-[#E5EAE5] px-3 py-2 text-xs focus:border-[#174C3C] focus:outline-none"
                />

                <div className="mt-3 flex flex-wrap gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDecision('APPROVED')}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[#24845A] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#1C6B48] disabled:opacity-50"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    Approve Case
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDecision('NEEDS_INFO')}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#F3DFB8] bg-[#FDF6E9] px-3.5 py-2 text-xs font-medium text-[#A46E17] hover:bg-[#F9ECCF] disabled:opacity-50"
                  >
                    <AlertTriangle className="h-3.5 w-3.5" />
                    Request Info
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDecision('REJECTED')}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-[#F1C9C9] bg-[#FBECEC] px-3.5 py-2 text-xs font-medium text-[#A93939] hover:bg-[#F6DADA] disabled:opacity-50"
                  >
                    <XCircle className="h-3.5 w-3.5" />
                    Reject Case
                  </button>
                </div>
              </Card>
            </>
          ) : (
            /* Citizen Right Pane */
            <>
              <Card>
                <div className="mb-3 flex items-center justify-between">
                  <h2 className="text-sm font-semibold text-[#202923]">
                    Claimed Land Record Details
                  </h2>
                  <span className="text-xs text-[#758078]">
                    Pipeline: <strong>{formatEnumLabel(caseObj.pipeline_status)}</strong>
                  </span>
                </div>
                <dl className="grid grid-cols-2 gap-3 text-xs">
                  <div>
                    <dt className="text-[#758078]">Owner Name</dt>
                    <dd className="mt-0.5 font-medium text-[#202923]">{caseObj.claimed_owner_name}</dd>
                  </div>
                  <div>
                    <dt className="text-[#758078]">Survey / Khasra No.</dt>
                    <dd className="mt-0.5 font-medium text-[#202923]">{caseObj.claimed_survey_number}</dd>
                  </div>
                  <div>
                    <dt className="text-[#758078]">Village / Tehsil</dt>
                    <dd className="mt-0.5 font-medium text-[#202923]">
                      {caseObj.claimed_village}, {caseObj.claimed_tehsil}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[#758078]">District / State</dt>
                    <dd className="mt-0.5 font-medium text-[#202923]">
                      {caseObj.claimed_district}, {caseObj.claimed_state}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[#758078]">Claimed Area</dt>
                    <dd className="mt-0.5 font-medium text-[#202923]">
                      {caseObj.claimed_area_value
                        ? `${caseObj.claimed_area_value} ${formatEnumLabel(caseObj.claimed_area_unit)}`
                        : '—'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[#758078]">Submitted At</dt>
                    <dd className="mt-0.5 font-medium text-[#202923]">
                      {formatDateTime(caseObj.submitted_at)}
                    </dd>
                  </div>
                </dl>
              </Card>

              <Card>
                <div className="mb-3 flex items-center gap-2">
                  <ShieldCheck className="h-4 w-4 text-[#174C3C]" />
                  <h2 className="text-sm font-semibold text-[#202923]">
                    Verification Findings &amp; Issues
                  </h2>
                </div>
                {caseObj.issues.length === 0 ? (
                  <p className="text-xs text-[#758078]">
                    No discrepancies or validation issues have been flagged on this case.
                  </p>
                ) : (
                  <ul className="space-y-2.5">
                    {caseObj.issues.map((issue, i) => (
                      <li
                        key={`${issue.rule_code}-${i}`}
                        className="rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] p-3 text-xs"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-[#202923]">
                            {formatEnumLabel(issue.rule_code)}
                          </span>
                          <div className="flex items-center gap-1.5">
                            <StatusBadge status={issue.severity} />
                            <StatusBadge status={issue.status} />
                          </div>
                        </div>
                        <p className="mt-1 text-[#4E5A52]">{issue.message}</p>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
