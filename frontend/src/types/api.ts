export type UserRole = 'USER' | 'ADMIN';

export interface UserProfile {
  id: string;
  clerk_user_id: string;
  email: string;
  full_name: string;
  phone: string | null;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  updated_at?: string;
}

export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export type CaseStatus =
  | 'DRAFT'
  | 'SUBMITTED'
  | 'PROCESSING'
  | 'AI_REVIEWED'
  | 'UNDER_REVIEW'
  | 'NEEDS_INFO'
  | 'APPROVED'
  | 'REJECTED'
  | 'FAILED';

export type PipelineStatus =
  | 'NOT_STARTED'
  | 'OCR'
  | 'CLASSIFY'
  | 'EXTRACT'
  | 'VALIDATE'
  | 'CROSSCHECK'
  | 'RISK'
  | 'DECIDE'
  | 'DONE'
  | 'FAILED';

export type AreaUnit = 'ACRE' | 'HECTARE' | 'SQ_M' | 'SQ_FT' | 'GUNTHA' | 'BIGHA';

export type DocType =
  | 'SALE_DEED'
  | 'RECORD_OF_RIGHTS'
  | 'ID_PROOF'
  | 'ENCUMBRANCE_CERT'
  | 'SITE_MAP'
  | 'OTHER';

export type OcrStatus = 'PENDING' | 'DONE' | 'FAILED';

export interface DocumentItem {
  id: string;
  case: string;
  doc_type_user: DocType | null;
  doc_type_ai: DocType | null;
  doc_type_final: DocType | null;
  file_name: string;
  mime_type: string;
  size_bytes: number;
  sha256: string;
  page_count: number;
  ocr_status: OcrStatus;
  language: string | null;
  created_at: string;
}

export interface CaseIssue {
  rule_code: string;
  severity: 'INFO' | 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
  message: string;
  status: 'OPEN' | 'RESOLVED' | 'OVERRIDDEN';
}

