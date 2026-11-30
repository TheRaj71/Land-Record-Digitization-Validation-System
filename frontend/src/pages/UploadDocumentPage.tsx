import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  CheckCircle2,
  FileText,
  Loader2,
  Play,
  Trash2,
  UploadCloud,
  X,
} from 'lucide-react';
import { useAppAuth } from '../contexts/AuthContext';
import { Card, ErrorBanner, PageHeader } from '../components/ui/States';
import { StatusBadge } from '../components/ui/Badge';
import { formatBytes, formatDocType, formatEnumLabel } from '../lib/format';
import type { AreaUnit, CaseDetail, CaseListItem, DocType } from '../types/api';

const MAX_SIZE_BYTES = 10 * 1024 * 1024;
const ACCEPTED_TYPES = ['application/pdf', 'application/x-pdf', 'image/jpeg', 'image/jpg', 'image/png'];
const ACCEPTED_EXTS = ['.pdf', '.jpg', '.jpeg', '.png'];

const PIPELINE_STEPS = ['OCR', 'CLASSIFY', 'EXTRACT', 'VALIDATE', 'CROSSCHECK', 'RISK', 'DECIDE', 'DONE'];

function isAcceptedFile(file: File): boolean {
  const mime = (file.type || '').toLowerCase();
  if (ACCEPTED_TYPES.includes(mime)) return true;
  const lowerName = file.name.toLowerCase();
  return ACCEPTED_EXTS.some((ext) => lowerName.endsWith(ext));
}

function isPdfFile(file: File): boolean {
  return (
    file.type === 'application/pdf' ||
    file.type === 'application/x-pdf' ||
    file.name.toLowerCase().endsWith('.pdf')
  );
}

