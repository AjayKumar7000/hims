export type UserStatus = "PENDING" | "APPROVED" | "REJECTED" | "SUSPENDED";
export type AdmissionStatus = "DRAFT" | "IN_PROGRESS" | "READY_FOR_REVIEW" | "FINALISED" | "DISCHARGED";
export type AttachmentStatus = "QUEUED" | "PROCESSING" | "DONE" | "FAILED";
export type MedList = "HISTORY" | "DISCHARGE";

export interface User {
  id: string;
  doctor_id: string;
  full_name: string;
  email: string;
  phone: string;
  department: string;
  status: UserStatus;
  status_reason: string | null;
  role_name: string;
  totp_enabled: boolean;
  must_change_password: boolean;
  created_at: string;
  approved_at: string | null;
  last_login_at: string | null;
  has_signature: boolean;
  permissions: string[];
}

export interface LoginResult {
  status: "ok" | "mfa_required" | "mfa_setup_required";
  mfa_token?: string | null;
  user?: User | null;
  backup_codes?: string[] | null;
}

export interface SectionDef {
  key: string;
  title: string;
  group: string | null;
}

export interface Options {
  hospital_name: string;
  admission_types: string[];
  severities: string[];
  genders: string[];
  discharge_conditions: string[];
  idle_timeout_minutes: number;
  ai_tidy_enabled: boolean;
  password_min_length: number;
  mfa_required: boolean;
  mfa_required_doctors: boolean;
  ai_summary_agent_enabled: boolean;
  sections: SectionDef[];
}

export interface AiSuggestion {
  key: string;
  title: string;
  original: string;
  suggestion: string;
  version: number;
  unsupported_numbers: string[];
  omitted_numbers: string[];
}

export interface AiDraft {
  model: string;
  suggestions: AiSuggestion[];
  missing: string[];
  conflicts: string[];
}

export interface Patient {
  id: string;
  name: string;
  age: number;
  gender: string;
  uhid: string | null;
  contact: string | null;
  version: number;
}

export interface AdmissionListItem {
  id: string;
  patient: Patient;
  admission_type: string;
  bed_no: string;
  severity: string;
  status: AdmissionStatus;
  admitted_at: string;
  discharged_at: string | null;
  doctor_name: string;
  updated_at: string;
}

export interface Section {
  key: string;
  title: string;
  group: string | null;
  text: string;
  reviewed: boolean;
  version: number;
  updated_at: string;
}

export interface Attachment {
  id: string;
  section_key: string;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  status: AttachmentStatus;
  error: string | null;
  attempts: number;
  applied_to_section: boolean;
  created_at: string;
  updated_at: string;
}

export interface OcrResult {
  attachment_id: string;
  provider: string;
  raw_text: string;
  confidence: number | null;
  low_confidence_words: string[];
  page_count: number;
  duration_ms: number;
  created_at: string;
}

export interface Medication {
  id?: string | null;
  drug: string;
  dose: string;
  route: string;
  frequency: string;
  duration: string;
  notes: string;
  confirmed: boolean;
  source: string;
}

export interface SummaryVersion {
  id: string;
  version_no: number;
  status: "FINAL" | "SUPERSEDED";
  verification_code: string;
  finalised_at: string;
  finalised_by_name: string;
  content_hash: string;
}

export interface AdmissionDetail {
  id: string;
  patient: Patient;
  admission_type: string;
  bed_no: string;
  severity: string;
  department: string;
  status: AdmissionStatus;
  admitted_at: string;
  discharged_at: string | null;
  condition_at_discharge: string | null;
  follow_up_date: string | null;
  follow_up_with: string | null;
  doctor_name: string;
  doctor_id: string;
  version: number;
  locked: boolean;
  sections: Section[];
  attachments: Attachment[];
  medications: Record<MedList, Medication[]>;
  summaries: SummaryVersion[];
  other_admissions: string[];
}

export interface ChecklistItem {
  level: "warning";
  code: string;
  section?: string;
  message: string;
}

export interface SummaryPreview {
  content: {
    hospital: { name: string; address: string; phone: string; email: string };
    patient: { name: string; age: number; gender: string; uhid: string; contact: string };
    admission: {
      type: string;
      bed_no: string;
      severity: string;
      department: string;
      admitted_at: string | null;
      discharged_at: string | null;
      condition_at_discharge: string;
      follow_up_date: string | null;
      follow_up_with: string;
    };
    sections: { key: string; title: string; group: string | null; text: string }[];
    medications: { history: Medication[]; discharge: Medication[] };
    doctor: { name: string; doctor_id: string; department: string };
  };
  checklist: ChecklistItem[];
  version: number;
  status: AdmissionStatus;
}

export interface AuditRow {
  id: number;
  at: string;
  user_id: string | null;
  actor: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  success: boolean;
  ip: string | null;
  user_agent: string | null;
  details: Record<string, unknown> | null;
}
