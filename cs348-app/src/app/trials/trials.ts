import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { HttpErrorResponse } from '@angular/common/http';
import { Api, Lookups, Trial, TrialInput } from '../api';

function emptyForm(): TrialInput {
  return {
    case_id: null,
    judge_id: null,
    court_id: null,
    description: '',
    trial_date: '',
    start_time: '',
    duration_mins: null,
    outcome: 'Pending',
    members: [],
  };
}

@Component({
  selector: 'app-trials',
  imports: [FormsModule],
  templateUrl: './trials.html',
  styleUrl: './trials.css',
})
export class Trials implements OnInit {
  private readonly api = inject(Api);

  protected readonly trials = signal<Trial[]>([]);
  protected readonly lookups = signal<Lookups | null>(null);
  protected readonly message = signal<{ text: string; isError: boolean } | null>(null);

  /** null = form hidden, 'new' = adding, number = editing that trial_id */
  protected readonly editing = signal<'new' | number | null>(null);
  protected form: TrialInput = emptyForm();

  // "Add participant" row
  protected newPersonId: number | null = null;
  protected newRole = '';

  ngOnInit(): void {
    // Drop-down options come from the database via /api/lookups.
    this.api.getLookups().subscribe({
      next: (l) => this.lookups.set(l),
      error: (e) => this.showError(e),
    });
    this.loadTrials();
  }

  loadTrials(): void {
    this.api.getTrials().subscribe({
      next: (rows) => this.trials.set(rows),
      error: (e) => this.showError(e),
    });
  }

  // ---------- open / close the form ----------

  startAdd(): void {
    this.form = emptyForm();
    this.editing.set('new');
    this.message.set(null);
  }

  startEdit(id: number): void {
    this.api.getTrial(id).subscribe({
      next: (t) => {
        this.form = {
          case_id: t.case_id,
          judge_id: t.judge_id,
          court_id: t.court_id,
          description: t.description ?? '',
          trial_date: t.trial_date,
          start_time: t.start_time,
          duration_mins: t.duration_mins,
          outcome: t.outcome,
          members: t.members.map((m) => ({ ...m })),
        };
        this.editing.set(id);
        this.message.set(null);
      },
      error: (e) => this.showError(e),
    });
  }

  cancel(): void {
    this.editing.set(null);
  }

  // ---------- participants (Members rows) ----------

  personName(id: number): string {
    return this.lookups()?.people.find((p) => p.person_id === id)?.name ?? `#${id}`;
  }

  /** People not already in this trial, for the "add participant" drop-down. */
  availablePeople() {
    const used = new Set(this.form.members.map((m) => m.person_id));
    return (this.lookups()?.people ?? []).filter((p) => !used.has(p.person_id));
  }

  addMember(): void {
    if (this.newPersonId == null || !this.newRole) return;
    this.form.members = [
      ...this.form.members,
      { person_id: Number(this.newPersonId), role: this.newRole },
    ];
    this.newPersonId = null;
    this.newRole = '';
  }

  removeMember(personId: number): void {
    this.form.members = this.form.members.filter((m) => m.person_id !== personId);
  }

  // ---------- save / delete ----------

  save(): void {
    const id = this.editing();
    const request =
      id === 'new' ? this.api.createTrial(this.form) : this.api.updateTrial(id as number, this.form);

    request.subscribe({
      next: (res) => {
        this.message.set({
          text: id === 'new' ? `Trial ${res.trial_id} created.` : `Trial ${id} updated.`,
          isError: false,
        });
        this.editing.set(null);
        this.loadTrials();
      },
      error: (e) => this.showError(e),
    });
  }

  remove(t: Trial): void {
    if (!confirm(`Delete trial ${t.trial_id} (${t.case_name}, ${t.trial_date})?`)) return;
    this.api.deleteTrial(t.trial_id).subscribe({
      next: () => {
        this.message.set({ text: `Trial ${t.trial_id} deleted.`, isError: false });
        if (this.editing() === t.trial_id) this.editing.set(null);
        this.loadTrials();
      },
      error: (e) => this.showError(e),
    });
  }

  private showError(e: HttpErrorResponse): void {
    const text =
      e.status === 0
        ? 'Could not reach the backend. Is Flask running on port 5001?'
        : (e.error?.error ?? e.message);
    this.message.set({ text, isError: true });
  }
}
