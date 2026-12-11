import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { HttpErrorResponse } from '@angular/common/http';
import { Api, Lookups, Member, ReportFilters, ReportResult } from '../api';

function emptyFilters(): ReportFilters {
  return {
    date_from: '',
    date_to: '',
    case_id: null,
    case_type: '',
    judge_id: null,
    court_id: null,
    outcome: '',
    min_mins: null,
    max_mins: null,
    desc: '',
    person_id: null,
  };
}

@Component({
  selector: 'app-report',
  imports: [FormsModule],
  templateUrl: './report.html',
  styleUrl: './report.css',
})
export class Report implements OnInit {
  private readonly api = inject(Api);

  protected readonly lookups = signal<Lookups | null>(null);
  protected readonly result = signal<ReportResult | null>(null);
  protected readonly error = signal<string | null>(null);
  protected filters: ReportFilters = emptyFilters();

  /** trial_ids whose participant list is currently shown */
  protected readonly expanded = signal<Set<number>>(new Set());

  ngOnInit(): void {
    // Filter drop-downs are built from the database via /api/lookups.
    this.api.getLookups().subscribe({
      next: (l) => this.lookups.set(l),
      error: (e) => this.showError(e),
    });
    this.run(); // show all trials initially
  }

  run(): void {
    this.api.getReport(this.filters).subscribe({
      next: (r) => {
        this.result.set(r);
        this.error.set(null);
      },
      error: (e) => this.showError(e),
    });
  }

  reset(): void {
    this.filters = emptyFilters();
    this.run();
  }

  // ---------- participant rows under each trial ----------

  isExpanded(id: number): boolean {
    return this.expanded().has(id);
  }

  toggle(id: number): void {
    const next = new Set(this.expanded());
    if (next.has(id)) next.delete(id);
    else next.add(id);
    this.expanded.set(next);
  }

  allExpanded(): boolean {
    const trials = this.result()?.trials ?? [];
    return trials.length > 0 && trials.every((t) => this.expanded().has(t.trial_id));
  }

  toggleAll(): void {
    const trials = this.result()?.trials ?? [];
    this.expanded.set(this.allExpanded() ? new Set() : new Set(trials.map((t) => t.trial_id)));
  }

  /** Group a trial's members by role: [{ role: 'Witness', names: 'A, B' }, ...] */
  byRole(members: Member[]): { role: string; names: string }[] {
    const groups = new Map<string, string[]>();
    for (const m of members) {
      groups.set(m.role, [...(groups.get(m.role) ?? []), m.name ?? `#${m.person_id}`]);
    }
    return [...groups].map(([role, names]) => ({ role, names: names.join(', ') }));
  }

  hours(minutes: number): string {
    return (minutes / 60).toFixed(1);
  }

  private showError(e: HttpErrorResponse): void {
    this.error.set(
      e.status === 0
        ? 'Could not reach the backend. Is Flask running on port 5001?'
        : (e.error?.error ?? e.message),
    );
  }
}
