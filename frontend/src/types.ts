export interface EventFields {
  event_name: string | null;
  date: string | null;
  time: string | null;
  location: string | null;
  category: string | null;
  ticket_price: string | null;
  food_provided: boolean | null;
}

export interface CampusEvent extends Omit<EventFields, "food_provided"> {
  food_provided: boolean | string | null;
  id: number;
  source_id: string | null;
  send_date: string | null;
  review_flags: string | null;
  source_type?: string | null;
  raw_text?: string | null;
  original_filename?: string | null;
  original_image_reference?: string | null;
  poster_url?: string | null;
}

export interface DuplicateCandidate {
  event: CampusEvent;
  score: number;
  reason: string;
}

export interface ReviewRecord {
  source_id: string;
  source_type: string;
  send_date: string;
  raw_text: string;
  event_name: string | null;
  event_date: string | null;
  event_time: string | null;
  location: string | null;
  category: string | null;
  ticket_price: string | null;
  food_provided: "true" | "false" | null;
  processing_status: string;
  model: string | null;
  errors: string[];
  review_flags: string[];
  vision_fallback_used: number;
  original_filename: string | null;
  original_image_reference: string | null;
  ocr_status: string | null;
  ocr_warnings: string[];
  poster_url: string | null;
  event: EventFields;
  standardization_flags: string[];
  duplicate_candidates: DuplicateCandidate[];
}

export interface EventListResponse {
  events: CampusEvent[];
  total: number;
}

export interface ReviewListResponse {
  reviews: ReviewRecord[];
  total: number;
}

export interface ExtractionResponse {
  source_id: string;
  processing_status: string;
  errors: string[];
  review_flags: string[];
  event: EventFields;
  ocr_status?: string;
  ocr_quality?: {
    warnings: string[];
    average_confidence: number | null;
    orientation_rotation: number | null;
  } | null;
}

export interface EvaluationMetrics {
  classification: string;
  evidence_path: string;
  metrics: {
    generated_at: string;
    dataset: {
      case_count: number;
      text_count: number;
      poster_count: number;
      synthetic: boolean;
    };
    field_extraction: {
      fields: Record<string, { correct: number; total: number; accuracy: number }>;
      overall: {
        correct: number;
        total: number;
        accuracy: number;
        target: number;
        target_met: boolean;
      };
      missing_values: {
        count: number;
        correct_null_predictions: number;
        accuracy: number | null;
      };
      ambiguous_values: {
        count: number;
        safely_handled: number;
        accuracy: number | null;
      };
    };
    duplicate_detection: {
      confusion: {
        true_positive: number;
        false_positive: number;
        false_negative: number;
        true_negative: number;
      };
      total_pairs: number;
      accuracy: number;
      precision: number;
      recall: number;
      f1: number;
      target: number;
      target_met: boolean;
    };
  };
}

export interface AnalyticsResponse {
  live_application_data: {
    saved_event_count: number;
    upcoming_event_count: number;
    pending_review_count: number;
    events_by_category: Record<string, number>;
    events: CampusEvent[];
  };
  evaluation: EvaluationMetrics | null;
}
