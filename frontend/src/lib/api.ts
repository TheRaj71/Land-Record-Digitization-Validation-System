import type {
  AdminCaseHistoryPayload,
  AdminCaseReviewPayload,
  AdminRequestItem,
  AdminStatsPayload,
  AuditLogItem,
  CaseCreatePayload,
  CaseDetail,
  CaseListItem,
  ComplaintCategoriesResponse,
  ComplaintItem,
  DocType,
  DocumentItem,
  FieldCatalogDef,
  GlobalSearchResult,
  LandParcelItem,
  OwnershipItem,
  PaginatedResponse,
  UserProfile,
  UserRole,
} from '../types/api';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api').replace(/\/$/, '');

export class ApiError extends Error {
  status: number;
  data: unknown;

  constructor(message: string, status: number, data?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
  }
}

export type TokenGetter = () => Promise<string | null>;

function extractErrorMessage(data: unknown, fallback: string): string {
  if (!data || typeof data !== 'object') return fallback;
  const record = data as Record<string, unknown>;
  if (typeof record.detail === 'string') return record.detail;
  for (const [key, val] of Object.entries(record)) {
    if (Array.isArray(val) && val.length > 0) {
      return `${key}: ${String(val[0])}`;
    }
    if (typeof val === 'string') {
      return `${key}: ${val}`;
    }
  }
  return fallback;
}

function buildQuery(params?: Record<string, string | number | boolean | undefined | null>): string {
  if (!params) return '';
  const sp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') {
      sp.set(key, String(value));
    }
  }
  const qs = sp.toString();
  return qs ? `?${qs}` : '';
}