export function UploadDocumentPage() {
  const { api } = useAppAuth();
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const caseFormRef = useRef<HTMLFormElement | null>(null);

  const [mode, setMode] = useState<'new' | 'existing'>('new');
  const [draftCases, setDraftCases] = useState<CaseListItem[]>([]);
  const [selectedCaseId, setSelectedCaseId] = useState<string>('');
  const [activeCase, setActiveCase] = useState<CaseDetail | null>(null);

  // New Case form state
  const [surveyNumber, setSurveyNumber] = useState('');
  const [village, setVillage] = useState('');
  const [tehsil, setTehsil] = useState('');
  const [district, setDistrict] = useState('');
  const [stateName, setStateName] = useState('');
  const [areaValue, setAreaValue] = useState('');
  const [areaUnit, setAreaUnit] = useState<AreaUnit>('ACRE');
  const [ownerName, setOwnerName] = useState('');
  const [userMessage, setUserMessage] = useState('');
  const [creatingCase, setCreatingCase] = useState(false);

  // Upload state
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [docTypeUser, setDocTypeUser] = useState<DocType | ''>('SALE_DEED');
  const [dragOver, setDragOver] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const loadDraftCases = useCallback(async () => {
    try {
      const res = await api.listCases({ page: 1 });
      const editable = res.results.filter(
        (c) => c.status === 'DRAFT' || c.status === 'NEEDS_INFO',
      );
      setDraftCases(editable);
    } catch {
      // Non-blocking
    }
  }, [api]);

  useEffect(() => {
    void loadDraftCases();
  }, [loadDraftCases]);

  useEffect(() => {
    if (!selectedCaseId) {
      setActiveCase(null);
      return;
    }
    let cancelled = false;
    api
      .getCase(selectedCaseId)
      .then((detail) => {
        if (!cancelled) setActiveCase(detail);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : 'Failed to load case.');
      });
    return () => {
      cancelled = true;
    };
  }, [api, selectedCaseId]);

  // Poll pipeline progress when case is SUBMITTED or PROCESSING
  useEffect(() => {
    if (!activeCase) return;
    if (activeCase.status !== 'SUBMITTED' && activeCase.status !== 'PROCESSING') return;

    const timer = window.setInterval(() => {
      api
        .getCase(activeCase.id)
        .then((updated) => {
          setActiveCase(updated);
        })
        .catch(() => {});
    }, 2500);

    return () => window.clearInterval(timer);
  }, [api, activeCase]);

  useEffect(() => {
    return () => {
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [previewUrl]);

  const validateAndSelectFile = (file: File) => {
    setError(null);
    if (!isAcceptedFile(file)) {
      setError('Unsupported file format. Only PDF, JPG, and PNG files are allowed.');
      return;
    }
    if (file.size > MAX_SIZE_BYTES) {
      setError('File exceeds the maximum 10 MB limit.');
      return;
    }
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setSelectedFile(file);
    setPreviewUrl(URL.createObjectURL(file));
  };

  const clearSelectedFile = () => {
    setSelectedFile(null);
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    setPreviewUrl(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const ensureCaseCreated = async (): Promise<CaseDetail | null> => {
    if (activeCase) return activeCase;
    if (mode === 'existing') {
      setError('Please select an existing draft case or switch to "New Case".');
      return null;
    }
    if (caseFormRef.current && !caseFormRef.current.reportValidity()) {
      setError('Please fill in the required land claim details on the left first.');
      return null;
    }

    setCreatingCase(true);
    try {
      const created = await api.createCase({
        claimed_survey_number: surveyNumber.trim(),
        claimed_village: village.trim(),
        claimed_tehsil: tehsil.trim(),
        claimed_district: district.trim(),
        claimed_state: stateName.trim(),
        claimed_area_value: areaValue ? Number(areaValue) : null,
        claimed_area_unit: areaValue ? areaUnit : null,
        claimed_owner_name: ownerName.trim(),
        user_message: userMessage.trim(),
      });
      setActiveCase(created);
      setSelectedCaseId(created.id);
      setMode('existing');
      await loadDraftCases();
      return created;
    } finally {
      setCreatingCase(false);
    }
  };

  const uploadFileToCase = async (targetCase: CaseDetail, file: File) => {
    setUploading(true);
    setUploadProgress(0);
    try {
      const uploaded = await api.uploadDocument(
        targetCase.id,
        file,
        docTypeUser,
        setUploadProgress,
      );
      setSuccessMsg(
        `Uploaded "${uploaded.file_name}" to case ${targetCase.reference_no}.`,
      );
      clearSelectedFile();
      const refreshed = await api.getCase(targetCase.id);
      setActiveCase(refreshed);
    } finally {
      setUploading(false);
    }
  };

  const handleCreateCaseFormSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSuccessMsg(null);
    try {
      const created = await ensureCaseCreated();
      if (!created) return;
      if (selectedFile) {
        await uploadFileToCase(created, selectedFile);
      } else {
        setSuccessMsg(
          `Case ${created.reference_no} created. Now upload your supporting land documents.`,
        );
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create case or upload file.');
    }
  };

  const handleUpload = async () => {
    if (!selectedFile) return;
    setError(null);
    setSuccessMsg(null);
    try {
      const targetCase = await ensureCaseCreated();
      if (!targetCase) return;
      await uploadFileToCase(targetCase, selectedFile);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed.');
    }
  };

  const handleDeleteDoc = async (docId: string) => {
    if (!activeCase) return;
    setError(null);
    try {
      await api.deleteDocument(docId);
      const refreshed = await api.getCase(activeCase.id);
      setActiveCase(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to delete document.');
    }
  };

  const handleSubmitForVerification = async () => {
    if (!activeCase) return;
    setError(null);
    setSubmitting(true);
    try {
      const updated = await api.submitCase(activeCase.id);
      setActiveCase(updated);
      setSuccessMsg(
        `Case ${updated.reference_no} submitted! OCR and AI verification pipeline is running.`,
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to submit case.');
    } finally {
      setSubmitting(false);
    }
  };

  const isEditable =
    !activeCase || activeCase.status === 'DRAFT' || activeCase.status === 'NEEDS_INFO';

  return (
    <div className="space-y-6">
      <PageHeader
        title="Upload Land Record Document"
        description="Enter land claim details, attach scanned PDF, JPG, or PNG documents (up to 10 MB each), and submit for OCR & AI verification."
      />

      {error && <ErrorBanner message={error} />}

      {successMsg && (
        <div className="flex items-center justify-between rounded-[10px] border border-[#C5E4D4] bg-[#E9F5EF] px-4 py-3 text-sm text-[#1D6D49]">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{successMsg}</span>
          </div>
          {activeCase && (
            <Link
              to={`/cases/${activeCase.id}`}
              className="text-xs font-semibold underline"
            >
              Open Case Workspace
            </Link>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left: Case Metadata / Selection */}
        <Card className="lg:col-span-5">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[#202923]">
              1. Land Record Claim Details
            </h2>
            <div className="inline-flex rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] p-0.5 text-xs">
              <button
                type="button"
                onClick={() => {
                  setMode('new');
                  setSelectedCaseId('');
                  setActiveCase(null);
                }}
                className={`rounded-md px-2.5 py-1 font-medium transition ${
                  mode === 'new' ? 'bg-white text-[#174C3C] shadow-xs' : 'text-[#758078]'
                }`}
              >
                New Case
              </button>
              <button
                type="button"
                onClick={() => setMode('existing')}
                className={`rounded-md px-2.5 py-1 font-medium transition ${
                  mode === 'existing' ? 'bg-white text-[#174C3C] shadow-xs' : 'text-[#758078]'
                }`}
              >
                Existing Draft ({draftCases.length})
              </button>
            </div>
          </div>

          {mode === 'existing' ? (
            <div className="space-y-4">
              {draftCases.length === 0 ? (
                <div className="rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] p-4 text-xs text-[#758078]">
                  You have no draft cases yet.{' '}
                  <button
                    type="button"
                    onClick={() => setMode('new')}
                    className="font-semibold text-[#174C3C] underline"
                  >
                    Switch to New Case
                  </button>{' '}
                  to create one.
                </div>
              ) : (
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-[#202923]">
                    Select Draft / Needs-Info Case
                  </label>
                  <select
                    value={selectedCaseId}
                    onChange={(e) => setSelectedCaseId(e.target.value)}
                    className="w-full rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm text-[#202923] focus:border-[#174C3C] focus:outline-none"
                  >
                    <option value="">-- Choose a case --</option>
                    {draftCases.map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.reference_no} — Survey {c.claimed_survey_number} ({c.claimed_owner_name})
                      </option>
                    ))}
                  </select>
                </div>
              )}

              {activeCase && (
                <div className="rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] p-4 text-xs space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-[#202923]">{activeCase.reference_no}</span>
                    <StatusBadge status={activeCase.status} />
                  </div>
                  <div className="text-[#4E5A52]">
                    <strong>Owner:</strong> {activeCase.claimed_owner_name}
                  </div>
                  <div className="text-[#4E5A52]">
                    <strong>Survey No.:</strong> {activeCase.claimed_survey_number}
                  </div>
                  <div className="text-[#4E5A52]">
                    <strong>Location:</strong> {activeCase.claimed_village}, {activeCase.claimed_tehsil},{' '}
                    {activeCase.claimed_district}, {activeCase.claimed_state}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <form ref={caseFormRef} onSubmit={handleCreateCaseFormSubmit} className="space-y-3.5">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium text-[#202923]">
                    Survey / Khasra No. *
                  </label>
                  <input
                    required
                    value={surveyNumber}
                    onChange={(e) => setSurveyNumber(e.target.value)}
                    placeholder="e.g. 123/4"
                    className="w-full rounded-lg border border-[#E5EAE5] px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-[#202923]">
                    Claimed Owner Name *
                  </label>
                  <input
                    required
                    value={ownerName}
                    onChange={(e) => setOwnerName(e.target.value)}
                    placeholder="Full legal name"
                    className="w-full rounded-lg border border-[#E5EAE5] px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium text-[#202923]">
                    Village / Mauza *
                  </label>
                  <input
                    required
                    value={village}
                    onChange={(e) => setVillage(e.target.value)}
                    placeholder="Village name"
                    className="w-full rounded-lg border border-[#E5EAE5] px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-[#202923]">
                    Tehsil / Taluka *
                  </label>
                  <input
                    required
                    value={tehsil}
                    onChange={(e) => setTehsil(e.target.value)}
                    placeholder="Tehsil / Taluka"
                    className="w-full rounded-lg border border-[#E5EAE5] px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium text-[#202923]">
                    District *
                  </label>
                  <input
                    required
                    value={district}
                    onChange={(e) => setDistrict(e.target.value)}
                    placeholder="District"
                    className="w-full rounded-lg border border-[#E5EAE5] px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-[#202923]">
                    State *
                  </label>
                  <input
                    required
                    value={stateName}
                    onChange={(e) => setStateName(e.target.value)}
                    placeholder="State"
                    className="w-full rounded-lg border border-[#E5EAE5] px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
                  />
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1 block text-xs font-medium text-[#202923]">
                    Area (optional)
                  </label>
                  <input
                    type="number"
                    step="0.0001"
                    min="0"
                    value={areaValue}
                    onChange={(e) => setAreaValue(e.target.value)}
                    placeholder="e.g. 1.5"
                    className="w-full rounded-lg border border-[#E5EAE5] px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium text-[#202923]">
                    Unit
                  </label>
                  <select
                    value={areaUnit}
                    onChange={(e) => setAreaUnit(e.target.value as AreaUnit)}
                    className="w-full rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
                  >
                    <option value="ACRE">Acre</option>
                    <option value="HECTARE">Hectare</option>
                    <option value="SQ_M">Sq. Metres</option>
                    <option value="SQ_FT">Sq. Feet</option>
                    <option value="GUNTHA">Guntha</option>
                    <option value="BIGHA">Bigha</option>
                  </select>
                </div>
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-[#202923]">
                  Applicant Notes (optional)
                </label>
                <textarea
                  rows={2}
                  value={userMessage}
                  onChange={(e) => setUserMessage(e.target.value)}
                  placeholder="Any context for the verification officer..."
                  className="w-full rounded-lg border border-[#E5EAE5] px-3 py-2 text-sm focus:border-[#174C3C] focus:outline-none"
                />
              </div>

              <button
                type="submit"
                disabled={creatingCase || uploading}
                className="w-full rounded-lg bg-[#174C3C] px-4 py-2.5 text-sm font-medium text-white transition hover:bg-[#103B2E] disabled:opacity-50"
              >
                {creatingCase || uploading
                  ? 'Saving & Uploading...'
                  : selectedFile
                  ? 'Create Case & Upload Document'
                  : 'Create Draft Case'}
              </button>
            </form>
          )}
        </Card>

        {/* Right: Drag & Drop Document Upload + Processing Status */}
        <div className="space-y-6 lg:col-span-7">
          <Card>
            <div className="mb-4 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-[#202923]">
                2. Select &amp; Upload Supporting Document
              </h2>
              {activeCase && (
                <span className="text-xs text-[#758078]">
                  {activeCase.documents.length} / 10 files attached
                </span>
              )}
            </div>

            {activeCase && !isEditable ? (
              <div className="rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] px-6 py-6 text-sm text-[#4E5A52]">
                Case <strong>{activeCase.reference_no}</strong> is currently{' '}
                <strong>{formatEnumLabel(activeCase.status)}</strong>. Document uploads are locked during processing.
              </div>
            ) : (
              <div className="space-y-4">
                <div>
                  <label className="mb-1.5 block text-xs font-medium text-[#202923]">
                    Document Type
                  </label>
                  <select
                    value={docTypeUser}
                    onChange={(e) => setDocTypeUser(e.target.value as DocType | '')}
                    className="w-full rounded-lg border border-[#E5EAE5] bg-white px-3 py-2 text-sm text-[#202923] focus:border-[#174C3C] focus:outline-none"
                  >
                    <option value="SALE_DEED">Sale Deed</option>
                    <option value="RECORD_OF_RIGHTS">Record of Rights (7/12 / Jamabandi / Patta)</option>
                    <option value="ENCUMBRANCE_CERT">Encumbrance Certificate</option>
                    <option value="ID_PROOF">Owner ID Proof</option>
                    <option value="SITE_MAP">Site Map / Survey Sketch</option>
                    <option value="OTHER">Other Supporting Document</option>
                  </select>
                </div>

                {/* Drop zone (always interactive) */}
                <div
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragOver(true);
                  }}
                  onDragLeave={() => setDragOver(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setDragOver(false);
                    const file = e.dataTransfer.files?.[0];
                    if (file) validateAndSelectFile(file);
                  }}
                  onClick={() => fileInputRef.current?.click()}
                  className={`cursor-pointer rounded-[10px] border-2 border-dashed p-8 text-center transition ${
                    dragOver
                      ? 'border-[#174C3C] bg-[#E8EFE9]/60'
                      : 'border-[#D3DCD4] bg-[#F7F8F5] hover:border-[#174C3C]'
                  }`}
                >
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
                    className="hidden"
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      if (file) validateAndSelectFile(file);
                    }}
                  />
                  <UploadCloud className="mx-auto h-8 w-8 text-[#174C3C]" />
                  <p className="mt-2 text-sm font-medium text-[#202923]">
                    Drag and drop a file here, or click to browse
                  </p>
                  <p className="mt-1 text-xs text-[#758078]">
                    PDF, JPG, or PNG · Maximum 10 MB per file · Up to 10 files per case
                  </p>
                </div>

                {/* Selected file preview & upload progress */}
                {selectedFile && (
                  <div className="rounded-lg border border-[#E5EAE5] bg-white p-4">
                    <div className="flex items-center justify-between gap-3">
                      <div className="flex items-center gap-3 min-w-0">
                        <FileText className="h-5 w-5 shrink-0 text-[#174C3C]" />
                        <div className="min-w-0">
                          <div className="truncate text-sm font-medium text-[#202923]">
                            {selectedFile.name}
                          </div>
                          <div className="text-xs text-[#758078]">
                            {formatBytes(selectedFile.size)} · {selectedFile.type || 'Detected by extension'}
                          </div>
                        </div>
                      </div>
                      <button
                        type="button"
                        onClick={clearSelectedFile}
                        className="rounded p-1 text-[#758078] hover:bg-[#F7F8F5] hover:text-[#C94C4C]"
                        aria-label="Remove selected file"
                      >
                        <X className="h-4 w-4" />
                      </button>
                    </div>

                    {previewUrl && isPdfFile(selectedFile) && (
                      <div className="mt-3 overflow-hidden rounded-lg border border-[#E5EAE5] bg-[#F7F8F5]">
                        <iframe
                          src={previewUrl}
                          title="Selected PDF preview"
                          className="h-56 w-full bg-white"
                        />
                      </div>
                    )}

                    {previewUrl && !isPdfFile(selectedFile) && (
                      <div className="mt-3 overflow-hidden rounded-lg border border-[#E5EAE5] bg-[#F7F8F5]">
                        <img
                          src={previewUrl}
                          alt="Selected document preview"
                          className="max-h-56 w-full object-contain"
                        />
                      </div>
                    )}

                    {uploading && (
                      <div className="mt-3 space-y-1">
                        <div className="flex justify-between text-xs text-[#758078]">
                          <span>Uploading to secure storage...</span>
                          <span>{uploadProgress}%</span>
                        </div>
                        <div className="h-2 w-full overflow-hidden rounded-full bg-[#E8EFE9]">
                          <div
                            className="h-full bg-[#174C3C] transition-all"
                            style={{ width: `${uploadProgress}%` }}
                          />
                        </div>
                      </div>
                    )}

                    <div className="mt-4 flex items-center justify-between gap-3">
                      {!activeCase && mode === 'new' && (
                        <span className="text-xs text-[#758078]">
                          Will create the case using the details on the left and upload this file.
                        </span>
                      )}
                      <button
                        type="button"
                        disabled={uploading || creatingCase}
                        onClick={() => void handleUpload()}
                        className="ml-auto inline-flex items-center gap-2 rounded-lg bg-[#174C3C] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#103B2E] disabled:opacity-50"
                      >
                        {uploading || creatingCase ? (
                          <Loader2 className="h-4 w-4 animate-spin" />
                        ) : (
                          <UploadCloud className="h-4 w-4" />
                        )}
                        {creatingCase
                          ? 'Creating Case...'
                          : uploading
                          ? 'Uploading...'
                          : activeCase
                          ? 'Upload Document'
                          : 'Create Case & Upload'}
                      </button>
                    </div>
                  </div>
                )}
              </div>
            )}
          </Card>

          {/* Attached Documents & Pipeline Progress */}
          {activeCase && (
            <Card>
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h2 className="text-sm font-semibold text-[#202923]">
                    3. Attached Documents &amp; Verification Status
                  </h2>
                  <p className="text-xs text-[#758078]">
                    Case {activeCase.reference_no} · Pipeline:{' '}
                    <strong>{formatEnumLabel(activeCase.pipeline_status)}</strong>
                  </p>
                </div>
                <StatusBadge status={activeCase.status} />
              </div>

              {/* Pipeline stage indicator when submitted/processing */}
              {activeCase.pipeline_status !== 'NOT_STARTED' && (
                <div className="mb-4 rounded-lg border border-[#E5EAE5] bg-[#F7F8F5] p-3">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {PIPELINE_STEPS.map((step) => {
                      const currentIdx = PIPELINE_STEPS.indexOf(activeCase.pipeline_status);
                      const stepIdx = PIPELINE_STEPS.indexOf(step);
                      const isDone =
                        activeCase.pipeline_status === 'DONE' ||
                        (currentIdx >= 0 && stepIdx < currentIdx);
                      const isCurrent = step === activeCase.pipeline_status && step !== 'DONE';

                      return (
                        <span
                          key={step}
                          className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                            isDone
                              ? 'bg-[#E9F5EF] text-[#1D6D49]'
                              : isCurrent
                              ? 'bg-[#174C3C] text-white'
                              : 'bg-white text-[#758078] border border-[#E5EAE5]'
                          }`}
                        >
                          {step}
                        </span>
                      );
                    })}
                  </div>
                </div>
              )}

              {activeCase.documents.length === 0 ? (
                <p className="py-4 text-center text-xs text-[#758078]">
                  No documents uploaded to this case yet.
                </p>
              ) : (
                <ul className="divide-y divide-[#E5EAE5]">
                  {activeCase.documents.map((doc) => (
                    <li
                      key={doc.id}
                      className="flex flex-wrap items-center justify-between gap-3 py-3"
                    >
                      <div className="min-w-0">
                        <div className="truncate text-sm font-medium text-[#202923]">
                          {doc.file_name}
                        </div>
                        <div className="text-xs text-[#758078]">
                          {formatDocType(doc.doc_type_final || doc.doc_type_ai || doc.doc_type_user)} ·{' '}
                          {formatBytes(doc.size_bytes)}
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusBadge status={doc.ocr_status} />
                        {isEditable && (
                          <button
                            type="button"
                            onClick={() => void handleDeleteDoc(doc.id)}
                            className="rounded p-1.5 text-[#758078] hover:bg-[#FBECEC] hover:text-[#C94C4C]"
                            title="Delete document"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              )}

              <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-[#E5EAE5] pt-4">
                <Link
                  to={`/cases/${activeCase.id}`}
                  className="text-xs font-medium text-[#174C3C] hover:underline"
                >
                  Open Full Document Review Workspace →
                </Link>

                {isEditable && (
                  <button
                    type="button"
                    disabled={submitting || activeCase.documents.length === 0}
                    onClick={() => void handleSubmitForVerification()}
                    className="inline-flex items-center gap-2 rounded-lg bg-[#174C3C] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#103B2E] disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {submitting ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <Play className="h-4 w-4" />
                    )}
                    {submitting ? 'Submitting...' : 'Submit for AI Verification'}
                  </button>
                )}
              </div>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}
