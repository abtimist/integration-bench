export type Scenario = {
  id: string;
  name: string;
  description: string;
  group: string;
  path: string;
};
export type Step = {
  name: string;
  detail: string;
  kind: string;
  at: number;
  failed?: boolean;
  headers: Record<string, string>;
  body: Record<string, unknown>;
};
export type Result = {
  title: string;
  diagnosis: string;
  passed: boolean;
  duration: number;
  steps: Step[];
  focus: number;
  checks: { name: string; expected: string; actual: string; passed: boolean }[];
};
export type Report = {
  id?: number;
  created?: string;
  parent?: number | null;
  group?: string;
  path?: string;
  name: string;
  scenario: string;
  result: Result;
  baseline: Result;
};
export type Catalog = { scenarios: Scenario[]; sample: Report };
