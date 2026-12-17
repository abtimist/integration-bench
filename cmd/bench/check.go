package main

import (
	"fmt"
	"io"

	"github.com/abtimist/integration-bench/internal/engine"
)

// Expectations are independent of the fixture responses and engine verdicts.
// Check timing and the final event as well as the precise failing assertion.
type expectation struct {
	Failure  string `json:"failure"`
	Duration int    `json:"duration_ms"`
	Event    string `json:"event"`
}

var expected = map[string]expectation{
	"healthy":        {"", 126, "201 Created"},
	"rate-limit":     {"HTTP status", 84, "429 Too Many Requests"},
	"timeout":        {"Response time", 1000, "No HTTP response"},
	"invalid-schema": {"Response schema", 118, "201 Created"},
	"expired-auth":   {"HTTP status", 52, "401 Unauthorized"},
	"duplicate":      {"", 180, "200 · Duplicate ignored"},
	"delayed":        {"First delivery", 1800, "200 · Applied"},
}

type outcome struct {
	ID       string      `json:"scenario"`
	Passed   bool        `json:"workflow_passed"`
	Baseline bool        `json:"baseline_passed"`
	Expected expectation `json:"expected"`
	Actual   expectation `json:"actual"`
	Matched  bool        `json:"matched"`
}

func verify(specs []engine.Snapshot, out io.Writer) (int, error) {
	if len(specs) != len(expected) {
		return 2, fmt.Errorf("expected %d scenarios", len(expected))
	}
	records := make([]outcome, 0, len(specs))
	code := 0
	for _, spec := range specs {
		report, err := engine.Execute(spec)
		if err != nil {
			return 2, err
		}
		r := report.Result
		want, ok := expected[report.Scenario]
		if !ok {
			return 2, fmt.Errorf("missing expectation for %s", report.Scenario)
		}
		got := expectation{Duration: r.Duration, Event: r.Steps[len(r.Steps)-1].Detail}
		for _, check := range r.Checks {
			if !check.Passed {
				if got.Failure != "" {
					got.Failure += ", "
				}
				got.Failure += check.Name
			}
		}
		matched := report.Baseline.Passed && r.Passed == (want.Failure == "") && got == want
		if !matched {
			code = 1
		}
		records = append(records, outcome{report.Scenario, r.Passed, report.Baseline.Passed, want, got, matched})
	}
	return code, emit(out, records)
}
