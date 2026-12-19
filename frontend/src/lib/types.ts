export type Role = "admin" | "manager" | "operator" | "auditor" | "accountant" | "hr" | "employee";

export interface User {
  id: string;
  organization_id?: string;
  store_id: string | null;
  /** Funcionário criado pela ficha não tem e-mail: entra com a matrícula (username). */
  email: string | null;
  username?: string | null;
  full_name: string;
  role: Role;
  is_active: boolean;
}

export interface ErpCheck {
  name: string;
  ok: boolean;
  detail: string;
}

export interface ErpConnection {
  adapter: string;
  configured: boolean;
  kind: string | null;
  is_active: boolean;
  last_verified_at: string | null;
  checks: ErpCheck[];
}

export interface ErpConnector {
  kind: string;
  name: string;
  token_label: string;
  token_help: string;
}

export interface ErpLocation {
  code: string;
  name: string;
  active: boolean;
}

export interface SyncResult {
  units_created: number;
  units_updated: number;
  units_deactivated: number;
  products_created: number;
  products_updated: number;
  products_deactivated: number;
  products_unchanged: number;
  products_skipped: number;
}

export interface Store {
  id: string;
  code: string;
  name: string;
  timezone: string;
  cnpj?: string | null;
  street?: string | null;
  district?: string | null;
  city?: string | null;
  state?: string | null;
  postal_code?: string | null;
  latitude?: string | number | null;
  longitude?: string | number | null;
  clock_radius_m?: number;
}

export interface Location {
  id: string;
  store_id: string;
  code: string;
  name: string;
  external_code: string | null;
  is_active: boolean;
}

export interface Unit {
  id: string;
  code: string;
  name: string;
  allows_fraction: boolean;
}

export interface Product {
  id: string;
  sku: string | null;
  barcode: string | null;
  name: string;
  unit_id: string;
}

export type SessionStatus = "open" | "in_review" | "closed" | "cancelled";
export type ItemStatus = "counted" | "needs_review" | "recount_requested" | "resolved";

export interface Session {
  id: string;
  store_id: string;
  location_id: string;
  sector: string | null;
  name: string;
  status: SessionStatus;
  created_at: string;
  closed_at: string | null;
  cancel_reason: string | null;
}

export interface SessionDetail extends Session {
  items_total: number;
  items_by_status: Record<string, number>;
}

export interface MyCount {
  id: string;
  product_id: string;
  product_name: string;
  round: number;
  quantity: string;
  unit_id: string;
  unit_issue: string | null;
  counted_at: string;
}

export interface PendingRecount {
  item_id: string;
  product_id: string;
  product_name: string;
  unit_id: string;
  round: number;
  reason: string;
  assigned_user_id: string | null;
}

export interface Item {
  id: string;
  product_id: string;
  product_name: string;
  unit_id: string;
  status: ItemStatus;
  current_round: number;
  review_reasons: string[];
  accepted_count_id: string | null;
  accepted_quantity: string | null;
  resolved_at: string | null;
  resolution_note: string | null;
}

export interface ReviewCount {
  id: string;
  round: number;
  quantity: string;
  unit_id: string;
  unit_issue: string | null;
  counted_by_name: string;
  counted_at: string;
  note: string | null;
}

export interface Recount {
  id: string;
  round: number;
  reason: string;
  assigned_user_id: string | null;
  requested_at: string;
}

export interface ErpCheck {
  id: string;
  round: number;
  erp_quantity: string;
  erp_reserved_quantity: string | null;
  read_at: string;
  erp_last_changed_at: string | null;
}

export interface ItemDetail extends Item {
  counts: ReviewCount[];
  recounts: Recount[];
  erp_checks: ErpCheck[];
}

export interface ErpCheckResult {
  check: ErpCheck;
  difference: string | null;
  item_status: ItemStatus;
  review_reasons: string[];
}

export type ReceivingStatus = "draft" | "finalized" | "cancelled";
export type RejectionReason = "damaged" | "incorrect_item" | "expired" | "quality" | "other";

export interface Receiving {
  id: string;
  store_id: string;
  location_id: string;
  supplier_name: string;
  supplier_document: string | null;
  document_number: string | null;
  document_series: string;
  access_key: string | null;
  received_at: string;
  status: ReceivingStatus;
  is_partial: boolean | null;
  note: string | null;
  finalized_at: string | null;
  cancelled_at: string | null;
  cancel_reason: string | null;
  erp_application_status: string;
  created_at: string;
}

export interface ReceivingItem {
  id: string;
  product_id: string;
  product_name: string;
  unit_id: string;
  expected_quantity: string | null;
  received_quantity: string;
  accepted_quantity: string;
  rejected_quantity: string;
  rejection_reason: RejectionReason | null;
  lot: string;
  expiry_date: string | null;
  note: string | null;
  shortage_quantity: string | null;
  excess_quantity: string | null;
}

export interface ReceivingDetail extends Receiving {
  /** Dia do recebimento no fuso da loja, calculado pelo servidor. */
  received_on: string;
  items: ReceivingItem[];
}

export interface Assignment {
  user_id: string;
}

export interface AssignableUser {
  id: string;
  full_name: string;
  role: Role;
}
