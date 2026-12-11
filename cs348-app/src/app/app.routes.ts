import { Routes } from '@angular/router';
import { Trials } from './trials/trials';
import { Report } from './report/report';

export const routes: Routes = [
  { path: '', redirectTo: 'trials', pathMatch: 'full' },
  { path: 'trials', component: Trials },
  { path: 'report', component: Report },
];