export interface CaseListItem {
  id: string;
  reference_no: string;
  status: CaseStatus;
  pipeline_status: PipelineStatus;
  claimed_survey_number: string;
  claimed_village: string;
  claimed_district: string;
  claimed_state: string;
  claimed_owner_name: string;
  document_count: number;
  latest_score: number | null;
  latest_recommendation: 'RECOMMEND_APPROVE' | 'NEEDS_REVIEW' | 'RECOMMEND_REJECT' | null;
  submitted_at: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface CaseDetail extends CaseListItem {
  claimed_tehsil: string;
  claimed_area_value: string | null;
  claimed_area_unit: AreaUnit | null;
  user_message: string;
  documents: DocumentItem[];
  issues: CaseIssue[];
  parcel: string | null;
  updated_at: string;
  applicant?: string;
  applicant_email?: string;
  assigned_admin?: string | null;
  assigned_admin_email?: string | null;
}

export interface CaseCreatePayload {
  claimed_survey_number: string;
  claimed_village: string;
  claimed_tehsil: string;
  claimed_district: string;
  claimed_state: string;
  claimed_area_value?: string | number | null;
  claimed_area_unit?: AreaUnit | null;
  claimed_owner_name: string;
  user_message?: string;
}

export interface FieldRevisionItem {
  id: string;
  extracted_field: string;
  old_value: unknown;
  new_value: unknown;
  changed_by: string;
  changed_by_email: string;
  reason: string;
  created_at: string;
}

export interface ExtractedFieldItem {
  id: string;
  document: string;
  case: string;
  key: string;
  label: string;
  field_type: string;
  required: boolean;
  sensitive: boolean;
  help_text: string;
  ai_value: unknown;
  current_value: unknown;
  masked_value: unknown;
  value_en: unknown;
  confidence: number;
  source_page: number | null;
  source_snippet: string | null;
  status: 'AI_EXTRACTED' | 'EDITED' | 'CONFIRMED' | 'MISSING';
  edited_by: string | null;
  edited_at: string | null;
  revisions: FieldRevisionItem[];
  created_at: string;
  updated_at: string;
}

export interface CanonicalFieldItem {
  id: string;
  case: string;
  key: string;
  value: unknown;
  source_field: string | null;
  origin: 'AI_MERGED' | 'ADMIN_SET' | 'USER_CLAIM';
  status: 'OK' | 'CONFLICT' | 'MISSING';
  updated_at: string;
}

export interface FlagItem {
  id: string;
  case: string;
  document: string | null;
  rule_code: string;
  severity: 'INFO' | 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL';
  message: string;
  details: Record<string, unknown>;
  status: 'OPEN' | 'RESOLVED' | 'OVERRIDDEN';
  resolved_by: string | null;
  resolved_by_email: string | null;
  resolved_at: string | null;
  resolution_note: string;
  created_at: string;
}

export interface DecisionItem {
  id: string;
  case: string;
  version: number;
  score: number;
  recommendation: 'RECOMMEND_APPROVE' | 'NEEDS_REVIEW' | 'RECOMMEND_REJECT';
  components: Record<string, unknown>;
  explanation: string;
  triggered_by: 'PIPELINE' | 'ADMIN_RERUN' | 'FIELD_EDIT';
  created_at: string;
}

export interface FinalDecisionItem {
  id: string;
  case: string;
  decision: 'APPROVED' | 'REJECTED' | 'NEEDS_INFO';
  decided_by: string;
  decided_by_email: string;
  ai_decision: string | null;
  agreed_with_ai: boolean;
  note: string;
  decided_at: string;
}

export interface AIRunItem {
  id: string;
  case: string;
  document: string | null;
  stage: string;
  provider: string;
  model: string;
  status: 'OK' | 'ERROR';
  error: string;
  latency_ms: number;
  created_at: string;
}

export interface ReviewDocumentItem {
  id: string;
  file_name: string;
  mime_type: string;
  size_bytes: number;
  page_count: number;
  ocr_status: OcrStatus;
  ocr_pages: Array<{ page?: number; text?: string } | string>;
  doc_type_user: DocType | null;
  doc_type_ai: DocType | null;
  doc_type_final: DocType | null;
  effective_doc_type: DocType | null;
  language: string | null;
  signed_url: string;
  fields: ExtractedFieldItem[];
}

export interface FieldCatalogDef {
  key: string;
  label: string;
  type: string;
  required: boolean;
  doc_types?: DocType[];
  editable?: boolean;
  sensitive?: boolean;
  help_text?: string;
}

export interface AdminCaseReviewPayload {
  case: CaseDetail;
  documents: ReviewDocumentItem[];
  canonical_fields: CanonicalFieldItem[];
  flags: FlagItem[];
  latest_decision: DecisionItem | null;
  decisions: DecisionItem[];
  final_decisions: FinalDecisionItem[];
  ai_runs: AIRunItem[];
  field_catalog: FieldCatalogDef[];
}

export interface AdminCaseHistoryPayload {
  case_id: string;
  audit_logs: AuditLogItem[];
  field_revisions: FieldRevisionItem[];
}

export interface AdminStatsPayload {
  total_cases: number;
  counts_by_status: Record<CaseStatus, number>;
  average_ai_score: number | null;
  admin_ai_agreement_percent: number | null;
  total_final_decisions: number;
  average_ai_latency_ms: number | null;
  average_turnaround_seconds: number | null;
  verified_parcels_count: number;
  complaints: {
    total: number;
    open: number;
    by_category: Record<string, number>;
  };
  admin_requests_open: number;
}

export interface OwnershipItem {
  id: string;
  parcel: string;
  owner: string | null;
  owner_email: string | null;
  owner_name: string;
  share_percent: string;
  start_date: string;
  end_date: string | null;
  is_current: boolean;
  source_case: string;
  source_case_reference: string;
  created_at: string;
}

export interface LandParcelItem {
  id: string;
  survey_number: string;
  sub_division: string;
  village: string;
  tehsil: string;
  district: string;
  state: string;
  area_sqm: string | null;
  area_original_text: string;
  land_use: 'AGRICULTURAL' | 'RESIDENTIAL' | 'COMMERCIAL' | 'INDUSTRIAL' | 'OTHER';
  boundary_geojson: unknown;
  status: 'ACTIVE' | 'DISPUTED' | 'UNDER_TRANSFER';
  source_case: string | null;
  current_owners: OwnershipItem[];
  created_at: string;
  updated_at: string;
}

export type ComplaintCategory =
  | 'DELAY_IN_VERIFICATION'
  | 'OCR_OR_DATA_ERROR'
  | 'DOCUMENT_UPLOAD_ISSUE'
  | 'OWNERSHIP_DISPUTE'
  | 'FRAUD_OR_IMPERSONATION'
  | 'BOUNDARY_DISCREPANCY'
  | 'OFFICER_CONDUCT'
  | 'OTHER';

export type ComplaintPriority = 'LOW' | 'MEDIUM' | 'HIGH' | 'URGENT';
export type ComplaintStatus = 'OPEN' | 'IN_PROGRESS' | 'RESOLVED' | 'DISMISSED';

export interface ComplaintItem {
  id: string;
  ticket_no: string;
  user: string;
  user_email: string;
  case: string | null;
  parcel: string | null;
  subject: string;
  description: string;
  user_selected_category: ComplaintCategory | null;
  ai_category: ComplaintCategory;
  final_category: ComplaintCategory;
  ai_confidence: number;
  ai_priority: ComplaintPriority;
  ai_reason: string;
  status: ComplaintStatus;
  assigned_admin: string | null;
  assigned_admin_email: string | null;
  admin_response: string;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AdminRequestItem {
  id: string;
  request_no: string;
  from_admin: string;
  from_admin_email: string;
  to_admin: string | null;
  to_admin_email: string | null;
  request_type: string;
  ai_suggested_type: string | null;
  priority: ComplaintPriority;
  case: string | null;
  parcel: string | null;
  complaint: string | null;
  title: string;
  message: string;
  status: 'OPEN' | 'ACKNOWLEDGED' | 'COMPLETED' | 'DECLINED';
  response_note: string;
  resolved_by: string | null;
  resolved_by_email: string | null;
  resolved_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ComplaintCategoriesResponse {
  complaint_categories: Array<{ value: ComplaintCategory; label: string }>;
  priorities: Array<{ value: ComplaintPriority; label: string }>;
  admin_request_types: Array<{ value: string; label: string }>;
}

export interface AuditLogItem {
  id: string;
  actor?: string | null;
  actor_email: string | null;
  action: string;
  entity_type: string;
  entity_id: string;
  details: Record<string, unknown>;
  ip: string | null;
  created_at: string;
}

export interface GlobalSearchResult {
  query: string;
  cases: CaseListItem[];
  parcels: LandParcelItem[];
  documents: DocumentItem[];
  complaints: ComplaintItem[];
}
