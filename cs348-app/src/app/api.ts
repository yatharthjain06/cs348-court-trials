import { Injectable, inject } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';

// Local development: Angular runs on :4200 and Flask on :5001.
// Deployed: Flask serves this app too, so the API is on the same server.
const API = window.location.port === '4200' ? 'http://localhost:5001/api' : '/api';

// ---- Types matching the JSON returned by backend/app.py ----

export interface Trial {
  trial_id: number;
  description: string | null;
  trial_date: string;
  start_time: string;
  duration_mins: number;
  outcome: string;
  case_id: number;
  case_name: string;
  case_type: string;
  judge_id: number;
  judge_name: string;
  court_id: number;
  court_name: string;
  member_count: number;
}

export interface Member {
  person_id: number;
  name?: string;
  role: string;
}

export interface TrialDetail extends Trial {
  members: Member[];
}

/** Body sent to POST /api/trials and PUT /api/trials/:id */
export interface TrialInput {
  case_id: number | null;
  judge_id: number | null;
  court_id: number | null;
  description: string;
  trial_date: string;
  start_time: string;
  duration_mins: number | null;
  outcome: string;
  members: Member[];
}

export interface Lookups {
  cases: { case_id: number; name: string; type: string }[];
  judges: { person_id: number; name: string }[];
  courts: { court_id: number; building: string }[];
  people: { person_id: number; name: string }[];
  participants: { person_id: number; name: string }[];
  case_types: string[];
  roles: string[];
  outcomes: string[];
}

/** Report filters. Empty / null values are not sent. */
export interface ReportFilters {
  date_from: string;
  date_to: string;
  case_id: number | null;
  case_type: string;
  judge_id: number | null;
  court_id: number | null;
  outcome: string;
  min_mins: number | null;
  max_mins: number | null;
  desc: string;
  person_id: number | null;
}

export interface ReportRow {
  trial_id: number;
  trial_date: string;
  start_time: string;
  duration_mins: number;
  description: string | null;
  outcome: string;
  case_name: string;
  case_type: string;
  judge_name: string;
  court_name: string;
  member_count: number;
  witness_count: number;
  juror_count: number;
  members: Member[];
}

export interface ReportResult {
  trials: ReportRow[];
  stats: {
    trial_count: number;
    case_count: number;
    avg_duration: number | null;
    total_minutes: number;
    avg_participants: number | null;
    avg_witnesses: number | null;
    jury_trials: number;
  };
  outcomes: { outcome: string; count: number }[];
}

/** All HTTP calls to the Flask backend live here. */
@Injectable({ providedIn: 'root' })
export class Api {
  private readonly http = inject(HttpClient);

  getLookups(): Observable<Lookups> {
    return this.http.get<Lookups>(`${API}/lookups`);
  }

  getTrials(): Observable<Trial[]> {
    return this.http.get<Trial[]>(`${API}/trials`);
  }

  getTrial(id: number): Observable<TrialDetail> {
    return this.http.get<TrialDetail>(`${API}/trials/${id}`);
  }

  createTrial(body: TrialInput): Observable<{ trial_id: number }> {
    return this.http.post<{ trial_id: number }>(`${API}/trials`, body);
  }

  updateTrial(id: number, body: TrialInput): Observable<{ trial_id: number }> {
    return this.http.put<{ trial_id: number }>(`${API}/trials/${id}`, body);
  }

  deleteTrial(id: number): Observable<{ deleted: number }> {
    return this.http.delete<{ deleted: number }>(`${API}/trials/${id}`);
  }

  getReport(filters: ReportFilters): Observable<ReportResult> {
    // Send only the filters that were filled in, as ?key=value query params.
    let params = new HttpParams();
    for (const [key, value] of Object.entries(filters)) {
      if (value !== null && value !== undefined && value !== '') {
        params = params.set(key, String(value));
      }
    }
    return this.http.get<ReportResult>(`${API}/report`, { params });
  }
}