export function createApiClient(getToken: TokenGetter) {
  async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const token = await getToken();
    const headers = new Headers(init.headers);
    if (token) {
      headers.set('Authorization', `Bearer ${token}`);
    }
    if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json');
    }

    const response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers,
    });

    if (response.status === 204) {
      return undefined as T;
    }

    const contentType = response.headers.get('content-type') || '';
    const data = contentType.includes('application/json')
      ? await response.json().catch(() => null)
      : await response.text().catch(() => null);

    if (!response.ok) {
      const msg = extractErrorMessage(data, `Request failed with status ${response.status}`);
      throw new ApiError(msg, response.status, data);
    }

    return data as T;
  }

  return {
    // Health & Profile
    getMe: () => request<UserProfile>('/me/'),
    updateMe: (payload: Partial<Pick<UserProfile, 'full_name' | 'phone'>>) =>
      request<UserProfile>('/me/', { method: 'PATCH', body: JSON.stringify(payload) }),

    // Cases
    listCases: (params?: {
      page?: number;
      status?: string;
      district?: string;
      state?: string;
      village?: string;
      assigned?: string;
      recommendation?: string;
      search?: string;
    }) => request<PaginatedResponse<CaseListItem>>(`/cases/${buildQuery(params)}`),

    createCase: (payload: CaseCreatePayload) =>
      request<CaseDetail>('/cases/', { method: 'POST', body: JSON.stringify(payload) }),

    getCase: (caseId: string) => request<CaseDetail>(`/cases/${caseId}/`),

    updateCase: (caseId: string, payload: Partial<CaseCreatePayload>) =>
      request<CaseDetail>(`/cases/${caseId}/`, { method: 'PATCH', body: JSON.stringify(payload) }),

    submitCase: (caseId: string) =>
      request<CaseDetail>(`/cases/${caseId}/submit/`, { method: 'POST' }),

    // Documents
    uploadDocument: async (
      caseId: string,
      file: File,
      docTypeUser?: DocType | '',
      onProgress?: (percent: number) => void,
    ): Promise<DocumentItem> => {
      const token = await getToken();
      return new Promise((resolve, reject) => {
        const xhr = new XMLHttpRequest();
        xhr.open('POST', `${API_BASE}/cases/${caseId}/documents/`);
        if (token) {
          xhr.setRequestHeader('Authorization', `Bearer ${token}`);
        }
        xhr.upload.onprogress = (event) => {
          if (event.lengthComputable && onProgress) {
            onProgress(Math.round((event.loaded / event.total) * 100));
          }
        };
        xhr.onload = () => {
          let parsed: unknown = null;
          try {
            parsed = JSON.parse(xhr.responseText);
          } catch {
            parsed = xhr.responseText;
          }
          if (xhr.status >= 200 && xhr.status < 300) {
            resolve(parsed as DocumentItem);
          } else {
            reject(
              new ApiError(
                extractErrorMessage(parsed, `Upload failed (${xhr.status})`),
                xhr.status,
                parsed,
              ),
            );
          }
        };
        xhr.onerror = () => reject(new ApiError('Network error during file upload.', 0));

        const formData = new FormData();
        formData.append('file', file);
        if (docTypeUser) {
          formData.append('doc_type_user', docTypeUser);
        }
        xhr.send(formData);
      });
    },

    deleteDocument: (docId: string) =>
      request<void>(`/documents/${docId}/`, { method: 'DELETE' }),

    updateDocumentType: (docId: string, docTypeFinal: DocType) =>
      request<DocumentItem>(`/documents/${docId}/`, {
        method: 'PATCH',
        body: JSON.stringify({ doc_type_final: docTypeFinal }),
      }),

    getDocumentSignedUrl: (docId: string) =>
      request<{ url: string; expires_in: number }>(`/documents/${docId}/url/`),

    // Field Catalog
    getFieldCatalog: () =>
      request<{ case_claim_fields: FieldCatalogDef[]; document_fields: FieldCatalogDef[] }>(
        '/ai/field-catalog/',
      ),

    // Admin Queue, Stats, Search, Review
    getAdminQueue: (params?: { sort?: 'score' | 'age'; page?: number }) =>
      request<PaginatedResponse<CaseListItem>>(`/admin/queue/${buildQuery(params)}`),

    getAdminStats: () => request<AdminStatsPayload>('/admin/stats/'),

    adminGlobalSearch: (q: string) =>
      request<GlobalSearchResult>(`/admin/search/${buildQuery({ q })}`),

    claimCase: (caseId: string) =>
      request<CaseDetail>(`/admin/cases/${caseId}/claim/`, { method: 'POST' }),

    releaseCase: (caseId: string) =>
      request<CaseDetail>(`/admin/cases/${caseId}/release/`, { method: 'POST' }),

    decideCase: (caseId: string, payload: { decision: 'APPROVED' | 'REJECTED' | 'NEEDS_INFO'; note: string }) =>
      request<{ final_decision: unknown; case: CaseDetail }>(`/admin/cases/${caseId}/decision/`, {
        method: 'POST',
        body: JSON.stringify(payload),
      }),

    rerunCasePipeline: (caseId: string, fromStage = 'OCR') =>
      request<{ detail: string; from_stage: string }>(`/admin/cases/${caseId}/rerun/`, {
        method: 'POST',
        body: JSON.stringify({ from_stage: fromStage }),
      }),

    getAdminCaseReview: (caseId: string) =>
      request<AdminCaseReviewPayload>(`/admin/cases/${caseId}/review/`),

    getAdminCaseHistory: (caseId: string) =>
      request<AdminCaseHistoryPayload>(`/admin/cases/${caseId}/history/`),

    editExtractedField: (fieldId: string, payload: { value: unknown; reason: string }) =>
      request<unknown>(`/admin/fields/${fieldId}/`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }),

    confirmExtractedField: (fieldId: string) =>
      request<unknown>(`/admin/fields/${fieldId}/confirm/`, { method: 'POST' }),

    revertExtractedField: (fieldId: string, reason = 'Reverted to AI value') =>
      request<unknown>(`/admin/fields/${fieldId}/revert/`, {
        method: 'POST',
        body: JSON.stringify({ reason }),
      }),

    addDocumentField: (
      docId: string,
      payload: { key: string; value: unknown; reason: string; source_page?: number | null; source_snippet?: string },
    ) =>
      request<unknown>(`/admin/documents/${docId}/fields/`, {
        method: 'POST',
        body: JSON.stringify(payload),
      }),

    setCanonicalField: (caseId: string, key: string, payload: { value: unknown; reason: string }) =>
      request<unknown>(`/admin/cases/${caseId}/canonical/${key}/`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }),

    resolveFlag: (flagId: string, payload: { status: 'RESOLVED' | 'OVERRIDDEN' | 'OPEN'; note: string }) =>
      request<unknown>(`/admin/flags/${flagId}/`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }),

    // Parcels
    listParcels: (params?: {
      page?: number;
      state?: string;
      district?: string;
      status?: string;
      search?: string;
    }) => request<PaginatedResponse<LandParcelItem>>(`/parcels/${buildQuery(params)}`),

    getParcel: (parcelId: string) => request<LandParcelItem>(`/parcels/${parcelId}/`),

    getParcelOwnership: (parcelId: string) =>
      request<OwnershipItem[]>(`/parcels/${parcelId}/ownership/`),

    // Complaints & Admin Requests
    getComplaintCategories: () =>
      request<ComplaintCategoriesResponse>('/complaints/categories/'),

    listComplaints: (params?: {
      page?: number;
      category?: string;
      status?: string;
      priority?: string;
      search?: string;
    }) => request<PaginatedResponse<ComplaintItem>>(`/complaints/${buildQuery(params)}`),

    createComplaint: (payload: {
      subject: string;
      description: string;
      user_selected_category?: string | null;
      case?: string | null;
      parcel?: string | null;
    }) =>
      request<ComplaintItem>('/complaints/', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),

    getComplaint: (complaintId: string) => request<ComplaintItem>(`/complaints/${complaintId}/`),

    updateAdminComplaint: (
      complaintId: string,
      payload: {
        final_category?: string;
        status?: string;
        assigned_admin?: string | null;
        admin_response?: string;
      },
    ) =>
      request<ComplaintItem>(`/admin/complaints/${complaintId}/`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }),

    listAdminRequests: (params?: { status?: string; request_type?: string; mine?: string; page?: number }) =>
      request<PaginatedResponse<AdminRequestItem>>(`/admin/requests/${buildQuery(params)}`),

    createAdminRequest: (payload: {
      title: string;
      message: string;
      request_type?: string;
      priority?: string;
      to_admin?: string | null;
      case?: string | null;
      parcel?: string | null;
      complaint?: string | null;
    }) =>
      request<AdminRequestItem>('/admin/requests/', {
        method: 'POST',
        body: JSON.stringify(payload),
      }),

    updateAdminRequest: (
      requestId: string,
      payload: { status: 'OPEN' | 'ACKNOWLEDGED' | 'COMPLETED' | 'DECLINED'; response_note?: string },
    ) =>
      request<AdminRequestItem>(`/admin/requests/${requestId}/`, {
        method: 'PATCH',
        body: JSON.stringify(payload),
      }),

    // Admin Users & Audit Logs
    listAdminUsers: (params?: { page?: number }) =>
      request<PaginatedResponse<UserProfile>>(`/admin/users/${buildQuery(params)}`),

    updateUserRole: (userId: string, role: UserRole) =>
      request<UserProfile>(`/admin/users/${userId}/role/`, {
        method: 'PATCH',
        body: JSON.stringify({ role }),
      }),

    updateUserActive: (userId: string, isActive: boolean) =>
      request<UserProfile>(`/admin/users/${userId}/active/`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: isActive }),
      }),

    listAuditLogs: (params?: {
      page?: number;
      action?: string;
      entity_type?: string;
      entity_id?: string;
      actor_email?: string;
    }) => request<PaginatedResponse<AuditLogItem>>(`/admin/audit/${buildQuery(params)}`),
  };
}

export type ApiClient = ReturnType<typeof createApiClient>;
